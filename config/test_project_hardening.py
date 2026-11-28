"""PD3 hardening tests that cover the whole project: error pages, CSRF, template safety and settings."""
import os
import re
import subprocess
import sys
from io import StringIO
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.tests import PW, make_user
from reports.models import Market, PriceReport, Product

BASE_DIR = Path(settings.BASE_DIR)


class ErrorPageTests(TestCase):
    def setUp(self):
        self.shopper = make_user('shop', 'shopper')
        self.vendor = make_user('vend', 'vendor')

    def test_unknown_url_shows_custom_404_not_the_debug_page(self):
        r = self.client.get('/no/such/page/')
        self.assertEqual(r.status_code, 404)
        self.assertTemplateUsed(r, '404.html')
        self.assertContains(r, 'Page not found', status_code=404)
        self.assertNotContains(r, 'URLconf', status_code=404)  # text of Django's debug 404 page

    def test_404_page_links_logged_in_users_to_their_dashboard(self):
        self.client.login(username='shop', password=PW)
        self.assertContains(self.client.get('/no/such/page/'), reverse('accounts:dashboard'), status_code=404)

    def test_wrong_role_shows_custom_403(self):
        self.client.login(username='vend', password=PW)
        r = self.client.get(reverse('reports:create'))
        self.assertEqual(r.status_code, 403)
        self.assertTemplateUsed(r, '403.html')

    def test_server_error_shows_custom_500_without_internal_details(self):
        client = Client(raise_request_exception=False)
        client.login(username='shop', password=PW)
        with mock.patch('reports.views.visible_reports', side_effect=RuntimeError('secret db password')):
            with self.assertLogs('django.request', level='ERROR'):  # keep the expected error out of test output
                r = client.get(reverse('reports:list'))
        self.assertEqual(r.status_code, 500)
        self.assertTemplateUsed(r, '500.html')
        self.assertContains(r, 'Something went wrong', status_code=500)
        for leaked in ('secret db password', 'Traceback', 'RuntimeError'):
            self.assertNotContains(r, leaked, status_code=500)

    def test_bad_request_shows_custom_400(self):
        r = self.client.get('/', HTTP_HOST='evil.example.com')  # not in ALLOWED_HOSTS
        self.assertEqual(r.status_code, 400)
        self.assertTemplateUsed(r, '400.html')


class CsrfTests(TestCase):
    def setUp(self):
        self.shopper = make_user('shop', 'shopper')
        self.product = Product.objects.create(name='Test Tomato')
        self.market = Market.objects.create(name='Test Market')
        self.report = PriceReport.objects.create(
            reporter=self.shopper, product=self.product, market=self.market, price=10,
            date_observed=timezone.localdate())
        self.client = Client(enforce_csrf_checks=True)
        self.client.login(username='shop', password=PW)

    def test_post_without_csrf_token_is_rejected_with_custom_page(self):
        data = {'product': self.product.pk, 'market': self.market.pk, 'price': '5', 'unit': 'kg',
                'date_observed': self.report.date_observed.isoformat()}
        r = self.client.post(reverse('reports:create'), data)
        self.assertEqual(r.status_code, 403)
        self.assertTemplateUsed(r, '403_csrf.html')
        self.assertNotContains(r, 'CSRF', status_code=403)  # no technical details shown to users
        self.assertEqual(PriceReport.objects.count(), 1)

    def test_delete_and_logout_need_a_csrf_token_too(self):
        self.assertEqual(self.client.post(reverse('reports:delete', args=[self.report.pk])).status_code, 403)
        self.assertTrue(PriceReport.objects.filter(pk=self.report.pk).exists())
        self.assertEqual(self.client.post(reverse('accounts:logout')).status_code, 403)

    def test_login_form_needs_a_csrf_token(self):
        r = Client(enforce_csrf_checks=True).post(reverse('accounts:login'), {'username': 'shop', 'password': PW})
        self.assertEqual(r.status_code, 403)


class TemplateSafetyTests(SimpleTestCase):
    def templates(self):
        return sorted((BASE_DIR / 'templates').rglob('*.html'))

    def test_no_safe_filter_or_autoescape_off_anywhere(self):
        for path in self.templates():
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('|safe', text, path.name)
            self.assertNotIn('autoescape off', text, path.name)
            self.assertNotIn('mark_safe', text, path.name)

    def test_every_post_form_has_a_csrf_token(self):
        found = 0
        for path in self.templates():
            text = path.read_text(encoding='utf-8')
            for form in re.findall(r'<form[^>]*method="post"[^>]*>.*?</form>', text, flags=re.S | re.I):
                found += 1
                self.assertIn('{% csrf_token %}', form, path.name)
        self.assertGreater(found, 0)

    def test_all_error_templates_exist(self):
        for name in ('400.html', '403.html', '403_csrf.html', '404.html', '500.html'):
            self.assertTrue((BASE_DIR / 'templates' / name).exists(), name)


class SettingsSafetyTests(SimpleTestCase):
    """Import config.settings in a fresh process with chosen .env-style variables."""

    def import_settings(self, **env):
        run_env = {k: v for k, v in os.environ.items() if k not in ('DEBUG', 'SECRET_KEY', 'USE_HTTPS')}
        run_env.update(env)
        return subprocess.run(
            [sys.executable, '-c', 'import config.settings as s; print(s.DEBUG, s.SESSION_COOKIE_SECURE)'],
            cwd=BASE_DIR, env=run_env, capture_output=True, text=True, timeout=60)

    REAL_KEY = 'k' * 60

    def test_production_refuses_to_start_without_a_secret_key(self):
        r = self.import_settings(DEBUG='False', SECRET_KEY='')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('SECRET_KEY', r.stderr)

    def test_production_refuses_the_placeholder_secret_key(self):
        r = self.import_settings(DEBUG='False', SECRET_KEY='change-me-to-a-long-random-string')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('placeholder', r.stderr)

    def test_production_starts_with_a_real_key_and_debug_off(self):
        r = self.import_settings(DEBUG='False', SECRET_KEY=self.REAL_KEY)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ['False', 'False'])

    def test_debug_is_read_from_the_environment(self):
        self.assertEqual(self.import_settings(DEBUG='True', SECRET_KEY='').stdout.split()[0], 'True')
        for off in ('False', '0', 'no', ''):
            self.assertEqual(self.import_settings(DEBUG=off, SECRET_KEY=self.REAL_KEY).stdout.split()[0], 'False', off)

    def test_use_https_switches_on_secure_cookies(self):
        r = self.import_settings(DEBUG='False', SECRET_KEY=self.REAL_KEY, USE_HTTPS='True')
        self.assertEqual(r.stdout.split(), ['False', 'True'])

    def test_env_file_is_git_ignored_and_example_has_no_real_secret(self):
        ignored = (BASE_DIR / '.gitignore').read_text().splitlines()
        self.assertIn('.env', ignored)
        example = (BASE_DIR / '.env.example').read_text()
        self.assertIn('SECRET_KEY=change-me', example)


class SeedDemoSafetyTests(TestCase):
    def test_seed_demo_refuses_to_run_when_debug_is_off(self):
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())
        self.assertFalse(User.objects.filter(username='admin_test').exists())

    def test_seed_demo_force_creates_one_account_per_role(self):
        call_command('seed_demo', '--force', stdout=StringIO())
        roles = set(User.objects.filter(username__endswith='_test').values_list('role', flat=True))
        self.assertEqual(roles, {'admin', 'vendor', 'shopper'})
