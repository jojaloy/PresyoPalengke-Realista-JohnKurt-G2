from django.core.exceptions import ValidationError
from django.utils import timezone


def validate_not_future(value):
    """A price cannot be observed in the future (checked on the model so Admin and forms both enforce it)."""
    if value > timezone.localdate():
        raise ValidationError('The date cannot be in the future.')
