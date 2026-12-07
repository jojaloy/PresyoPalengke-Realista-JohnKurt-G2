import re

from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

# Philippine mobile number, e.g. 09171234567 or +639171234567 (shared by the model and the profile form).
PHONE_RE = re.compile(r'^(\+63|0)\d{10}$')
PHONE_ERROR = 'Enter a valid PH number, e.g. 09171234567 or +639171234567.'


class User(AbstractUser):
    """Custom user: Django's built-in auth (hashed passwords) plus a role and profile fields."""

    class Role(models.TextChoices):
        SHOPPER = 'shopper', 'Shopper'
        VENDOR = 'vendor', 'Vendor'
        ADMIN = 'admin', 'Admin'

    email = models.EmailField('email address', unique=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.SHOPPER)
    contact_number = models.CharField(
        max_length=20, blank=True, validators=[RegexValidator(PHONE_RE, PHONE_ERROR)])
    preferred_markets = models.CharField(
        max_length=255, blank=True,
        help_text='Markets you visit often (e.g. Carbon Market, Bulacao Market).',
    )
    profile_photo = models.ImageField(upload_to='profile_photos/', blank=True, null=True)

    def save(self, *args, **kwargs):
        # Normalise email so uniqueness is case-insensitive in practice.
        if self.email:
            self.email = self.email.strip().lower()
        # Superusers (createsuperuser) are Admins.
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def is_shopper(self):
        return self.role == self.Role.SHOPPER

    @property
    def is_vendor(self):
        return self.role == self.Role.VENDOR

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    def __str__(self):
        return f'{self.username} ({self.get_role_display()})'


class PasswordResetRequest(models.Model):
    """A user's "I forgot my password" request. An Admin resolves it by setting a new password."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        DONE = 'done', 'Resolved'
        REJECTED = 'rejected', 'Rejected'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reset_requests')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.username} – {self.get_status_display()}'

