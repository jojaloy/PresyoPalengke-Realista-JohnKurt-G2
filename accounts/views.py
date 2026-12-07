from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from reports.models import PriceReport

from .decorators import role_required
from .forms import LoginForm, ProfileForm, RegisterForm, ResetRequestForm
from .models import PasswordResetRequest, User

DASHBOARD_BY_ROLE = {
    User.Role.SHOPPER: 'accounts:shopper_dashboard',
    User.Role.VENDOR: 'accounts:vendor_dashboard',
    User.Role.ADMIN: 'accounts:admin_dashboard',
}


def dashboard_name_for(user):
    """URL name of the user's dashboard; an unknown role falls back to the profile page instead of crashing."""
    return DASHBOARD_BY_ROLE.get(user.role, 'accounts:profile')


def home(request):
    if request.user.is_authenticated:
        return redirect('accounts:dashboard')
    return redirect('accounts:login')


def register(request):
    if request.user.is_authenticated:
        return redirect('accounts:dashboard')
    form = RegisterForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST':
        if form.is_valid():
            try:
                with transaction.atomic():
                    user = form.save()
            except IntegrityError:  # someone took the username/email between the form check and the save
                form.add_error(None, 'That username or email was just taken. Please choose another.')
            else:
                login(request, user)
                messages.success(request, f'Welcome, {user.first_name}! Your account has been created.')
                return redirect('accounts:dashboard')
        messages.error(request, 'Registration failed. Please fix the errors below.')
    return render(request, 'accounts/register.html', {'form': form})


class UserLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        messages.success(self.request, f'Welcome back, {form.get_user().first_name or form.get_user().username}!')
        return super().form_valid(form)

    def get_success_url(self):
        # Honour ?next= when safe, otherwise go to the role dashboard.
        return self.get_redirect_url() or reverse(dashboard_name_for(self.request.user))


class UserPasswordChangeView(PasswordChangeView):
    """Logged-in users change their own password; they stay logged in afterwards."""
    template_name = 'accounts/password_change.html'
    success_url = reverse_lazy('accounts:profile')

    def form_valid(self, form):
        messages.success(self.request, 'Your password has been changed.')
        return super().form_valid(form)

    def form_invalid(self, form):
        messages.error(self.request, 'Could not change password. Please fix the errors below.')
        return super().form_invalid(form)


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, 'You have been logged out.')
    return redirect('accounts:login')


def forgot_password(request):
    """Public page: file a reset request. An Admin sets the new password from their dashboard."""
    if request.user.is_authenticated:
        return redirect('accounts:dashboard')
    form = ResetRequestForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        ident = form.cleaned_data['identifier'].strip()
        # Admin accounts are excluded: they reset via `manage.py changepassword`.
        user = (User.objects
                .filter(Q(username__iexact=ident) | Q(email__iexact=ident), is_active=True)
                .exclude(role=User.Role.ADMIN)
                .first())
        if user and not PasswordResetRequest.objects.filter(
                user=user, status=PasswordResetRequest.Status.PENDING).exists():
            PasswordResetRequest.objects.create(user=user)
        # Same message whether or not the account exists, so usernames can't be probed.
        messages.success(
            request,
            'Request sent. If that account exists, an admin will set a new password for you. '
            'Please contact the admin to get it.')
        return redirect('accounts:login')
    return render(request, 'accounts/forgot_password.html', {'form': form})


@login_required
def dashboard(request):
    """Send each user to the dashboard for their role."""
    return redirect(dashboard_name_for(request.user))


@role_required(User.Role.SHOPPER)
def shopper_dashboard(request):
    mine = PriceReport.objects.filter(reporter=request.user).select_related('product', 'market')
    return render(request, 'dashboards/shopper.html', {
        'my_report_count': mine.count(),
        'my_recent_reports': mine[:5],
    })


@role_required(User.Role.VENDOR)
def vendor_dashboard(request):
    reports = PriceReport.objects.select_related('product', 'market')
    return render(request, 'dashboards/vendor.html', {
        'report_count': reports.count(),
        'recent_reports': reports[:5],
    })


@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    resets = PasswordResetRequest.objects.select_related('user')
    context = {
        'total_users': User.objects.count(),
        'shopper_count': User.objects.filter(role=User.Role.SHOPPER).count(),
        'vendor_count': User.objects.filter(role=User.Role.VENDOR).count(),
        'recent_users': User.objects.order_by('-date_joined')[:10],
        'report_count': PriceReport.objects.count(),
        'recent_reports': PriceReport.objects.select_related('product', 'market', 'reporter')[:5],
        'pending_resets': resets.filter(status=PasswordResetRequest.Status.PENDING),
        'recent_resets': resets.exclude(status=PasswordResetRequest.Status.PENDING)[:5],
    }
    return render(request, 'dashboards/admin.html', context)


@role_required(User.Role.ADMIN)
@require_http_methods(('GET', 'HEAD', 'POST'))
def admin_reset_set(request, pk):
    req = get_object_or_404(PasswordResetRequest, pk=pk, status=PasswordResetRequest.Status.PENDING)
    form = SetPasswordForm(req.user, request.POST if request.method == 'POST' else None)
    if request.method == 'POST':
        if form.is_valid():
            with transaction.atomic():
                form.save()  # hashes the password; also ends the user's old sessions
                req.status = PasswordResetRequest.Status.DONE
                req.resolved_at = timezone.now()
                req.resolved_by = request.user
                req.save()
            messages.success(
                request, f'Password for {req.user.username} was updated. Give them the new password.')
            return redirect('accounts:admin_dashboard')
        messages.error(request, 'Could not set the password. Please fix the errors below.')
    return render(request, 'dashboards/admin_reset_set.html', {'form': form, 'req': req})


@role_required(User.Role.ADMIN)
@require_POST
def admin_reset_reject(request, pk):
    req = get_object_or_404(PasswordResetRequest, pk=pk, status=PasswordResetRequest.Status.PENDING)
    req.status = PasswordResetRequest.Status.REJECTED
    req.resolved_at = timezone.now()
    req.resolved_by = request.user
    req.save()
    messages.success(request, f'Request from {req.user.username} was rejected.')
    return redirect('accounts:admin_dashboard')


@login_required
def profile(request):
    # Always the logged-in user's own record; no user id in the URL.
    return render(request, 'accounts/profile.html', {'profile_user': request.user})


@login_required
def profile_edit(request):
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:  # email taken between the form check and the save
                form.add_error('email', 'This email is already used by another account.')
            else:
                messages.success(request, 'Your profile has been updated.')
                return redirect('accounts:profile')
        messages.error(request, 'Could not update profile. Please fix the errors below.')
    else:
        form = ProfileForm(instance=request.user)
    return render(request, 'accounts/profile_edit.html', {'form': form})
