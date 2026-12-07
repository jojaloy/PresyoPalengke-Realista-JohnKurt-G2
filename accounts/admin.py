from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import PasswordResetRequest, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('PresyoPalengke', {'fields': ('role', 'contact_number', 'preferred_markets', 'profile_photo')}),
    )
    list_display = ('username', 'email', 'role', 'is_active')
    list_filter = ('role', 'is_active')


@admin.register(PasswordResetRequest)
class PasswordResetRequestAdmin(admin.ModelAdmin):
    list_display = ('user', 'status', 'created_at', 'resolved_at', 'resolved_by')
    list_filter = ('status',)

