from django.conf import settings
import json
import calendar
import csv
from decimal import Decimal
from datetime import date, datetime, time, timedelta
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse
from django.contrib import messages
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.models import User, Group
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.db.models import Count, Sum, Avg, Q, F, Min, Max
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.urls import reverse
from urllib.parse import urlencode

from .models import (
    CNCMachine,
    FailureCategory,
    FailureSubCategory,
    SparePart,
    BreakdownTicket,
    TicketSpareUsage,
    MachineStateLog,
    CNCProductionData
)
from .focas.simulator import CNCSimulator
from .focas.collector import TelemetryCollector
from .Backend.login_config import LOGIN_CREDENTIALS, LOGIN_ROLES
from .Backend.forms import MachineForm, ProductionSimulationForm
from .templatetags.duration_tags import format_duration

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors


def get_post_login_redirect(user):
    """Determines post-login redirection based on role: Maintenance -> Andon Board, Admin/Developer -> Executive Dashboard."""
    from .Backend.middleware import get_user_role
    role = get_user_role(user)
    if role in ["Maintenance Man", "Maintenance"]:
        return redirect('andon_board')
    return redirect('dashboard')


##############################################################################
# Function Name : login_page
#
# Parameters    : request - The current web request.
#
# Note          : Checks the configured credentials and opens the home page.
##############################################################################
def login_page(request):
    """Authenticate application users and redirect to role-specific home page."""
    if request.user.is_authenticated:
        return get_post_login_redirect(request.user)

    error = ''
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        # 1. Check static predefined demo credentials
        if LOGIN_CREDENTIALS.get(username) == password:
            user, _ = User.objects.get_or_create(username=username)
            user.is_active = True
            user.is_staff = username in ['admin', 'Developer']
            user.is_superuser = username in ['admin', 'Developer']
            user.set_password(password)
            user.save()
            login(request, user)
            return get_post_login_redirect(user)

        # 2. Check dynamically registered users
        auth_user = authenticate(request, username=username, password=password)
        if auth_user is not None:
            login(request, auth_user)
            return get_post_login_redirect(auth_user)

        error = 'Username or password is incorrect.'

    return render(request, 'Login/login.html', {'error': error})


##############################################################################
# Function Name : register_user_view
#
# Parameters    : request - The current web request.
#
# Note          : Allows Admin or Developer users to register new users.
##############################################################################
def register_user_view(request):
    """View to allow Admin or Developer users to register new application users."""
    # Ensure only Admin or Developer can access
    if not (request.user.username in ['admin', 'Developer'] or request.user.is_superuser or request.user.is_staff):
        messages.error(request, "Access restricted: Only Administrators can register new users.")
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        selected_role = request.POST.get('role', 'Customer')

        if not username or not password:
            messages.error(request, "Username and Password are required fields.")
        elif password != confirm_password:
            messages.error(request, "Password confirmation does not match.")
        elif User.objects.filter(username=username).exists():
            messages.error(request, f"User with username '{username}' already exists.")
        else:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name
            )
            if selected_role in ['Customer', 'Admin']:
                user.is_staff = True
            elif selected_role == 'Developer':
                user.is_staff = True
                user.is_superuser = True
            user.save()

            # Store role group
            group, _ = Group.objects.get_or_create(name=selected_role)
            user.groups.add(group)

            messages.success(request, f"User '{username}' registered successfully with role '{selected_role}'!")
            return redirect('register_user')

    registered_users = User.objects.all().order_by('-date_joined')
    return render(request, 'maintenance/register_user.html', {
        'registered_users': registered_users
    })


##############################################################################
# Function Name : logout_page
#
# Parameters    : request - The current web request.
#
# Note          : Signs out the current user and returns to the login page.
##############################################################################
def logout_page(request):
    if request.method == 'POST':
        logout(request)
    return redirect('login')


# ==============================================================================
# 1. EXECUTIVE DASHBOARD & REAL-TIME ANALYTICS (Section 4 of Notes)
# ==============================================================================

def dashboard_view(request):
    """
    Renders the simplified maintenance & breakdown analytics dashboard:
    - Breakdown Incident Overview (Total, In-Progress, Resolved)
    - Repair Speeds (Average MTTR) & Total Downtime Logged
    - Total Maintenance & Spare Parts Expenditure
    - 4M Failure Root-Cause Pareto Analysis (Man, Machine, Material, Method)
    - Breakdown Frequency & Recurrence by CNC Machine
    - Maintenance Cost Expenditure per CNC Machine
    - Machine Breakdown Summary Audit Log
    """
    all_machines = CNCMachine.objects.filter(is_active=True).order_by('line_name', 'machine_code')
    lines = all_machines.values_list('line_name', flat=True).distinct().order_by('line_name')

    selected_line = request.GET.get('line', '')
    selected_machine = request.GET.get('machine', '')
    selected_shift = request.GET.get('shift', '')
    days = int(request.GET.get('days', 30))

    machines = all_machines
    if selected_line == '__unassigned__':
        machines = machines.filter(line_name='')
    elif selected_line:
        machines = machines.filter(line_name=selected_line)

    if selected_machine:
        machines_kpi = machines.filter(machine_code=selected_machine)
    else:
        machines_kpi = machines

    total_machines = machines_kpi.count()

    # Date range filter (default: last 30 days)
    since_date = timezone.now() - timedelta(days=days)

    tickets = BreakdownTicket.objects.filter(alarm_time__gte=since_date)
    if selected_line == '__unassigned__':
        tickets = tickets.filter(machine__line_name='')
    elif selected_line:
        tickets = tickets.filter(machine__line_name=selected_line)

    if selected_machine:
        tickets = tickets.filter(machine__machine_code=selected_machine)

    if selected_shift:
        tickets = tickets.filter(shift=selected_shift)

    total_tickets = tickets.count()
    active_breakdowns_count = tickets.filter(status__in=['OPEN_ALARM', 'ACKNOWLEDGED', 'UNDER_REPAIR']).count()
    resolved_tickets_count = tickets.filter(status__in=['RESOLVED', 'CLOSED_RUNNING']).count()

    # Downtime & MTTR
    mttr_data = tickets.filter(total_downtime_seconds__isnull=False).aggregate(
        avg_downtime=Avg('total_downtime_seconds'),
        total_downtime=Sum('total_downtime_seconds'),
    )
    avg_mttr_sec = int(mttr_data['avg_downtime'] or 0)
    avg_mttr_min = round(avg_mttr_sec / 60, 1)
    total_downtime_seconds = int(mttr_data['total_downtime'] or 0)
    total_downtime_hrs = round(total_downtime_seconds / 3600, 1)

    # 4M Root-Cause Analysis
    category_summary = (
        tickets.filter(failure_sub_category__isnull=False)
        .values('failure_sub_category__category__code', 'failure_sub_category__category__name')
        .annotate(count=Count('id'))
        .order_by('-count')
    )

    # Maintenance Cost Tracking
    cost_data = tickets.aggregate(
        total_cost=Sum('total_spares_cost')
    )
    total_maintenance_cost = cost_data['total_cost'] or Decimal('0.00')

    # Breakdown by Machine
    breakdown_by_machine = (
        tickets.values('machine__machine_code', 'machine__name', 'machine__line_name')
        .annotate(
            fail_count=Count('id'),
            total_downtime=Sum('total_downtime_seconds'),
            total_cost=Sum('total_spares_cost')
        )
        .order_by('-fail_count')
    )

    machine_summary = []
    for item in breakdown_by_machine:
        downtime_sec = item['total_downtime'] or 0
        downtime_hrs = round(downtime_sec / 3600, 1)
        machine_summary.append({
            'code': item['machine__machine_code'],
            'name': item['machine__name'],
            'line': item['machine__line_name'] or 'Unassigned',
            'count': item['fail_count'],
            'downtime_hrs': downtime_hrs,
            'downtime_min': round(downtime_sec / 60, 1),
            'cost': item['total_cost'] or Decimal('0.00')
        })

    # Cost by Machine (Top 10)
    cost_by_machine = (
        tickets.filter(total_spares_cost__gt=0)
        .values('machine__machine_code')
        .annotate(cost=Sum('total_spares_cost'))
        .order_by('-cost')[:10]
    )

    # Currently active / open breakdowns
    active_alarms = tickets.filter(status__in=['OPEN_ALARM', 'ACKNOWLEDGED', 'UNDER_REPAIR']).select_related('machine', 'technician').order_by('-alarm_time')

    # Recent 6 breakdown incidents
    recent_tickets = tickets.select_related('machine', 'technician', 'failure_sub_category__category').order_by('-alarm_time')[:6]

    context = {
        'total_machines': total_machines,
        'days': days,
        'lines': lines,
        'selected_line': selected_line,
        'selected_machine': selected_machine,
        'selected_shift': selected_shift,
        'machines': all_machines,
        'total_tickets': total_tickets,
        'active_breakdowns_count': active_breakdowns_count,
        'resolved_tickets_count': resolved_tickets_count,
        'avg_mttr_min': avg_mttr_min,
        'total_downtime_hrs': total_downtime_hrs,
        'total_maintenance_cost': total_maintenance_cost,
        'category_summary': list(category_summary),
        'cost_by_machine': list(cost_by_machine),
        'machine_summary': machine_summary,
        'active_alarms': active_alarms,
        'recent_tickets': recent_tickets,
    }
    return render(request, 'maintenance/dashboard.html', context)


def api_dashboard_data(request):
    """JSON API for real-time dashboard refresh & charts."""
    machines = CNCMachine.objects.filter(is_active=True).order_by('machine_code')
    machine_list = []
    for m in machines:
        machine_list.append({
            'machine_code': m.machine_code,
            'name': m.name,
            'location': m.location,
            'ip_address': m.ip_address,
            'current_status': m.current_status,
            'status_display': m.get_current_status_display(),
            'last_status_change': m.last_status_change.strftime("%Y-%m-%d %H:%M:%S") if m.last_status_change else ""
        })

    status_counts = {
        'RUNNING': machines.filter(current_status='RUNNING').count(),
        'IDLE': machines.filter(current_status='IDLE').count(),
        'ALARM': machines.filter(current_status='ALARM').count(),
        'EMERGENCY_STOP': machines.filter(current_status='EMERGENCY_STOP').count(),
        'UNDER_MAINTENANCE': machines.filter(current_status='UNDER_MAINTENANCE').count(),
        'OFFLINE': machines.filter(current_status='OFFLINE').count(),
    }
    active_tickets = list(BreakdownTicket.objects.filter(
        status__in=['OPEN_ALARM', 'ACKNOWLEDGED', 'UNDER_REPAIR']
    ).values(
        'id', 'ticket_number', 'machine__machine_code', 'machine__location', 'status', 'trigger_source',
        'focas_alarm_code', 'alarm_time'
    ))

    for t in active_tickets:
        t['alarm_time'] = t['alarm_time'].strftime("%Y-%m-%d %H:%M:%S")

    return JsonResponse({
        'status_counts': status_counts,
        'machines': machine_list,
        'active_tickets': active_tickets,
        'server_time': timezone.now().strftime("%Y-%m-%d %H:%M:%S")
    })


##############################################################################
# Function Name : production_dashboard_view
#
# Parameters    : request - The current web request.
#
# Note          : Shows live CNC status and collected production signals.
##############################################################################
def production_dashboard_view(request):
    """Shows production monitoring data that the current FOCAS collector records."""
    if not getattr(settings, 'ENABLE_PRODUCTION_DASHBOARD', False):
        return redirect('dashboard')

    all_machines = CNCMachine.objects.filter(is_active=True).order_by('line_name', 'machine_code')
    lines = all_machines.values_list('line_name', flat=True).distinct().order_by('line_name')
    selected_line = request.GET.get('line', '')
    selected_machine = request.GET.get('machine', '')
    period = request.GET.get('period', '24h')
    if period not in {'24h', '7d'}:
        period = '24h'

    machines = all_machines
    if selected_line == '__unassigned__':
        machines = machines.filter(line_name='')
    elif selected_line:
        machines = machines.filter(line_name=selected_line)
    machine_options = machines
    if selected_machine:
        machines = machines.filter(machine_code=selected_machine)

    now = timezone.now()
    period_start = now - (timedelta(days=7) if period == '7d' else timedelta(hours=24))
    status_counts = {
        'RUNNING': machines.filter(current_status='RUNNING').count(),
        'IDLE': machines.filter(current_status='IDLE').count(),
        'DOWN': machines.filter(current_status__in=['ALARM', 'EMERGENCY_STOP', 'UNDER_MAINTENANCE']).count(),
        'OFFLINE': machines.filter(current_status='OFFLINE').count(),
    }
    production_totals = CNCProductionData.objects.filter(machine__in=machines).aggregate(
        completed=Sum('completed_quantity'),
        target=Sum('required_part_quantity'),
        remaining=Sum('remaining_quantity'),
    )
    machines_reporting_production = CNCProductionData.objects.filter(
        machine__in=machines,
        part_counter__isnull=False,
    ).count()
    total_completed_quantity = production_totals['completed'] or 0
    total_target_quantity = production_totals['target'] or 0
    total_remaining_quantity = production_totals['remaining']
    if total_remaining_quantity is None:
        total_remaining_quantity = max(0, total_target_quantity - total_completed_quantity)
    production_progress_percent = min(100, round(total_completed_quantity * 100 / total_target_quantity)) if total_target_quantity else 0
    remaining_percent = min(100, round(total_remaining_quantity * 100 / total_target_quantity)) if total_target_quantity else 0
    reporting_percent = round(machines_reporting_production * 100 / machines.count()) if machines.exists() else 0

    state_seconds = {'RUNNING': 0, 'IDLE': 0, 'DOWN': 0, 'OFFLINE': 0}
    state_logs = MachineStateLog.objects.filter(machine__in=machines).filter(
        Q(end_time__isnull=True) | Q(end_time__gte=period_start)
    ).filter(start_time__lte=now)
    bucket_floor = period_start.replace(minute=0, second=0, microsecond=0)
    trend_buckets = []
    bucket_cursor = bucket_floor
    while bucket_cursor < now:
        trend_buckets.append({
            'start': max(bucket_cursor, period_start),
            'end': min(bucket_cursor + timedelta(hours=1), now),
            'seconds': {'RUNNING': 0, 'IDLE': 0, 'DOWN': 0, 'OFFLINE': 0},
        })
        bucket_cursor += timedelta(hours=1)

    for state_log in state_logs:
        log_start = max(state_log.start_time, period_start)
        log_end = min(state_log.end_time or now, now)
        elapsed = max(0, int((log_end - log_start).total_seconds()))
        state_group = state_log.state
        if state_group in ['ALARM', 'EMERGENCY_STOP', 'UNDER_MAINTENANCE']:
            state_group = 'DOWN'
        if state_group in state_seconds:
            state_seconds[state_group] += elapsed
            overlap_cursor = log_start
            while overlap_cursor < log_end:
                bucket_index = int((overlap_cursor - bucket_floor).total_seconds() // 3600)
                if bucket_index >= len(trend_buckets):
                    break
                bucket = trend_buckets[bucket_index]
                overlap_end = min(log_end, bucket['end'])
                bucket['seconds'][state_group] += max(0, int((overlap_end - overlap_cursor).total_seconds()))
                overlap_cursor = overlap_end

    trend_labels = [
        bucket['start'].strftime('%H:%M' if period == '24h' else '%d %b %H:%M')
        for bucket in trend_buckets
    ]
    trend_series = []
    for state_key, state_label, color in [
        ('RUNNING', 'Running', '#2780e7'),
        ('IDLE', 'Idle', '#18ad6d'),
        ('DOWN', 'Down / Maintenance', '#eb5551'),
        ('OFFLINE', 'Offline', '#98a8bd'),
    ]:
        series_values = []
        for bucket in trend_buckets:
            recorded_seconds = sum(bucket['seconds'].values())
            series_values.append(
                round(bucket['seconds'][state_key] * 100 / recorded_seconds, 1)
                if recorded_seconds else None
            )
        trend_series.append({'label': state_label, 'data': series_values, 'borderColor': color})

    active_breakdowns = BreakdownTicket.objects.filter(
        machine__in=machines,
        status__in=['OPEN_ALARM', 'ACKNOWLEDGED', 'UNDER_REPAIR'],
    ).select_related('machine').order_by('-alarm_time')[:8]

    return render(request, 'maintenance/production_dashboard.html', {
        'machines': machines.select_related('production_line', 'production_data'),
        'machine_options': machine_options,
        'lines': lines,
        'selected_line': selected_line,
        'selected_machine': selected_machine,
        'period': period,
        'period_label': 'Last 7 days' if period == '7d' else 'Last 24 hours',
        'machine_count': machines.count(),
        'total_completed_quantity': total_completed_quantity,
        'total_target_quantity': total_target_quantity,
        'total_remaining_quantity': total_remaining_quantity,
        'machines_reporting_production': machines_reporting_production,
        'production_progress_percent': production_progress_percent,
        'remaining_percent': remaining_percent,
        'reporting_percent': reporting_percent,
        'production_gauge_offset': round(236 * (1 - production_progress_percent / 100), 1),
        'remaining_gauge_offset': round(236 * (1 - remaining_percent / 100), 1),
        'reporting_gauge_offset': round(236 * (1 - reporting_percent / 100), 1),
        'status_counts': status_counts,
        'state_labels_json': ['Running', 'Idle', 'Down / Maintenance', 'Offline'],
        'state_values_json': [
            round(state_seconds['RUNNING'] / 3600, 2),
            round(state_seconds['IDLE'] / 3600, 2),
            round(state_seconds['DOWN'] / 3600, 2),
            round(state_seconds['OFFLINE'] / 3600, 2),
        ],
        'state_trend_labels_json': trend_labels,
        'state_trend_series_json': trend_series,
        'state_seconds': state_seconds,
        'active_breakdowns': active_breakdowns,
        'refreshed_at': now,
    })


# ==============================================================================
# 2. CNC MACHINE FLEET & QR CODE ENGINE (Step 3.a)
# ==============================================================================

def machine_list_view(request):
    """Overview of all machines in the fleet with live status badges."""
    machines = CNCMachine.objects.filter(is_active=True).order_by('machine_code')
    lines = CNCMachine.objects.filter(is_active=True).values_list('line_name', flat=True).distinct().order_by('line_name')
    selected_line = request.GET.get('line', '')
    if selected_line == '__unassigned__':
        machines = machines.filter(line_name='')
    elif selected_line:
        machines = machines.filter(line_name=selected_line)
    return render(request, 'maintenance/machine_list.html', {
        'machines': machines,
        'lines': lines,
        'selected_line': selected_line,
    })


##############################################################################
# Function Name : machine_edit_view
#
# Parameters    : request - The current web request.
#                 machine_code - The code of the machine to edit.
#
# Note          : Saves changes to one CNC machine's master data.
##############################################################################
def machine_edit_view(request, machine_code):
    machine = get_object_or_404(CNCMachine, machine_code=machine_code)
    form = MachineForm(request.POST or None, instance=machine)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f"Machine {machine.machine_code} was updated.")
        return redirect('machine_list')
    return render(request, 'maintenance/machine_form.html', {
        'form': form,
        'machine': machine,
    })


##############################################################################
# Function Name : machine_delete_view
#
# Parameters    : request - The current web request.
#                 machine_code - The code of the machine to delete.
#
# Note          : Deletes a machine after the user confirms the action.
##############################################################################
def machine_delete_view(request, machine_code):
    machine = get_object_or_404(CNCMachine, machine_code=machine_code)
    if request.method == 'POST':
        machine_code = machine.machine_code
        machine.delete()
        messages.success(request, f"Machine {machine_code} and its linked history were deleted.")
        return redirect('machine_list')
    return render(request, 'maintenance/machine_confirm_delete.html', {'machine': machine})


def machine_detail_view(request, machine_code):
    """Detailed view for a single machine with history and QR code."""
    machine = get_object_or_404(CNCMachine, machine_code=machine_code)
    recent_tickets = machine.tickets.order_by('-alarm_time')[:10]
    recent_logs = machine.state_logs.order_by('-start_time')[:15]
    return render(request, 'maintenance/machine_detail.html', {
        'machine': machine,
        'recent_tickets': recent_tickets,
        'recent_logs': recent_logs
    })


def qr_print_view(request, machine_code):
    """Printable sticker sheet with high-resolution QR code for machine mounting."""
    machine = get_object_or_404(CNCMachine, machine_code=machine_code)
    if not machine.qr_code_image:
        machine.generate_qr_code()
        machine.save()
    return render(request, 'maintenance/qr_print.html', {'machine': machine})


# ==============================================================================
# 3. TECHNICIAN MOBILE QR SCANNER & ATTENDANCE LOGGING (Steps 3.a & 3.b)
# ==============================================================================


def record_breakdown_action(request):
    """
    Directly initiates a breakdown record for a CNC machine.
    Records the logged-in maintenance user and current timestamp,
    then redirects directly to the breakdown details editor (ticket_detail)
    so the maintenance team can log 4M cause, symptom notes, spares, and resolution.
    """
    machine_code = (request.POST.get('machine_code') or request.GET.get('machine_code') or '').strip()

    if not machine_code:
        messages.error(request, "Please select a machine to record breakdown details.")
        return redirect('ticket_list')

    machine = CNCMachine.objects.filter(machine_code=machine_code).first() or CNCMachine.objects.filter(machine_code__iexact=machine_code).first()
    if not machine:
        messages.error(request, f"Machine '{machine_code}' was not found. Please select an active machine.")
        return redirect('ticket_list')
    now = timezone.now()

    # Determine shift based on current hour
    hour = now.hour
    if 6 <= hour < 14:
        shift = 'Shift A'
    elif 14 <= hour < 22:
        shift = 'Shift B'
    else:
        shift = 'Shift C'

    tech = request.user if request.user.is_authenticated else (User.objects.filter(is_staff=True).first() or User.objects.first())

    # Check if there is an in-progress ticket that needs completion
    active_ticket = BreakdownTicket.objects.filter(
        machine=machine,
        status__in=['OPEN_ALARM', 'ACKNOWLEDGED', 'UNDER_REPAIR']
    ).order_by('-alarm_time').first()

    if active_ticket and not request.GET.get('new'):
        if request.user.is_authenticated and not active_ticket.technician:
            active_ticket.technician = tech
            active_ticket.save(update_fields=['technician'])
        messages.info(request, f"Resuming active breakdown record {active_ticket.ticket_number} for {machine.machine_code}.")
        return redirect('ticket_detail', ticket_id=active_ticket.id)

    ticket = BreakdownTicket.objects.create(
        machine=machine,
        trigger_source='MANUAL',
        status='UNDER_REPAIR',
        shift=shift,
        alarm_time=now,
        scan_time=now,
        technician=tech,
    )

    messages.success(request, f"Breakdown record created for {machine.machine_code}. Enter details below.")
    return redirect('ticket_detail', ticket_id=ticket.id)


def scanner_view(request):
    """
    Mobile & device camera QR scanner page.
    Supports general scanning or targeted verification for a specific machine / ticket.
    """
    machines = CNCMachine.objects.filter(is_active=True).order_by('machine_code')
    target_machine = request.GET.get('target_machine', '')
    ticket_id = request.GET.get('ticket_id', '')

    target_obj = None
    target_ticket = None

    if target_machine:
        target_obj = CNCMachine.objects.filter(machine_code=target_machine).first()
    if ticket_id:
        target_ticket = BreakdownTicket.objects.filter(id=ticket_id).first()

    return render(request, 'maintenance/scanner.html', {
        'machines': machines,
        'target_machine': target_machine,
        'target_obj': target_obj,
        'target_ticket': target_ticket,
        'ticket_id': ticket_id,
    })


def scan_machine_action(request, machine_code):
    """
    Step 3.a & 3.b: Triggered when QR code on CNC machine is verified via camera scan.
    Logs scan time (t_scan), records attendance, and transitions ticket to ACKNOWLEDGED.
    """
    machine = get_object_or_404(CNCMachine, machine_code=machine_code)
    now = timezone.now()
    ticket_id = request.GET.get('ticket_id')

    # If ticket_id was specified, validate that ticket belongs to this machine
    if ticket_id:
        target_ticket = BreakdownTicket.objects.filter(id=ticket_id).first()
        if target_ticket and target_ticket.machine.machine_code != machine_code:
            messages.error(
                request,
                f"❌ Invalid QR Code Mismatch! Scanned QR for machine '{machine_code}', but ticket {target_ticket.ticket_number} is for machine '{target_ticket.machine.machine_code}'."
            )
            return redirect(f"/scanner/?target_machine={target_ticket.machine.machine_code}&ticket_id={target_ticket.id}")

    # Look for active breakdown ticket (either specified or open)
    open_ticket = None
    if ticket_id:
        open_ticket = BreakdownTicket.objects.filter(id=ticket_id, machine=machine, status='OPEN_ALARM').first()
    
    if not open_ticket:
        open_ticket = BreakdownTicket.objects.filter(
            machine=machine,
            status='OPEN_ALARM'
        ).order_by('-alarm_time').first()

    if open_ticket:
        # Step 3.b: Log time of scan (t_scan)
        open_ticket.scan_time = now
        open_ticket.status = 'ACKNOWLEDGED'
        if request.user.is_authenticated:
            open_ticket.technician = request.user
        else:
            default_tech = User.objects.filter(username='tech_john').first() or User.objects.first()
            open_ticket.technician = default_tech

        open_ticket.recalculate_durations()
        open_ticket.save()

        # Update machine status to indicate technician is attending
        machine.current_status = 'UNDER_MAINTENANCE'
        machine.save(update_fields=['current_status'])

        messages.success(
            request,
            f"Physical QR Verified! Attendance logged for {machine.machine_code}. Response Time: {open_ticket.formatted_response_time}"
        )
        return redirect('ticket_detail', ticket_id=open_ticket.id)

    # Check if there is a ticket already in progress
    in_progress = BreakdownTicket.objects.filter(
        machine=machine,
        status__in=['ACKNOWLEDGED', 'UNDER_REPAIR']
    ).first()

    if in_progress:
        messages.info(request, f"Ticket {in_progress.ticket_number} is already in progress for {machine.machine_code}.")
        return redirect('ticket_detail', ticket_id=in_progress.id)

    # If no open alarm, inform user that alarms must be triggered by machine controller
    messages.warning(request, f"No active breakdown alarm on {machine.machine_code}. Alarms can only be triggered directly from the machine controller.")
    return redirect('machine_detail', machine_code=machine.machine_code)


# ==============================================================================
# 4. MAINTENANCE DIAGNOSIS & RESOLUTION WORKFLOW (Steps 3.c – 3.g)
# ==============================================================================

def ticket_detail_view(request, ticket_id):
    """
    Primary technician resolution interface:
    - Step 3.c & 3.d: 4M Failure Category & Sub-Category selection
    - Step 3.e: Spares / Tools replacement logging & automatic cost computation
    - Step 3.f: Complete Resolution (t_resolve)
    - Step 3.g: Production Resumption (t_run)
    """
    ticket = get_object_or_404(BreakdownTicket, id=ticket_id)
    categories = FailureCategory.objects.filter(is_active=True).prefetch_related('sub_categories')
    spare_parts = SparePart.objects.filter(is_active=True).order_by('part_name')

    if request.method == 'POST':
        action = request.POST.get('action')

        # ----------------------------------------------------------------------
        # Step 3.c & 3.d: Submit 4M Diagnosis
        # ----------------------------------------------------------------------
        if action == 'submit_diagnosis':
            sub_cat_id = request.POST.get('sub_category_id')
            symptom_notes = request.POST.get('symptom_notes', '')

            if sub_cat_id:
                ticket.failure_sub_category = get_object_or_404(FailureSubCategory, id=sub_cat_id)
            ticket.symptom_notes = symptom_notes
            ticket.diagnosed_time = timezone.now()
            if request.user.is_authenticated:
                ticket.technician = request.user
            if not ticket.scan_time:
                ticket.scan_time = ticket.diagnosed_time
            ticket.status = 'UNDER_REPAIR'
            ticket.save()
            messages.success(request, "4M Failure Diagnosis recorded successfully!")
            return redirect('ticket_detail', ticket_id=ticket.id)

        # ----------------------------------------------------------------------
        # Add Replaced Spare Part / Tool
        # ----------------------------------------------------------------------
        elif action == 'add_spare':
            part_code = request.POST.get('part_code')
            qty_str = request.POST.get('quantity', '1')
            notes = request.POST.get('notes', '')

            try:
                qty = Decimal(qty_str)
                part = get_object_or_404(SparePart, part_code=part_code)
                TicketSpareUsage.objects.create(
                    ticket=ticket,
                    spare_part=part,
                    quantity=qty,
                    unit_price_at_use=part.unit_price,
                    notes=notes
                )
                messages.success(request, f"Added {qty}x {part.part_name} (₹{part.unit_price * qty}) to repair log.")
            except Exception as e:
                messages.error(request, f"Error adding spare part: {e}")
            return redirect('ticket_detail', ticket_id=ticket.id)

        # ----------------------------------------------------------------------
        # Remove Spare Part
        # ----------------------------------------------------------------------
        elif action == 'remove_spare':
            usage_id = request.POST.get('usage_id')
            usage = get_object_or_404(TicketSpareUsage, id=usage_id, ticket=ticket)
            usage.delete()
            messages.info(request, "Spare part removed from log.")
            return redirect('ticket_detail', ticket_id=ticket.id)

        # ----------------------------------------------------------------------
        # Step 3.f: Complete Repair & Resolution (t_resolve)
        # ----------------------------------------------------------------------
        elif action == 'complete_repair':
            res_notes = request.POST.get('resolution_notes', '')
            now = timezone.now()
            machine = ticket.machine

            # SAFETY CHECK: Poll live machine status via FOCAS only if FOCAS is enabled
            if getattr(settings, 'ENABLE_FANUC_FOCAS', False):
                try:
                    success, result = TelemetryCollector.poll_focas_machine(machine)
                    if success:
                        machine.refresh_from_db()
                except Exception:
                    pass

                # Block completion if machine is STILL in ALARM or EMERGENCY_STOP
                if machine.current_status in ['ALARM', 'EMERGENCY_STOP']:
                    messages.error(
                        request,
                        f"⚠️ CANNOT COMPLETE REPAIR! Machine {machine.machine_code} is still reporting an active '{machine.get_current_status_display()}' state from the CNC controller. Please check the machine, clear the physical alarm on the control panel, and try again."
                    )
                    return redirect('ticket_detail', ticket_id=ticket.id)

            ticket.resolution_notes = res_notes
            ticket.resolve_time = now
            ticket.status = 'RESOLVED'
            if request.user.is_authenticated and not ticket.technician:
                ticket.technician = request.user
            if not ticket.scan_time:
                ticket.scan_time = ticket.diagnosed_time or ticket.alarm_time or now
            ticket.recalculate_durations()
            ticket.save()

            # Machine status updated to IDLE if FANUC FOCAS is enabled
            if getattr(settings, 'ENABLE_FANUC_FOCAS', False):
                machine.current_status = 'IDLE'
                machine.save(update_fields=['current_status'])

            messages.success(
                request,
                f"Repair Completed! Resolution time logged (MTTR: {ticket.total_downtime_seconds // 60}m). Machine is now IDLE ready for production."
            )
            return redirect('ticket_detail', ticket_id=ticket.id)

        # ----------------------------------------------------------------------
        # Step 3.g: Production Resumption (t_run)
        # ----------------------------------------------------------------------
        elif action == 'resume_production':
            now = timezone.now()
            ticket.next_run_time = now
            ticket.status = 'CLOSED_RUNNING'
            ticket.recalculate_durations()
            ticket.save()

            machine = ticket.machine
            if getattr(settings, 'ENABLE_FANUC_FOCAS', False):
                machine.current_status = 'RUNNING'
                machine.save(update_fields=['current_status'])

            messages.success(request, f"Machine {machine.machine_code} resumed production! Ticket closed.")
            return redirect('ticket_detail', ticket_id=ticket.id)

    return render(request, 'maintenance/ticket_detail.html', {
        'ticket': ticket,
        'categories': categories,
        'spare_parts': spare_parts,
    })





def ticket_list_view(request):
    """Browse and filter all maintenance tickets."""
    tickets = BreakdownTicket.objects.select_related('machine', 'technician', 'failure_sub_category__category').order_by('-alarm_time')

    # Filters
    line = request.GET.get('line', '')
    if line == '__unassigned__':
        tickets = tickets.filter(machine__line_name='')
    elif line:
        tickets = tickets.filter(machine__line_name=line)

    status = request.GET.get('status')
    if status:
        tickets = tickets.filter(status=status)

    machine_code = request.GET.get('machine')
    if machine_code:
        tickets = tickets.filter(machine__machine_code=machine_code)

    shift = request.GET.get('shift')
    if shift:
        tickets = tickets.filter(shift=shift)

    category = request.GET.get('category')
    if category:
        tickets = tickets.filter(failure_sub_category__category__code=category)

    machines = CNCMachine.objects.filter(is_active=True).order_by('machine_code')
    lines = CNCMachine.objects.filter(is_active=True).values_list('line_name', flat=True).distinct().order_by('line_name')
    return render(request, 'maintenance/ticket_list.html', {
        'tickets': tickets,
        'machines': machines,
        'lines': lines,
        'selected_line': line,
        'selected_status': status,
        'selected_machine': machine_code,
        'selected_shift': shift,
        'selected_category': category,
    })


##############################################################################
# Function Name : breakdown_report_view
#
# Parameters    : request - The current web request.
#
# Note          : Filters breakdown tickets and displays or downloads a report.
##############################################################################
def _filter_tickets_queryset(request):
    """Utility helper to filter breakdown tickets by GET query params: line, machine, from (date), to (date)."""
    tickets = BreakdownTicket.objects.select_related(
        'machine', 'technician', 'failure_sub_category__category'
    ).prefetch_related('spares_used__spare_part').order_by('-alarm_time')

    selected_line = request.GET.get('line', '')
    if selected_line == '__unassigned__':
        tickets = tickets.filter(machine__line_name='')
    elif selected_line:
        tickets = tickets.filter(machine__line_name=selected_line)

    selected_machine = request.GET.get('machine', '')
    if selected_machine:
        tickets = tickets.filter(machine__machine_code=selected_machine)

    start_date = parse_date(request.GET.get('from', ''))
    if start_date:
        dt_start = datetime.combine(start_date, time.min)
        if timezone.is_naive(dt_start):
            dt_start = timezone.make_aware(dt_start)
        tickets = tickets.filter(alarm_time__gte=dt_start)

    end_date = parse_date(request.GET.get('to', ''))
    if end_date:
        dt_end = datetime.combine(end_date, time.max)
        if timezone.is_naive(dt_end):
            dt_end = timezone.make_aware(dt_end)
        tickets = tickets.filter(alarm_time__lte=dt_end)

    return tickets


def breakdown_report_view(request):
    all_machines = CNCMachine.objects.filter(is_active=True).order_by('line_name', 'machine_code')
    lines = all_machines.values_list('line_name', flat=True).distinct().order_by('line_name')
    selected_line = request.GET.get('line', '')
    selected_machine = request.GET.get('machine', '')

    machine_options = all_machines
    if selected_line == '__unassigned__':
        machine_options = machine_options.filter(line_name='')
    elif selected_line:
        machine_options = machine_options.filter(line_name=selected_line)

    tickets = _filter_tickets_queryset(request)

    if request.GET.get('download') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="cnc_breakdown_report.csv"'
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow([
            'Ticket Number', 'Line', 'Machine Code', 'Machine Name', 'Status', 'Trigger', 'Shift',
            'Alarm Code', 'Alarm Message', 'Alarm Time', 'Scan Time', 'Diagnosed Time',
            'Resolved Time', 'Next Run Time', 'Response (seconds)', 'Repair (seconds)',
            'Downtime (seconds)', 'Restart Delay (seconds)', '4M Category', 'Failure Cause',
            'Technician', 'Symptoms', 'Resolution', 'Spares Used', 'Spares Cost',
        ])
        for ticket in tickets:
            spares = '; '.join(
                f"{usage.spare_part.part_code} x {usage.quantity}"
                for usage in ticket.spares_used.all()
            )
            category = ticket.failure_sub_category.category.name if ticket.failure_sub_category else ''
            failure = ticket.failure_sub_category.name if ticket.failure_sub_category else ''
            writer.writerow([
                ticket.ticket_number, ticket.machine.line_name, ticket.machine.machine_code,
                ticket.machine.name, ticket.get_status_display(), ticket.get_trigger_source_display(),
                ticket.shift, ticket.focas_alarm_code or '', ticket.focas_alarm_msg or '',
                ticket.alarm_time, ticket.scan_time or '', ticket.diagnosed_time or '',
                ticket.resolve_time or '', ticket.next_run_time or '', ticket.response_time_seconds or 0,
                ticket.repair_time_seconds or 0, ticket.total_downtime_seconds or 0,
                ticket.ramp_up_delay_seconds or 0, category, failure,
                ticket.technician.username if ticket.technician else '', ticket.symptom_notes,
                ticket.resolution_notes, spares, ticket.total_spares_cost,
            ])
        return response

    summary = tickets.aggregate(
        total_cost=Sum('total_spares_cost'),
        total_downtime=Sum('total_downtime_seconds'),
    )
    return render(request, 'maintenance/breakdown_report.html', {
        'tickets': tickets,
        'lines': lines,
        'machine_options': machine_options,
        'selected_line': selected_line,
        'selected_machine': selected_machine,
        'start_date': request.GET.get('from', ''),
        'end_date': request.GET.get('to', ''),
        'ticket_count': tickets.count(),
        'total_cost': summary['total_cost'] or Decimal('0.00'),
        'total_downtime': format_duration(summary['total_downtime'] or 0),
    })


# ==============================================================================
# 5. INDUSTRIAL ADDITIONS: ANDON BOARD & INTERACTIVE SIMULATOR (Phase 5)
# ==============================================================================

def andon_board_view(request):
    """
    High-visibility Shop Floor Andon display for TV screens.
    Shows real-time machine status blocks, flashing active alarms, and elapsed times.
    """
    machines = CNCMachine.objects.filter(is_active=True).order_by('machine_code')
    lines = machines.values_list('line_name', flat=True).distinct().order_by('line_name')
    active_alarms = list(BreakdownTicket.objects.filter(
        status__in=['OPEN_ALARM', 'ACKNOWLEDGED', 'UNDER_REPAIR']
    ).select_related('machine', 'technician').order_by('-alarm_time'))
    ticket_by_machine = {}
    for ticket in active_alarms:
        ticket_by_machine.setdefault(ticket.machine_id, ticket)
    for machine in machines:
        machine.active_ticket = ticket_by_machine.get(machine.machine_code)
    breakdown_machine_codes = set(
        machines.filter(
            Q(current_status__in=['ALARM', 'EMERGENCY_STOP', 'UNDER_MAINTENANCE']) |
            Q(tickets__status__in=['OPEN_ALARM', 'ACKNOWLEDGED', 'UNDER_REPAIR'])
        ).values_list('machine_code', flat=True).distinct()
    )
    return render(request, 'maintenance/andon.html', {
        'machines': machines,
        'lines': lines,
        'breakdown_machine_codes': breakdown_machine_codes,
        'active_alarms': active_alarms
    })


##############################################################################
# Function Name : add_months
#
# Parameters    : service_date - The date of the last completed service.
#                 months - Number of months until the next service.
#
# Note          : Adds months and keeps the date inside the target month.
##############################################################################
def add_months(service_date, months):
    month_index = service_date.month - 1 + months
    year = service_date.year + month_index // 12
    month = month_index % 12 + 1
    day = min(service_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


##############################################################################
# Function Name : preventive_maintenance_view
#
# Parameters    : request - The current web request.
#
# Note          : Shows service dates and lets staff record completed service.
##############################################################################
def preventive_maintenance_view(request):
    line_filter = request.GET.get('line', '')
    selected_service_status = request.GET.get('status', '')
    if selected_service_status not in {'Due', 'Due Soon', 'Safe'}:
        selected_service_status = ''

    if request.method == 'POST':
        machine = get_object_or_404(
            CNCMachine,
            machine_code=request.POST.get('machine_code'),
            is_active=True,
        )
        service_date = parse_date(request.POST.get('last_service_date', ''))
        if service_date:
            machine.last_service_date = service_date
            machine.save(update_fields=['last_service_date', 'updated_at'])
            messages.success(request, f"Last service date saved for {machine.machine_code}.")
        else:
            messages.error(request, "Enter a valid last service date.")

        line_filter = request.POST.get('line', '')
        query = urlencode({'line': line_filter}) if line_filter else ''
        return redirect(f"{reverse('preventive_maintenance')}?{query}" if query else 'preventive_maintenance')

    all_machines = CNCMachine.objects.filter(is_active=True).order_by('line_name', 'machine_code')
    lines = all_machines.values_list('line_name', flat=True).distinct().order_by('line_name')
    machines = all_machines
    if line_filter == '__unassigned__':
        machines = machines.filter(line_name='')
    elif line_filter:
        machines = machines.filter(line_name=line_filter)

    today = timezone.localdate()
    due_soon_limit = today + timedelta(days=30)
    machine_rows = []
    due_count = 0
    due_soon_count = 0
    safe_count = 0

    for machine in machines:
        next_service_date = None
        service_status = 'Last service date needed'
        if machine.last_service_date:
            next_service_date = add_months(machine.last_service_date, machine.service_frequency)
            if next_service_date <= today:
                service_status = 'Due'
                due_count += 1
            elif next_service_date <= due_soon_limit:
                service_status = 'Due Soon'
                due_soon_count += 1
            else:
                service_status = 'Safe'
                safe_count += 1

        machine_rows.append({
            'machine': machine,
            'next_service_date': next_service_date,
            'service_status': service_status,
        })

    service_status_order = {
        'Due': ['Due', 'Due Soon', 'Safe'],
        'Due Soon': ['Due Soon', 'Due', 'Safe'],
        'Safe': ['Safe', 'Due Soon', 'Due'],
    }
    status_order = service_status_order.get(selected_service_status, ['Due', 'Due Soon', 'Safe'])
    machine_rows.sort(key=lambda row: status_order.index(row['service_status']) if row['service_status'] in status_order else len(status_order))

    return render(request, 'maintenance/preventive_maintenance.html', {
        'machine_rows': machine_rows,
        'lines': lines,
        'selected_line': line_filter,
        'due_count': due_count,
        'due_soon_count': due_soon_count,
        'safe_count': safe_count,
        'due_soon_days': 30,
        'selected_service_status': selected_service_status,
    })


def simulator_view(request):
    """
    Interactive CNC Simulator Control Panel.
    Allows testing controller states and editing production signals for simulator machines.
    """
    machines = CNCMachine.objects.filter(is_active=True).order_by('machine_code')
    simulator_machines = machines
    requested_machine = request.POST.get('machine') if request.method == 'POST' else request.GET.get('machine')
    selected_machine = simulator_machines.filter(machine_code=requested_machine).first() if requested_machine else simulator_machines.first()

    if request.method == 'POST':
        production_form = ProductionSimulationForm(request.POST)
        if production_form.is_valid():
            form_values = production_form.cleaned_data.copy()
            production_machine = form_values.pop('machine')
            previous_data = CNCProductionData.objects.filter(machine=production_machine).first()
            if previous_data:
                for field_name, field_value in form_values.items():
                    if field_value in (None, ''):
                        form_values[field_name] = getattr(previous_data, field_name)
            if (
                form_values['part_counter'] is not None
                and form_values['completed_quantity'] is None
            ) or (
                previous_data
                and form_values['part_counter'] != previous_data.part_counter
                and form_values['completed_quantity'] == previous_data.completed_quantity
            ):
                form_values['completed_quantity'] = form_values['part_counter']
            if (
                (form_values['remaining_quantity'] is None or (
                    previous_data
                    and form_values['remaining_quantity'] == previous_data.remaining_quantity
                    and (
                        form_values['required_part_quantity'] != previous_data.required_part_quantity
                        or form_values['completed_quantity'] != previous_data.completed_quantity
                    )
                ))
                and form_values['required_part_quantity'] is not None
                and form_values['completed_quantity'] is not None
            ):
                form_values['remaining_quantity'] = max(
                    0,
                    form_values['required_part_quantity'] - form_values['completed_quantity'],
                )
            if not form_values['current_program_block'] and form_values['sequence_number'] is not None:
                form_values['current_program_block'] = f"N{form_values['sequence_number']}"
            form_values['last_error'] = ''
            CNCProductionData.objects.update_or_create(machine=production_machine, defaults=form_values)
            messages.success(request, f"Sample production values saved for {production_machine.machine_code}.")
            dashboard_url = reverse('production_dashboard')
            return redirect(f"{dashboard_url}?{urlencode({'line': production_machine.line_name})}")
    else:
        initial_values = {'machine': selected_machine}
        if selected_machine:
            production_data = CNCProductionData.objects.filter(machine=selected_machine).first()
            if production_data:
                for field_name in ProductionSimulationForm.base_fields:
                    if field_name != 'machine':
                        initial_values[field_name] = getattr(production_data, field_name)
        production_form = ProductionSimulationForm(initial=initial_values)

    return render(request, 'maintenance/simulator.html', {
        'machines': machines,
        'simulator_machines': simulator_machines,
        'selected_simulator_machine': selected_machine,
        'production_form': production_form,
    })


@require_POST
def api_simulate_action(request):
    """API endpoint to inject telemetry into a machine from the web UI."""
    data = json.loads(request.body)
    machine_code = data.get('machine_code')
    target_state = data.get('state', 'RUNNING')
    alarm_code = data.get('alarm_code')
    alarm_msg = data.get('alarm_msg')

    machine = get_object_or_404(CNCMachine, machine_code=machine_code)
    sim = CNCSimulator(machine_code=machine_code, initial_state=target_state)
    if alarm_code or alarm_msg:
        sim.set_state(target_state, alarm_code=alarm_code, alarm_msg=alarm_msg)

    telemetry = sim.get_telemetry()
    TelemetryCollector.process_machine_telemetry(machine, telemetry)

    return JsonResponse({
        'success': True,
        'machine_code': machine_code,
        'new_status': machine.current_status,
        'message': f"Machine {machine_code} switched to {machine.current_status}"
    })


# ==============================================================================
# 6. EXPORT MODULES (Excel & PDF)
# ==============================================================================

def export_tickets_excel(request):
    """Generates a professional Excel workbook of maintenance logs."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CNC Maintenance Logs"

    headers = [
        "Ticket Number", "Machine", "Status", "Trigger", "Shift",
        "Alarm Time (t_alarm)", "Scan Time (t_scan)", "Resolve Time (t_resolve)", "Next Run Time (t_run)",
        "Response Time (min)", "Repair Time (min)", "Total Downtime (min)",
        "4M Category", "Sub-Category", "Spares Cost (INR)"
    ]

    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    alignment = Alignment(horizontal="center", vertical="center")

    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_num, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = alignment

    tickets = _filter_tickets_queryset(request)

    for row_idx, t in enumerate(tickets, 2):
        ws.cell(row=row_idx, column=1, value=t.ticket_number)
        ws.cell(row=row_idx, column=2, value=t.machine.machine_code)
        ws.cell(row=row_idx, column=3, value=t.get_status_display())
        ws.cell(row=row_idx, column=4, value=t.get_trigger_source_display())
        ws.cell(row=row_idx, column=5, value=t.shift)
        ws.cell(row=row_idx, column=6, value=t.alarm_time.strftime("%Y-%m-%d %H:%M") if t.alarm_time else "")
        ws.cell(row=row_idx, column=7, value=t.scan_time.strftime("%Y-%m-%d %H:%M") if t.scan_time else "")
        ws.cell(row=row_idx, column=8, value=t.resolve_time.strftime("%Y-%m-%d %H:%M") if t.resolve_time else "")
        ws.cell(row=row_idx, column=9, value=t.next_run_time.strftime("%Y-%m-%d %H:%M") if t.next_run_time else "")
        ws.cell(row=row_idx, column=10, value=round((t.response_time_seconds or 0) / 60, 1))
        ws.cell(row=row_idx, column=11, value=round((t.repair_time_seconds or 0) / 60, 1))
        ws.cell(row=row_idx, column=12, value=round((t.total_downtime_seconds or 0) / 60, 1))
        ws.cell(row=row_idx, column=13, value=t.failure_sub_category.category.name if t.failure_sub_category else "")
        ws.cell(row=row_idx, column=14, value=t.failure_sub_category.name if t.failure_sub_category else "")
        ws.cell(row=row_idx, column=15, value=float(t.total_spares_cost))

    # Auto-fit column widths
    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="cnc_maintenance_logs_{timezone.now().strftime("%Y%m%d_%H%M")}.xlsx"'
    wb.save(response)
    return response


def export_tickets_pdf(request):
    """Generates an executive PDF report of CNC maintenance logs."""
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="cnc_maintenance_report_{timezone.now().strftime("%Y%m%d_%H%M")}.pdf"'

    doc = SimpleDocTemplate(response, pagesize=landscape(letter), rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    story = []

    title_style = ParagraphStyle(name='TitleStyle', parent=styles['Heading1'], fontSize=18, textColor=colors.HexColor('#1E3A8A'))
    story.append(Paragraph("CNC Machine Maintenance & Breakdown Report", title_style))
    story.append(Paragraph(f"Generated: {timezone.now().strftime('%d-%b-%Y %H:%M')}", styles['Normal']))
    story.append(Spacer(1, 15))

    tickets = _filter_tickets_queryset(request)[:50]
    data = [["Ticket", "Machine", "Status", "Alarm Time", "Response", "MTTR", "4M Category", "Cost (₹)"]]

    for t in tickets:
        data.append([
            t.ticket_number,
            t.machine.machine_code,
            t.get_status_display()[:10],
            t.alarm_time.strftime("%d-%b %H:%M") if t.alarm_time else "-",
            f"{(t.response_time_seconds or 0) // 60}m",
            f"{(t.total_downtime_seconds or 0) // 60}m",
            t.failure_sub_category.category.code if t.failure_sub_category else "-",
            f"₹{t.total_spares_cost:,.2f}"
        ])

    table = Table(data, colWidths=[110, 80, 90, 90, 70, 70, 90, 90])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E3A8A')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 9),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F3F4F6')]),
    ]))

    story.append(table)
    doc.build(story)
    return response


def fetch_live_status_action(request, machine_code):
    """
    Directly queries the physical FANUC CNC controller via FOCAS Ethernet
    and updates the machine status immediately.
    """
    machine = get_object_or_404(CNCMachine, machine_code=machine_code)
    success, result = TelemetryCollector.poll_focas_machine(machine)
    if success:
        messages.success(
            request,
            f"Live FOCAS Telemetry Received for {machine.machine_code}! Status: {result['derived_status']} ({result['status_text']}). Mode: {result['aut_mode_name']}, Run: {result['run_status_name']}."
        )
    else:
        messages.warning(
            request,
            f"Could not connect to CNC at {machine.ip_address}:{machine.port} (FOCAS response: {result}). Status updated to OFFLINE."
        )
    return redirect('machine_detail', machine_code=machine.machine_code)

