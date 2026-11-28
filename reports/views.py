from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe

from accounts.decorators import role_required
from accounts.models import User

from .forms import PriceReportForm, ReportFilterForm
from .models import PriceReport

ALL_ROLES = (User.Role.SHOPPER, User.Role.VENDOR, User.Role.ADMIN)
FORM_METHODS = ('GET', 'HEAD', 'POST')  # anything else (PUT, DELETE, ...) gets 405

DUPLICATE_MESSAGE = ('You already reported this product at this market for that day. '
                     'Edit that report instead.')


def visible_reports(user):
    """Shoppers see only their own reports; Vendors and Admins can see all (read-only for Vendors)."""
    qs = PriceReport.objects.select_related('product', 'market', 'reporter')
    if user.role == User.Role.SHOPPER:
        qs = qs.filter(reporter=user)
    return qs


def own_reports(user):
    """Reports the user may edit: only their own."""
    return PriceReport.objects.select_related('product', 'market').filter(reporter=user)


def deletable_reports(user):
    """Shoppers may delete their own reports; Admins may delete any report (moderation)."""
    qs = PriceReport.objects.select_related('product', 'market', 'reporter')
    if user.role != User.Role.ADMIN:
        qs = qs.filter(reporter=user)
    return qs


def save_report(form):
    """Save in one transaction. The database UNIQUE constraint is the last line of defence against
    double submits: if two identical requests race past the form check, show an error instead of a 500."""
    try:
        with transaction.atomic():
            return form.save()
    except IntegrityError:
        form.add_error(None, DUPLICATE_MESSAGE)
        return None


@role_required(*ALL_ROLES)
@require_safe
def report_list(request):
    reports = visible_reports(request.user)
    form = ReportFilterForm(request.GET or None)
    filters = {}
    if form.is_bound:
        form.is_valid()  # fills cleaned_data with the valid fields
        filters = form.cleaned_data
        if form.errors:
            messages.error(request, 'Some filter values were not valid and were ignored.')
    if filters.get('q'):
        reports = reports.filter(product__name__icontains=filters['q'])
    if filters.get('market'):
        reports = reports.filter(market=filters['market'])
    page = Paginator(reports, 10).get_page(request.GET.get('page'))  # bad page numbers fall back safely
    query = request.GET.copy()
    query.pop('page', None)
    return render(request, 'reports/report_list.html', {
        'page': page, 'filter_form': form, 'querystring': query.urlencode(),
        # Only Admins see who reported what; Vendors just need the prices.
        'show_reporter': request.user.role == User.Role.ADMIN,
    })


@role_required(*ALL_ROLES)
@require_safe
def report_detail(request, pk):
    report = get_object_or_404(visible_reports(request.user), pk=pk)
    is_owner = report.reporter_id == request.user.pk
    return render(request, 'reports/report_detail.html', {
        'report': report,
        'can_edit': is_owner and request.user.role == User.Role.SHOPPER,
        'can_delete': is_owner or request.user.role == User.Role.ADMIN,
        'show_reporter': is_owner or request.user.role == User.Role.ADMIN,
    })


@role_required(User.Role.SHOPPER)
@require_http_methods(FORM_METHODS)
def report_create(request):
    form = PriceReportForm(request.POST if request.method == 'POST' else None, user=request.user)
    if request.method == 'POST':
        if form.is_valid():
            form.instance.reporter = request.user
            report = save_report(form)
            if report:
                messages.success(request, f'Price report for {report.product} saved. Salamat!')
                return redirect('reports:detail', pk=report.pk)  # redirect after POST: no double submit on refresh
        messages.error(request, 'Could not save the report. Please fix the errors below.')
    return render(request, 'reports/report_form.html', {'form': form, 'is_edit': False})


@role_required(User.Role.SHOPPER)
@require_http_methods(FORM_METHODS)
def report_update(request, pk):
    # Someone else's report is "not found", exactly like a missing one, so IDs cannot be probed.
    report = get_object_or_404(own_reports(request.user), pk=pk)
    form = PriceReportForm(
        request.POST if request.method == 'POST' else None, instance=report, user=request.user)
    if request.method == 'POST':
        if form.is_valid():
            if save_report(form):
                messages.success(request, 'Price report updated.')
                return redirect('reports:detail', pk=report.pk)
        messages.error(request, 'Could not update the report. Please fix the errors below.')
    return render(request, 'reports/report_form.html', {'form': form, 'is_edit': True, 'report': report})


@role_required(User.Role.SHOPPER, User.Role.ADMIN)
@require_http_methods(FORM_METHODS)
def report_delete(request, pk):
    report = get_object_or_404(deletable_reports(request.user), pk=pk)
    if request.method == 'POST':  # GET only shows the confirmation page; it never deletes
        label = f'{report.product} at {report.market}'
        report.delete()
        messages.success(request, f'Price report for {label} was deleted.')
        return redirect('reports:list')
    return render(request, 'reports/report_confirm_delete.html', {'report': report})
