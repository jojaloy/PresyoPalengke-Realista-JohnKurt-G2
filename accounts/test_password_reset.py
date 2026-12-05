import re

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .models import User

OLD = 'Old!Passw0rd#1'
NEW = 'N3w!Passw0rd#2'


class ForgotPasswordTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            'juan', 'juan@example.com', OLD, first_name='Juan')
        self.url = reverse('accounts:password_reset')

    def _reset_link(self):
        self.client.post(self.url, {'email': 'juan@example.com'})
        self.assertEqual(len(mail.outbox), 1)
        return re.search(r'https?://testserver(\S+)', mail.outbox[0].body).group(1)

    def test_login_page_links_to_forgot_password(self):
        r = self.client.get(reverse('accounts:login'))
        self.assertContains(r, self.url)

    def test_form_page_loads(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_known_email_sends_mail_with_link(self):
        r = self.client.post(self.url, {'email': 'JUAN@example.com'})
        self.assertRedirects(r, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['juan@example.com'])
        self.assertIn('/password/reset/', mail.outbox[0].body)

    def test_unknown_email_looks_the_same_and_sends_nothing(self):
        r = self.client.post(self.url, {'email': 'nobody@example.com'})
        self.assertRedirects(r, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), 0)

    def test_inactive_user_gets_no_mail(self):
        self.user.is_active = False
        self.user.save()
        self.client.post(self.url, {'email': 'juan@example.com'})
        self.assertEqual(len(mail.outbox), 0)

    def test_full_reset_flow_and_link_is_single_use(self):
        link = self._reset_link()
        r = self.client.get(link, follow=True)
        self.assertEqual(r.status_code, 200)
        set_url = r.redirect_chain[-1][0]
        r = self.client.post(set_url, {'new_password1': NEW, 'new_password2': NEW})
        self.assertRedirects(r, reverse('accounts:password_reset_complete'))
        self.assertFalse(self.client.login(username='juan', password=OLD))
        self.assertTrue(self.client.login(username='juan', password=NEW))
        self.client.logout()
        again = self.client.get(link, follow=True)
        self.assertContains(again, 'Link not valid')

    def test_weak_password_rejected(self):
        link = self._reset_link()
        r = self.client.get(link, follow=True)
        set_url = r.redirect_chain[-1][0]
        r = self.client.post(set_url, {'new_password1': '123', 'new_password2': '123'})
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD))

    def test_invalid_link(self):
        r = self.client.get(reverse('accounts:password_reset_confirm',
                                    args=['bad', 'bad-token']))
        self.assertContains(r, 'Link not valid')
