import csv
import hashlib
import io
import logging
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from openpyxl import Workbook

from .models import (
    ActionItem,
    AbsenceReport,
    AuditLog,
    Document,
    EmployeeProfile,
    Notification,
    PayrollExport,
    PayrollExportItem,
    Placement,
    Shift,
    StaffRequest,
    TimeEntry,
    User,
)


logger = logging.getLogger(__name__)


def client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    # Only trust forwarding headers when the deployment explicitly declares a
    # trusted reverse proxy. Otherwise clients could spoof audit IP addresses.
    if settings.TRUST_PROXY_HEADERS and forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def audit(request, action, obj=None, metadata=None):
    AuditLog.objects.create(
        actor=request.user if getattr(request, "user", None) and request.user.is_authenticated else None,
        action=action,
        object_type=obj.__class__.__name__ if obj else "System",
        object_id=str(obj.pk) if obj and obj.pk else "",
        metadata=metadata or {},
        ip_address=client_ip(request),
    )


def can_access_document(user, document):
    if user.is_superuser or user.role == User.Role.ADMIN:
        return True
    if user.role == User.Role.INTERCEDENT:
        return document.visibility == document.Visibility.STAFF
    if user.role == User.Role.EMPLOYER:
        return document.visibility in {document.Visibility.EMPLOYER, document.Visibility.BOTH} and document.organization_id == user.organization_id
    if user.role == User.Role.EMPLOYEE:
        profile_id = getattr(getattr(user, "employee_profile", None), "id", None)
        return document.visibility in {document.Visibility.EMPLOYEE, document.Visibility.BOTH} and document.employee_id == profile_id
    return False


def _shift_conflicts(*, placement, starts_at, ends_at):
    return Shift.objects.filter(
        placement__employee=placement.employee,
        status__in=[Shift.Status.PLANNED, Shift.Status.WORKED],
        starts_at__lt=ends_at,
        ends_at__gt=starts_at,
    ).exists()


def ensure_time_entry(shift):
    entry, _ = TimeEntry.objects.get_or_create(
        shift=shift,
        defaults={
            "actual_start": shift.starts_at,
            "actual_end": shift.ends_at,
            "break_minutes": shift.break_minutes,
        },
    )
    return entry


@transaction.atomic
def create_shifts_from_form(*, form, created_by):
    """Create one shift or a bounded weekday recurrence from a valid ShiftForm."""
    template = form.save(commit=False)
    template.created_by = created_by
    repeat = form.cleaned_data.get("repeat_service", False)
    if not repeat:
        if _shift_conflicts(placement=template.placement, starts_at=template.starts_at, ends_at=template.ends_at):
            raise ValidationError("Deze werknemer heeft op dit tijdstip al een dienst.")
        template.save()
        ensure_time_entry(template)
        return [template], 0

    local_start = timezone.localtime(template.starts_at)
    duration = template.ends_at - template.starts_at
    first_date = local_start.date()
    repeat_until = form.cleaned_data["repeat_until"]
    weekdays = {int(value) for value in form.cleaned_data["repeat_weekdays"]}
    current = first_date
    created = []
    skipped = 0
    while current <= repeat_until:
        if current.weekday() in weekdays:
            starts_at = timezone.make_aware(
                datetime.combine(current, local_start.time().replace(tzinfo=None)),
                timezone.get_current_timezone(),
            )
            ends_at = starts_at + duration
            duplicate = Shift.objects.filter(placement=template.placement, starts_at=starts_at).exists()
            conflict = _shift_conflicts(placement=template.placement, starts_at=starts_at, ends_at=ends_at)
            if duplicate or conflict:
                skipped += 1
            else:
                shift = Shift.objects.create(
                    placement=template.placement,
                    starts_at=starts_at,
                    ends_at=ends_at,
                    break_minutes=template.break_minutes,
                    status=Shift.Status.PLANNED,
                    created_by=created_by,
                    notes=template.notes,
                )
                ensure_time_entry(shift)
                created.append(shift)
        current += timedelta(days=1)
    if not created:
        raise ValidationError("Er konden geen nieuwe diensten worden gemaakt. Controleer de gekozen dagen en bestaande planning.")
    return created, skipped


def _synchronize_staff_request(staff_request_id):
    if not staff_request_id:
        return
    request_item = StaffRequest.objects.filter(pk=staff_request_id).first()
    if not request_item or request_item.status == StaffRequest.Status.CANCELLED:
        return
    active_count = request_item.placements.filter(status=Placement.Status.ACTIVE).count()
    if active_count >= request_item.people_count:
        new_status = StaffRequest.Status.FILLED
    elif request_item.placements.exclude(status=Placement.Status.ENDED).exists():
        new_status = StaffRequest.Status.MATCHING
    else:
        new_status = StaffRequest.Status.OPEN
    if request_item.status != new_status:
        request_item.status = new_status
        request_item.save(update_fields=["status", "updated_at"])


@transaction.atomic
def synchronize_placement(*, placement, previous_staff_request_id=None):
    """Keep candidate and vacancy states consistent after a placement change."""
    profile = EmployeeProfile.objects.select_for_update().get(pk=placement.employee_id)
    current = Placement.objects.filter(employee=profile).exclude(status=Placement.Status.ENDED)
    if current.filter(status=Placement.Status.ACTIVE).exists():
        new_status = EmployeeProfile.Status.ACTIVE
    elif current.filter(status=Placement.Status.APPROVED).exists():
        new_status = EmployeeProfile.Status.PLACED
    elif current.filter(status=Placement.Status.PROPOSED).exists():
        new_status = EmployeeProfile.Status.PROPOSED
    elif profile.compliance_checked and profile.work_authorization_status:
        new_status = EmployeeProfile.Status.AVAILABLE
    elif profile.work_authorization_status:
        new_status = EmployeeProfile.Status.WORK_AUTHORIZED
    else:
        new_status = profile.status
    if profile.status != new_status:
        profile.status = new_status
        profile.save(update_fields=["status", "updated_at"])
    _synchronize_staff_request(placement.staff_request_id)
    if previous_staff_request_id and previous_staff_request_id != placement.staff_request_id:
        _synchronize_staff_request(previous_staff_request_id)
    ensure_placement_checkins(placement=placement)


def _send_email(*, subject, text_template, html_template, context, recipients):
    recipients = sorted({email.strip().lower() for email in recipients if email and email.strip()})
    if not recipients:
        return False
    try:
        email = EmailMultiAlternatives(
            subject=subject,
            body=render_to_string(text_template, context),
            from_email=settings.ACCOUNTS_FROM_EMAIL,
            to=recipients,
        )
        if html_template:
            email.attach_alternative(render_to_string(html_template, context), "text/html")
        email.send(fail_silently=False)
        return True
    except Exception:
        logger.exception("Portaalmail kon niet worden verzonden: %s", subject)
        return False


def notify_new_shifts(*, shifts, schedule_url):
    shifts = list(shifts)
    if not shifts:
        return None
    user = shifts[0].placement.employee.user
    first_shift = min(shifts, key=lambda item: item.starts_at)
    last_shift = max(shifts, key=lambda item: item.starts_at)
    count = len(shifts)
    title = "Nieuwe dienst ingepland" if count == 1 else f"{count} nieuwe diensten ingepland"
    if count == 1:
        message = f"{timezone.localtime(first_shift.starts_at):%d-%m-%Y %H:%M} bij {first_shift.placement.organization.name}."
    else:
        message = (
            f"Van {timezone.localtime(first_shift.starts_at):%d-%m-%Y} tot "
            f"{timezone.localtime(last_shift.starts_at):%d-%m-%Y} bij {first_shift.placement.organization.name}."
        )
    notification = Notification.objects.create(
        recipient=user,
        kind=Notification.Kind.SHIFT_CREATED,
        title=title,
        message=message,
        link="/werknemer/planning/",
    )
    sent = _send_email(
        subject=f"Human Potentials - {title.lower()}",
        text_template="emails/shift_created.txt",
        html_template="emails/shift_created.html",
        context={
            "user": user,
            "shifts": shifts[:12],
            "additional_count": max(0, count - 12),
            "schedule_url": schedule_url,
        },
        recipients=[user.email],
    )
    if sent:
        notification.emailed_at = timezone.now()
        notification.save(update_fields=["emailed_at", "updated_at"])
    return notification


def notify_hours_disputed(*, entry, hours_url):
    organization = entry.shift.placement.organization
    recipients = User.objects.filter(
        role=User.Role.EMPLOYER,
        organization=organization,
        is_active=True,
    )
    title = f"Uren betwist door {entry.shift.placement.employee.user.display_name}"
    for account in recipients:
        Notification.objects.create(
            recipient=account,
            kind=Notification.Kind.HOURS_DISPUTED,
            title=title,
            message=f"Dienst van {timezone.localtime(entry.shift.starts_at):%d-%m-%Y}. Controleer de tijden en pauze.",
            link=hours_url,
        )


def notify_invoice_ready(*, document, documents_url):
    if document.category != Document.Category.INVOICE or not document.organization_id:
        return
    accounts = list(
        User.objects.filter(
            role=User.Role.EMPLOYER,
            organization=document.organization,
            is_active=True,
        )
    )
    notifications = [
        Notification(
            recipient=account,
            kind=Notification.Kind.INVOICE_READY,
            title="Nieuwe factuur beschikbaar",
            message=f"{document.title} staat klaar in Contracten & documenten.",
            link="/werkgever/documenten/",
        )
        for account in accounts
    ]
    created_notifications = Notification.objects.bulk_create(notifications)
    email_addresses = [account.email for account in accounts]
    email_addresses.append(document.organization.contact_email)
    sent = _send_email(
        subject=f"Human Potentials - nieuwe factuur: {document.title}",
        text_template="emails/invoice_ready.txt",
        html_template="emails/invoice_ready.html",
        context={"document": document, "documents_url": documents_url},
        recipients=email_addresses,
    )
    if sent:
        Notification.objects.filter(
            pk__in=[notification.pk for notification in created_notifications],
        ).update(emailed_at=timezone.now())


def responsible_intercedent(*, organization, fallback=None):
    if organization.assigned_intercedent_id and organization.assigned_intercedent.is_active:
        return organization.assigned_intercedent
    if fallback and fallback.is_active and fallback.role in {User.Role.INTERCEDENT, User.Role.ADMIN}:
        return fallback
    return (
        User.objects.filter(role=User.Role.INTERCEDENT, is_active=True).order_by("last_name", "first_name").first()
        or User.objects.filter(role=User.Role.ADMIN, is_active=True).order_by("pk").first()
    )


def _due_at(day):
    return timezone.make_aware(datetime.combine(day, time(9, 0)), timezone.get_current_timezone())


def ensure_placement_checkins(*, placement, created_by=None):
    if (
        placement.status == Placement.Status.ENDED
        or placement.contract_status != Placement.ContractStatus.SIGNED
    ):
        placement.action_items.filter(auto_generated=True, status=ActionItem.Status.OPEN).update(
            status=ActionItem.Status.CANCELLED,
            updated_at=timezone.now(),
        )
        return []
    assigned_to = responsible_intercedent(organization=placement.organization, fallback=created_by)
    if not assigned_to:
        return []
    horizon = min(placement.end_date or placement.start_date + timedelta(days=365), placement.start_date + timedelta(days=365))
    schedule = [
        (ActionItem.Kind.START_CHECK, placement.start_date, "Startcheck"),
        (ActionItem.Kind.FIRST_WEEK_CHECK, placement.start_date + timedelta(days=7), "Eerste-weekcheck"),
    ]
    check_day = placement.start_date + timedelta(days=30)
    check_number = 1
    while check_day <= horizon:
        schedule.append((ActionItem.Kind.THIRTY_DAY_CHECK, check_day, f"30-dagencheck {check_number}"))
        check_day += timedelta(days=30)
        check_number += 1
    created = []
    for kind, due_day, label in schedule:
        if due_day > horizon:
            continue
        item, was_created = ActionItem.objects.get_or_create(
            dedupe_key=f"placement:{placement.pk}:{kind}:{due_day.isoformat()}",
            defaults={
                "kind": kind,
                "title": f"{label}: {placement.employee.user.display_name}",
                "description": f"Begeleidingsmoment voor de plaatsing bij {placement.organization.name}.",
                "due_at": _due_at(due_day),
                "assigned_to": assigned_to,
                "employee": placement.employee,
                "organization": placement.organization,
                "placement": placement,
                "created_by": created_by,
                "auto_generated": True,
            },
        )
        if was_created:
            created.append(item)
    return created


def ensure_absence_follow_up(*, report, created_by=None):
    assigned_to = responsible_intercedent(organization=report.placement.organization, fallback=created_by)
    if not assigned_to:
        return None
    duration = report.expected_duration_days or 2
    due_day = report.first_day + timedelta(days=min(duration - 1, 2))
    item, _ = ActionItem.objects.get_or_create(
        dedupe_key=f"absence:{report.pk}:first-follow-up",
        defaults={
            "kind": ActionItem.Kind.ABSENCE_FOLLOW_UP,
            "title": f"Verzuim opvolgen: {report.employee.user.display_name}",
            "description": "Neem praktisch contact op zonder medische gegevens vast te leggen.",
            "due_at": _due_at(due_day),
            "assigned_to": assigned_to,
            "employee": report.employee,
            "organization": report.placement.organization,
            "placement": report.placement,
            "absence_report": report,
            "created_by": created_by,
            "auto_generated": True,
        },
    )
    return item


def _safe_text(value):
    text = str(value or "")
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


@transaction.atomic
def create_payroll_export(*, period_start, period_end, created_by):
    entries = list(
        TimeEntry.objects.select_for_update()
        .select_related("shift__placement__employee__user", "shift__placement__organization")
        .filter(
            shift__starts_at__date__gte=period_start,
            shift__starts_at__date__lte=period_end,
            employer_approval=TimeEntry.Approval.APPROVED,
            employee_approval=TimeEntry.Approval.APPROVED,
            locked_at__isnull=True,
        )
        .order_by("shift__starts_at")
    )
    export = PayrollExport.objects.create(period_start=period_start, period_end=period_end, created_by=created_by)
    headers = [
        "payroll_employee_number",
        "employee_name",
        "employer_code",
        "employer_name",
        "work_date",
        "actual_start",
        "actual_end",
        "break_minutes",
        "hours",
        "hourly_wage",
        "billing_multiplier",
        "billing_rate",
        "job_title",
        "work_location",
    ]
    csv_buffer = io.StringIO(newline="")
    writer = csv.writer(csv_buffer, delimiter=";", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(headers)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Payroll"
    sheet.append(headers)
    total_hours = Decimal("0.00")
    export_items = []
    for entry in entries:
        placement = entry.shift.placement
        employee = placement.employee
        organization = placement.organization
        row = [
            _safe_text(employee.payroll_employee_number),
            _safe_text(employee.user.display_name),
            _safe_text(organization.payroll_customer_code or organization.customer_code),
            _safe_text(organization.name),
            entry.shift.starts_at.date().isoformat(),
            entry.actual_start.astimezone().strftime("%H:%M"),
            entry.actual_end.astimezone().strftime("%H:%M"),
            entry.break_minutes,
            str(entry.total_hours),
            str(placement.hourly_wage),
            str(placement.billing_multiplier),
            str(placement.billing_rate),
            _safe_text(placement.job_title),
            _safe_text(placement.work_location),
        ]
        writer.writerow(row)
        sheet.append(row)
        total_hours += entry.total_hours
        export_items.append(
            PayrollExportItem(
                payroll_export=export,
                time_entry=entry,
                employee_number=employee.payroll_employee_number,
                employer_code=organization.payroll_customer_code or organization.customer_code,
                work_date=entry.shift.starts_at.date(),
                hours=entry.total_hours,
                hourly_wage=placement.hourly_wage,
                billing_rate=placement.billing_rate,
            )
        )
    PayrollExportItem.objects.bulk_create(export_items)
    csv_bytes = csv_buffer.getvalue().encode("utf-8-sig")
    xlsx_buffer = io.BytesIO()
    workbook.save(xlsx_buffer)
    stamp = f"{period_start:%Y%m%d}-{period_end:%Y%m%d}-{export.pk}"
    export.csv_file.save(f"human-potentials-payroll-{stamp}.csv", ContentFile(csv_bytes), save=False)
    export.xlsx_file.save(f"human-potentials-payroll-{stamp}.xlsx", ContentFile(xlsx_buffer.getvalue()), save=False)
    export.sha256 = hashlib.sha256(csv_bytes).hexdigest()
    export.item_count = len(entries)
    export.total_hours = total_hours
    export.save()
    now = timezone.now()
    TimeEntry.objects.filter(pk__in=[entry.pk for entry in entries]).update(locked_at=now)
    return export
