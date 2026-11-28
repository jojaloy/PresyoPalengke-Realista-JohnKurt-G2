"""PD3 hardening tests for the core feature (Price Reporting).

Covers: login required, role checks inside the views, blocked access to another user's record by
changing the ID, invalid input never saved, safe 404s (no crashes), duplicate-submit handling,
HTML escaping and query counts.
"""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from . import tests as base
from .forms import PriceReportForm
from .models import Market, PriceReport, Product

HUGE_ID = 99999999999999999999  # bigger than any database integer


class LoginRequiredTests(base.ReportTestBase):
    def setUp(self):
        super().setUp()
        self.report = base.make_report(self.shopper, self.product, self.market)

    def urls(self):
        pk = self.report.pk
        return [reverse('reports:list'), reverse('reports:create'), reverse('reports:detail', args=[pk]),
                reverse('reports:update', args=[pk]), reverse('reports:delete', args=[pk])]

    def test_every_report_page_redirects_logged_out_users_to_login(self):
        for url in self.urls():
            r = self.client.get(url)
            self.assertRedirects(r, f"{reverse('accounts:login')}?next={url}", msg_prefix=url)

    def test_logged_out_post_cannot_change_or_delete(self):
        self.client.post(reverse('reports:update', args=[self.report.pk]), self.data(price='1.00'))
        self.client.post(reverse('reports:delete', args=[self.report.pk]))
        self.client.post(reverse('reports:create'), self.data(notes='anon'))
        self.report.refresh_from_db()
        self.assertEqual(self.report.price, Decimal('50.00'))
        self.assertEqual(PriceReport.objects.count(), 1)


class BlockedAccessTests(base.ReportTestBase):
    """A user must not view or edit another user's record by changing the ID in the URL."""

    def setUp(self):
        super().setUp()
        self.mine = base.make_report(self.shopper, self.product, self.market)
        self.theirs = base.make_report(self.other, self.product2, self.market, price=Decimal('80.00'))

    def test_shopper_cannot_view_edit_or_delete_another_shoppers_report(self):
        self.login(self.shopper)
        pk = self.theirs.pk
        self.assertEqual(self.client.get(reverse('reports:detail', args=[pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('reports:update', args=[pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('reports:update', args=[pk]), self.data(price='1.00')).status_code, 404)
        self.assertEqual(self.client.get(reverse('reports:delete', args=[pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('reports:delete', args=[pk])).status_code, 404)
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.price, Decimal('80.00'))

    def test_other_shoppers_report_looks_like_a_missing_one(self):
        # Same status for "belongs to someone else" and "does not exist": IDs cannot be probed.
        self.login(self.shopper)
        for name in ('detail', 'update', 'delete'):
            existing = self.client.get(reverse(f'reports:{name}', args=[self.theirs.pk]))
            missing = self.client.get(reverse(f'reports:{name}', args=[self.theirs.pk + 1000]))
            self.assertEqual(existing.status_code, missing.status_code, name)

    def test_vendor_is_blocked_from_changing_reports(self):
        self.login(self.vendor)
        for name in ('update', 'delete'):
            url = reverse(f'reports:{name}', args=[self.mine.pk])
            self.assertEqual(self.client.get(url).status_code, 403, name)
            self.assertEqual(self.client.post(url, self.data()).status_code, 403, name)
        self.assertEqual(PriceReport.objects.count(), 2)

    def test_admin_can_moderate_but_not_edit_or_create(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse('reports:update', args=[self.mine.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('reports:create')).status_code, 403)
        self.assertEqual(self.client.post(reverse('reports:delete', args=[self.theirs.pk])).status_code, 302)
        self.assertFalse(PriceReport.objects.filter(pk=self.theirs.pk).exists())

    def test_vendor_cannot_see_which_shopper_reported(self):
        self.login(self.vendor)
        self.assertNotContains(self.client.get(reverse('reports:list')), 'shopper1')
        self.assertNotContains(self.client.get(reverse('reports:detail', args=[self.mine.pk])), 'Reported by')

    def test_admin_and_owner_still_see_the_reporter(self):
        self.login(self.admin)
        self.assertContains(self.client.get(reverse('reports:list')), 'shopper1')
        self.login(self.shopper)
        self.assertContains(self.client.get(reverse('reports:detail', args=[self.mine.pk])), 'Reported by')


class InvalidUrlsAndMethodsTests(base.ReportTestBase):
    def test_missing_and_huge_ids_give_404_not_a_crash(self):
        for user in (self.shopper, self.vendor, self.admin):
            self.login(user)
            for pk in (999999, HUGE_ID):
                self.assertEqual(self.client.get(reverse('reports:detail', args=[pk])).status_code, 404, (user, pk))
        self.login(self.shopper)
        for pk in (999999, HUGE_ID):
            self.assertEqual(self.client.get(reverse('reports:update', args=[pk])).status_code, 404)
            self.assertEqual(self.client.post(reverse('reports:delete', args=[pk])).status_code, 404)
        self.login(self.admin)
        self.assertEqual(self.client.post(reverse('reports:delete', args=[999999])).status_code, 404)

    def test_non_numeric_id_is_404(self):
        self.login(self.shopper)
        self.assertEqual(self.client.get('/reports/abc/').status_code, 404)
        self.assertEqual(self.client.get('/reports/-1/edit/').status_code, 404)

    def test_unsupported_http_methods_get_405(self):
        report = base.make_report(self.shopper, self.product, self.market)
        self.login(self.shopper)
        self.assertEqual(self.client.put(reverse('reports:list')).status_code, 405)
        self.assertEqual(self.client.post(reverse('reports:list')).status_code, 405)
        self.assertEqual(self.client.post(reverse('reports:detail', args=[report.pk])).status_code, 405)
        self.assertEqual(self.client.delete(reverse('reports:delete', args=[report.pk])).status_code, 405)
        self.assertEqual(self.client.put(reverse('reports:update', args=[report.pk])).status_code, 405)
        self.assertTrue(PriceReport.objects.filter(pk=report.pk).exists())

    def test_get_never_deletes(self):
        report = base.make_report(self.shopper, self.product, self.market)
        for user in (self.shopper, self.admin):
            self.login(user)
            self.assertEqual(self.client.get(reverse('reports:delete', args=[report.pk])).status_code, 200)
        self.assertTrue(PriceReport.objects.filter(pk=report.pk).exists())


class InvalidInputTests(base.ReportTestBase):
    def test_bad_input_is_never_saved(self):
        self.login(self.shopper)
        bad_payloads = {
            'no product': {'product': ''},
            'unknown product': {'product': 99999},
            'non-numeric market': {'market': 'abc'},
            'bad unit': {'unit': 'bogus'},
            'price NaN': {'price': 'NaN'},
            'price infinity': {'price': 'Infinity'},
            'price too precise': {'price': '10.123'},
            'price below minimum': {'price': '0.001'},
            'price above maximum': {'price': '10000.01'},
            'notes too long': {'notes': 'x' * 256},
            'bad date': {'date_observed': '2026-13-45'},
            'missing date': {'date_observed': ''},
        }
        for label, override in bad_payloads.items():
            r = self.client.post(reverse('reports:create'), self.data(**override))
            self.assertEqual(r.status_code, 200, label)  # form shown again with errors, no crash
            self.assertContains(r, 'Could not save the report', msg_prefix=label)
        self.assertEqual(PriceReport.objects.count(), 0)

    def test_future_date_is_rejected_by_the_model_too(self):
        report = PriceReport(
            reporter=self.shopper, product=self.product, market=self.market, price=Decimal('10'),
            date_observed=timezone.localdate() + timedelta(days=1))
        with self.assertRaises(ValidationError) as ctx:
            report.full_clean()
        self.assertIn('date_observed', ctx.exception.message_dict)

    def test_html_in_notes_is_escaped_on_output(self):
        self.login(self.shopper)
        payload = '<script>alert(1)</script>'
        r = self.client.post(reverse('reports:create'), self.data(notes=payload), follow=True)
        self.assertContains(r, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(r, payload)

    def test_invalid_list_filters_show_a_message_and_do_not_crash(self):
        self.login(self.shopper)
        base.make_report(self.shopper, self.product, self.market)
        for query in ({'market': 'abc'}, {'market': 99999}, {'q': 'x' * 200}):
            r = self.client.get(reverse('reports:list'), query)
            self.assertEqual(r.status_code, 200, query)
            self.assertContains(r, 'not valid', msg_prefix=str(query))
        for page in ('abc', '-3', '9999'):
            self.assertEqual(self.client.get(reverse('reports:list'), {'page': page}).status_code, 200, page)


class DataIntegrityTests(base.ReportTestBase):
    def test_duplicate_submit_race_shows_an_error_instead_of_a_500(self):
        # Simulate two identical requests racing past the form's duplicate check:
        # the database UNIQUE constraint rejects the second one and the view handles it.
        base.make_report(self.shopper, self.product, self.market)
        self.login(self.shopper)
        with mock.patch.object(PriceReportForm, 'clean', lambda form: form.cleaned_data):
            r = self.client.post(reverse('reports:create'), self.data())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'already reported')
        self.assertEqual(PriceReport.objects.count(), 1)

    def test_save_failure_in_update_is_handled_and_keeps_old_data(self):
        report = base.make_report(self.shopper, self.product, self.market)
        self.login(self.shopper)
        with mock.patch.object(PriceReportForm, 'save', side_effect=IntegrityError):
            r = self.client.post(reverse('reports:update', args=[report.pk]), self.data(price='99.00'))
        self.assertEqual(r.status_code, 200)
        report.refresh_from_db()
        self.assertEqual(report.price, Decimal('50.00'))

    def test_successful_post_redirects_so_refresh_cannot_resubmit(self):
        self.login(self.shopper)
        r = self.client.post(reverse('reports:create'), self.data())
        self.assertEqual(r.status_code, 302)
        self.client.get(r['Location'])
        self.client.get(r['Location'])
        self.assertEqual(PriceReport.objects.count(), 1)

    def test_editing_a_report_whose_market_was_deactivated_still_works(self):
        report = base.make_report(self.shopper, self.product, self.market)
        Market.objects.filter(pk=self.market.pk).update(is_active=False)
        self.login(self.shopper)
        r = self.client.post(reverse('reports:update', args=[report.pk]), self.data(price='61.00'), follow=True)
        self.assertContains(r, 'updated')
        report.refresh_from_db()
        self.assertEqual(report.price, Decimal('61.00'))

    def test_deactivated_market_cannot_be_chosen_for_a_new_report(self):
        Market.objects.filter(pk=self.market.pk).update(is_active=False)
        self.login(self.shopper)
        self.client.post(reverse('reports:create'), self.data())
        self.assertEqual(PriceReport.objects.count(), 0)

    def test_database_rejects_non_positive_price(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PriceReport.objects.create(
                reporter=self.shopper, product=self.product, market=self.market,
                price=Decimal('0'), date_observed=timezone.localdate())


class QueryCountTests(base.ReportTestBase):
    def count_list_queries(self):
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.client.get(reverse('reports:list')).status_code, 200)
        return len(ctx)

    def test_list_page_query_count_does_not_grow_with_rows(self):
        self.login(self.admin)
        base.make_report(self.shopper, self.product, self.market)
        few = self.count_list_queries()
        for i in range(8):
            product = Product.objects.create(name=f'Extra product {i}')
            base.make_report(self.other, product, self.market)
        self.assertEqual(self.count_list_queries(), few)  # select_related: no N+1 queries
