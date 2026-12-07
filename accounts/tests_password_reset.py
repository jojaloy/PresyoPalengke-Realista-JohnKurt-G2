from django.test import TestCase
from django.urls import reverse

from .models import PasswordResetRequest, User

PW = 'Str0ng!Pass#123'
NEW_PW = 'N3w!Secret#456'


def make_user(username, role='shopper'):
    return User.objects.create_user(
        username=username, password=PW, role=role,
        email=f'{username}@example.com', first_name=username.title())


class PasswordResetRequestTests(TestCase):
    def setUp(self):
        self.shopper = make_user('shop')
        self.admin = User.objects.create_superuser('boss', 'boss@example.com', PW)

    def test_login_page_links_to_forgot_password(self):
        r = self.client.get(reverse('accounts:login'))
        self.assertContains(r, reverse('accounts:forgot_password'))

    def test_request_by_username_or_email_creates_one_pending(self):
        self.client.post(reverse('accounts:forgot_password'), {'identifier': 'shop'})
        self.client.post(reverse('accounts:forgot_password'), {'identifier': 'SHOP@example.com'})
        self.assertEqual(PasswordResetRequest.objects.filter(user=self.shopper).count(), 1)

    def test_unknown_account_gets_same_message_and_no_request(self):
        r = self.client.post(reverse('accounts:forgot_password'), {'identifier': 'ghost'}, follow=True)
        self.assertContains(r, 'Request sent')
        self.assertFalse(PasswordResetRequest.objects.exists())

    def test_admin_accounts_cannot_request(self):
        self.client.post(reverse('accounts:forgot_password'), {'identifier': 'boss'})
        self.assertFalse(PasswordResetRequest.objects.exists())

    def test_admin_sets_password_and_user_can_log_in(self):
        req = PasswordResetRequest.objects.create(user=self.shopper)
        self.client.login(username='boss', password=PW)
        r = self.client.post(reverse('accounts:admin_reset_set', args=[req.pk]),
                             {'new_password1': NEW_PW, 'new_password2': NEW_PW})
        self.assertRedirects(r, reverse('accounts:admin_dashboard'))
        req.refresh_from_db()
        self.assertEqual(req.status, PasswordResetRequest.Status.DONE)
        self.assertEqual(req.resolved_by, self.admin)
        self.client.logout()
        self.assertTrue(self.client.login(username='shop', password=NEW_PW))
        self.assertFalse(self.client.login(username='shop', password=PW))

    def test_admin_can_reject(self):
        req = PasswordResetRequest.objects.create(user=self.shopper)
        self.client.login(username='boss', password=PW)
        self.client.post(reverse('accounts:admin_reset_reject', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.status, PasswordResetRequest.Status.REJECTED)

    def test_non_admin_gets_403(self):
        req = PasswordResetRequest.objects.create(user=self.shopper)
        self.client.login(username='shop', password=PW)
        self.assertEqual(
            self.client.get(reverse('accounts:admin_reset_set', args=[req.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('accounts:admin_reset_reject', args=[req.pk])).status_code, 403)

    def test_resolved_request_cannot_be_reused(self):
        req = PasswordResetRequest.objects.create(
            user=self.shopper, status=PasswordResetRequest.Status.DONE)
        self.client.login(username='boss', password=PW)
        self.assertEqual(
            self.client.get(reverse('accounts:admin_reset_set', args=[req.pk])).status_code, 404)
