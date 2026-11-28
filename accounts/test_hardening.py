"""PD3 hardening tests for the Standard Features (registration, login/logout, dashboards, profile)."""
import io
import os
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .forms import ProfileForm, RegisterForm
from .models import User
from .tests import PW, make_user


class LoginAndRedirectTests(TestCase):
    def setUp(self):
        self.shopper = make_user('shop', 'shopper')

    def login_with_next(self, target):
        return self.client.post(reverse('accounts:login'), {'username': 'shop', 'password': PW, 'next': target})

    def test_login_will_not_redirect_to_another_site(self):
        r = self.login_with_next('https://evil.example.com/steal')
        self.assertRedirects(r, reverse('accounts:shopper_dashboard'))

    def test_login_follows_a_safe_internal_next(self):
        r = self.login_with_next(reverse('reports:list'))
        self.assertRedirects(r, reverse('reports:list'))

    def test_password_change_requires_login(self):
        url = reverse('accounts:password_change')
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")
        self.assertEqual(self.client.post(url, {}).status_code, 302)

    def test_register_page_shows_password_rules_as_a_real_list(self):
        r = self.client.get(reverse('accounts:register'))
        self.assertContains(r, '<ul>')
        self.assertNotContains(r, '&lt;ul&gt;')


class UnexpectedRoleTests(TestCase):
    def test_unknown_role_goes_to_profile_instead_of_crashing(self):
        user = make_user('odd', 'shopper')
        User.objects.filter(pk=user.pk).update(role='bogus')
        self.client.login(username='odd', password=PW)
        self.assertRedirects(self.client.get(reverse('accounts:dashboard')), reverse('accounts:profile'))
        for name in ('shopper_dashboard', 'vendor_dashboard', 'admin_dashboard'):
            self.assertEqual(self.client.get(reverse(f'accounts:{name}')).status_code, 403, name)


class RaceConditionTests(TestCase):
    def test_register_with_a_just_taken_username_shows_an_error(self):
        data = {'username': 'juan', 'first_name': 'Juan', 'last_name': 'Cruz', 'email': 'juan@example.com',
                'role': 'shopper', 'password1': PW, 'password2': PW}
        with mock.patch.object(RegisterForm, 'save', side_effect=IntegrityError):
            r = self.client.post(reverse('accounts:register'), data)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'just taken')
        self.assertFalse(User.objects.filter(username='juan').exists())

    def test_profile_save_failure_shows_an_error_and_keeps_old_data(self):
        user = make_user('a', 'shopper')
        self.client.login(username='a', password=PW)
        with mock.patch.object(ProfileForm, 'save', side_effect=IntegrityError):
            r = self.client.post(reverse('accounts:profile_edit'), {
                'first_name': 'New', 'last_name': 'Name', 'email': 'new@example.com'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'already used')
        user.refresh_from_db()
        self.assertEqual(user.email, 'a@example.com')


class ProfileValidationTests(TestCase):
    def setUp(self):
        self.user = make_user('a', 'shopper')
        self.client.login(username='a', password=PW)

    def post_profile(self, **files):
        return self.client.post(reverse('accounts:profile_edit'), {
            'first_name': 'A', 'last_name': 'A', 'email': 'a@example.com', **files})

    def test_contact_number_is_validated_on_the_model(self):
        for bad in ('abc', '12345', '+6391712345678901'):
            user = User(username='x', email='x@example.com', contact_number=bad)
            with self.assertRaises(ValidationError) as ctx:
                user.full_clean(exclude=['password'])
            self.assertIn('contact_number', ctx.exception.message_dict, bad)
        User(username='x', email='x@example.com', contact_number='09171234567').full_clean(exclude=['password'])

    def test_profile_photo_must_be_an_image(self):
        fake = SimpleUploadedFile('photo.png', b'this is not an image', content_type='image/png')
        r = self.post_profile(profile_photo=fake)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Could not update profile')
        self.user.refresh_from_db()
        self.assertFalse(self.user.profile_photo)

    def test_profile_photo_over_2mb_is_rejected(self):
        buffer = io.BytesIO()
        Image.frombytes('RGB', (1100, 1100), os.urandom(1100 * 1100 * 3)).save(buffer, 'PNG')  # random noise = big PNG
        self.assertGreater(buffer.tell(), 2 * 1024 * 1024)
        big = SimpleUploadedFile('big.png', buffer.getvalue(), content_type='image/png')
        r = self.post_profile(profile_photo=big)
        self.assertContains(r, '2 MB or smaller')
        self.user.refresh_from_db()
        self.assertFalse(self.user.profile_photo)
