import csv
import hashlib
import io
from decimal import Decimal

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook

from .models import AuditLog, PayrollExport, PayrollExportItem, TimeEntry, User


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
