import hashlib
import secrets
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.utils import translation
from django.views.decorators.http import require_POST

from .decorators import role_required
from .forms import (
    AbsenceForm,
    AvailabilityForm,
    DocumentForm,
    EmployeeDocumentForm,
    EmployeeProfileForm,
    EmployerHoursApprovalForm,
    InvitationAcceptForm,
    InvitationForm,
    LoginForm,
    OrganizationForm,
    OTPForm,
    PayrollExportForm,
    PlacementForm,
    ShiftForm,
    StaffRequestForm,
    TimeEntryCorrectionForm,
)
from .models import (
    AbsenceReport,
    AccountInvitation,
    AuditLog,
    Availability,
    Document,
    DocumentSignature,
    EmployeeProfile,
    Organization,
    PayrollExport,
    Placement,
    RecoveryCode,
    Shift,
    StaffRequest,
    TimeEntry,
    TwoFactorDevice,
    User,
)
from .security import (
    decrypt_secret,
    encrypt_secret,
    generate_recovery_codes,
    hash_recovery_code,
    new_totp_secret,
    provisioning_uri,
    qr_data_uri,
    recovery_code_matches,
    sha256_file,
    verify_totp,
)
from .services import audit, can_access_document, client_ip, create_payroll_export


def home(request):
    return render(request, "public/home.html")


def health(request):
    return HttpResponse("ok", content_type="text/plain")


@require_POST
def set_language_preference(request):
    supported = {code for code, _ in settings.LANGUAGES}
    language = request.POST.get("language", settings.LANGUAGE_CODE)
    if language not in supported:
        language = settings.LANGUAGE_CODE
    next_url = request.POST.get("next", "/")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        next_url = "/"
    response = redirect(next_url)
    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME,
        language,
        max_age=settings.LANGUAGE_COOKIE_AGE,
        secure=not settings.DEBUG,
        httponly=False,
        samesite=settings.LANGUAGE_COOKIE_SAMESITE,
    )
    if request.user.is_authenticated and request.user.preferred_language != language:
        request.user.preferred_language = language
        request.user.save(update_fields=["preferred_language"])
        audit(request, "account.language.updated", request.user, {"language": language})
    translation.activate(language)
    return response


def _throttle_key(request, email):
    ip = client_ip(request) or "unknown"
    return "login:" + hashlib.sha256(f"{ip}:{email.lower()}".encode()).hexdigest()


def login_view(request):
    if request.user.is_authenticated and request.session.get("two_factor_verified"):
        return redirect("dashboard")
    form = LoginForm(request, data=request.POST or None)
    email = request.POST.get("email", "").lower().strip()
    key = _throttle_key(request, email)
    attempts = cache.get(key, 0)
    if request.method == "POST" and attempts >= 5:
        form.add_error(None, "Te veel mislukte pogingen. Probeer het over 15 minuten opnieuw.")
        audit(request, "auth.login.throttled", metadata={"email_hash": hashlib.sha256(email.encode()).hexdigest()})
    elif request.method == "POST" and form.is_valid():
        cache.delete(key)
        user = form.get_user()
        device = getattr(user, "two_factor_device", None)
        if settings.ENFORCE_2FA and device and device.confirmed:
            request.session.flush()
            request.session["pending_2fa_user_id"] = user.pk
            request.session["pending_2fa_started"] = timezone.now().isoformat()
            return redirect("two_factor_verify")
        login(request, user)
        request.session["two_factor_verified"] = not settings.ENFORCE_2FA
        audit(request, "auth.password.accepted", user)
        return redirect("two_factor_setup" if settings.ENFORCE_2FA else "dashboard")
    elif request.method == "POST":
        cache.set(key, attempts + 1, 15 * 60)
        audit(request, "auth.login.failed", metadata={"email_hash": hashlib.sha256(email.encode()).hexdigest()})
    return render(request, "accounts/login.html", {"form": form})


def logout_view(request):
    if request.user.is_authenticated:
        audit(request, "auth.logout", request.user)
    logout(request)
    return redirect("home")


def two_factor_verify(request):
    user_id = request.session.get("pending_2fa_user_id")
    started = request.session.get("pending_2fa_started")
    try:
        pending_age = timezone.now() - datetime.fromisoformat(started)
    except (TypeError, ValueError):
        pending_age = timedelta.max
    if not user_id or pending_age > timedelta(minutes=5):
        request.session.flush()
        messages.error(request, "De 2FA-sessie is verlopen. Log opnieuw in.")
        return redirect("login")
    user = get_object_or_404(User, pk=user_id, is_active=True)
    device = get_object_or_404(TwoFactorDevice, user=user, confirmed=True)
    form = OTPForm(request.POST or None)
    throttle_key = f"otp:{user.pk}:{client_ip(request) or 'unknown'}"
    attempts = cache.get(throttle_key, 0)
    if request.method == "POST" and attempts >= 8:
        form.add_error(None, "Te veel mislukte pogingen. Probeer het over 15 minuten opnieuw.")
        audit(request, "auth.2fa.throttled", user)
    elif request.method == "POST" and form.is_valid():
        code = form.cleaned_data["code"].strip().lower()
        accepted = verify_totp(device, code)
        if not accepted:
            for recovery in user.recovery_codes.filter(used_at__isnull=True):
                if recovery_code_matches(code, recovery.code_hash):
                    recovery.used_at = timezone.now()
                    recovery.save(update_fields=["used_at"])
                    accepted = True
                    break
        if accepted:
            cache.delete(throttle_key)
            login(request, user)
            request.session["two_factor_verified"] = True
            request.session.pop("pending_2fa_user_id", None)
            request.session.pop("pending_2fa_started", None)
            audit(request, "auth.2fa.accepted", user)
            return redirect("dashboard")
        audit(request, "auth.2fa.failed", user)
        cache.set(throttle_key, attempts + 1, 15 * 60)
        form.add_error("code", "De code is ongeldig of al gebruikt.")
    return render(request, "accounts/verify_2fa.html", {"form": form})


@login_required
def two_factor_setup(request):
    device = getattr(request.user, "two_factor_device", None)
    if device and device.confirmed:
        request.session["two_factor_verified"] = True
        return redirect("dashboard")
    if not device:
        secret = new_totp_secret()
        device = TwoFactorDevice.objects.create(user=request.user, encrypted_secret=encrypt_secret(secret))
    else:
        secret = decrypt_secret(device.encrypted_secret)
    form = OTPForm(request.POST or None)
    recovery_codes = None
    if request.method == "POST" and form.is_valid():
        if verify_totp(device, form.cleaned_data["code"]):
            device.confirmed = True
            device.confirmed_at = timezone.now()
            device.save(update_fields=["confirmed", "confirmed_at", "updated_at"])
            request.user.recovery_codes.all().delete()
            recovery_codes = generate_recovery_codes()
            RecoveryCode.objects.bulk_create([RecoveryCode(user=request.user, code_hash=hash_recovery_code(code)) for code in recovery_codes])
            request.session["two_factor_verified"] = True
            audit(request, "auth.2fa.enabled", request.user)
            return render(request, "accounts/setup_2fa.html", {"form": form, "complete": True, "recovery_codes": recovery_codes})
        form.add_error("code", "De code klopt niet. Controleer de tijd op uw telefoon.")
    uri = provisioning_uri(request.user, secret)
    return render(request, "accounts/setup_2fa.html", {"form": form, "secret": secret, "qr_data": qr_data_uri(uri), "complete": False})


@transaction.atomic
def accept_invitation(request, token):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    invitation = get_object_or_404(AccountInvitation.objects.select_for_update(), token_hash=token_hash)
    if not invitation.is_valid:
        return render(request, "accounts/invitation_invalid.html", status=410)
    unsaved_user = User(username=invitation.email.lower(), email=invitation.email.lower(), first_name=invitation.first_name, last_name=invitation.last_name, role=invitation.role, organization=invitation.organization)
    form = InvitationAcceptForm(unsaved_user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.save()
        if user.role == User.Role.EMPLOYEE:
            base = f"HP-{user.pk:05d}"
            EmployeeProfile.objects.create(user=user, payroll_employee_number=base)
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=["accepted_at", "updated_at"])
        login(request, user)
        request.session["two_factor_verified"] = not settings.ENFORCE_2FA
        audit(request, "account.invitation.accepted", user)
        return redirect("two_factor_setup" if settings.ENFORCE_2FA else "dashboard")
    return render(request, "accounts/accept_invitation.html", {"form": form, "invitation": invitation})


@login_required
def dashboard(request):
    if request.user.role == User.Role.ADMIN:
        return redirect("admin_dashboard")
    if request.user.role == User.Role.EMPLOYER:
        return redirect("employer_dashboard")
    return redirect("employee_dashboard")


@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    context = {
        "active_workers": Placement.objects.filter(status=Placement.Status.ACTIVE).values("employee").distinct().count(),
        "organizations": Organization.objects.filter(status=Organization.Status.ACTIVE).count(),
        "open_requests": StaffRequest.objects.filter(status__in=[StaffRequest.Status.OPEN, StaffRequest.Status.MATCHING]).count(),
        "pending_hours": TimeEntry.objects.filter(Q(employer_approval=TimeEntry.Approval.PENDING) | Q(employee_approval=TimeEntry.Approval.PENDING)).count(),
        "recent_requests": StaffRequest.objects.select_related("organization")[:6],
        "upcoming_shifts": Shift.objects.select_related("placement__employee__user", "placement__organization").filter(starts_at__gte=timezone.now())[:8],
    }
    return render(request, "admin_portal/dashboard.html", context)


@role_required(User.Role.ADMIN)
def organizations(request):
    return render(request, "admin_portal/organizations.html", {"organizations": Organization.objects.annotate(active_placements=Count("placements", filter=Q(placements__status=Placement.Status.ACTIVE)))})


@role_required(User.Role.ADMIN)
def organization_form(request, pk=None):
    instance = get_object_or_404(Organization, pk=pk) if pk else None
    form = OrganizationForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        organization = form.save()
        audit(request, "organization.updated" if instance else "organization.created", organization)
        messages.success(request, "Opdrachtgever opgeslagen.")
        return redirect("organizations")
    return render(request, "shared/form_page.html", {"form": form, "title": "Opdrachtgever wijzigen" if instance else "Opdrachtgever toevoegen", "back_url": reverse("organizations")})


@role_required(User.Role.ADMIN)
def employees(request):
    profiles = EmployeeProfile.objects.select_related("user").prefetch_related("placements__organization")
    return render(request, "admin_portal/employees.html", {"profiles": profiles})


@role_required(User.Role.ADMIN)
def employee_edit(request, pk):
    profile = get_object_or_404(EmployeeProfile.objects.select_related("user"), pk=pk)
    form = EmployeeProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request, "employee.updated", profile)
        messages.success(request, "Werknemersprofiel opgeslagen.")
        return redirect("employees")
    return render(request, "shared/form_page.html", {"form": form, "title": f"Profiel – {profile.user.display_name}", "back_url": reverse("employees")})


@role_required(User.Role.ADMIN)
def invitations(request):
    form = InvitationForm(request.POST or None)
    invitation_link = None
    if request.method == "POST" and form.is_valid():
        invitation = form.save(commit=False)
        raw_token = secrets.token_urlsafe(32)
        invitation.token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        invitation.invited_by = request.user
        invitation.expires_at = timezone.now() + timedelta(hours=settings.INVITATION_HOURS)
        invitation.save()
        invitation_link = request.build_absolute_uri(reverse("accept_invitation", args=[raw_token]))
        audit(request, "account.invited", invitation, {"role": invitation.role})
    recent = AccountInvitation.objects.select_related("organization", "invited_by")[:20]
    accounts = User.objects.select_related("organization").order_by("role", "last_name", "first_name")
    return render(request, "admin_portal/invitations.html", {"form": form, "invitation_link": invitation_link, "invitations": recent, "accounts": accounts})


@require_POST
@role_required(User.Role.ADMIN)
def account_toggle_active(request, pk):
    account = get_object_or_404(User, pk=pk)
    if account == request.user:
        raise PermissionDenied("U kunt uw eigen account niet blokkeren.")
    if account.role == User.Role.ADMIN and account.is_active and User.objects.filter(role=User.Role.ADMIN, is_active=True).count() <= 1:
        raise PermissionDenied("Het laatste actieve adminaccount kan niet worden geblokkeerd.")
    account.is_active = not account.is_active
    account.save(update_fields=["is_active"])
    audit(request, "account.activated" if account.is_active else "account.deactivated", account)
    messages.success(request, "Account geactiveerd." if account.is_active else "Account geblokkeerd.")
    return redirect("invitations")


@require_POST
@role_required(User.Role.ADMIN)
def account_reset_2fa(request, pk):
    account = get_object_or_404(User, pk=pk)
    TwoFactorDevice.objects.filter(user=account).delete()
    RecoveryCode.objects.filter(user=account).delete()
    audit(request, "account.2fa.reset", account)
    messages.success(request, "2FA is gereset. Bij de volgende toegang moet de gebruiker opnieuw koppelen.")
    if account == request.user:
        request.session["two_factor_verified"] = False
        return redirect("two_factor_setup")
    return redirect("invitations")


@role_required(User.Role.ADMIN)
def admin_requests(request):
    requests_qs = StaffRequest.objects.select_related("organization", "created_by").prefetch_related("placements")
    placements = Placement.objects.select_related("employee__user", "organization")[:100]
    return render(request, "admin_portal/requests.html", {"staff_requests": requests_qs, "placements": placements})


@role_required(User.Role.ADMIN)
def placement_form(request, request_pk=None, pk=None):
    instance = get_object_or_404(Placement, pk=pk) if pk else None
    initial = {}
    staff_request = None
    if request_pk:
        staff_request = get_object_or_404(StaffRequest, pk=request_pk)
        initial = {"staff_request": staff_request, "organization": staff_request.organization, "job_title": staff_request.job_title, "work_location": staff_request.location, "start_date": staff_request.start_date, "billing_multiplier": staff_request.organization.default_multiplier}
    form = PlacementForm(request.POST or None, initial=initial, instance=instance)
    if request.method == "POST" and form.is_valid():
        placement = form.save()
        if placement.status == Placement.Status.ACTIVE:
            placement.employee.status = EmployeeProfile.Status.PLACED
            placement.employee.save(update_fields=["status", "updated_at"])
        if placement.staff_request:
            active_matches = placement.staff_request.placements.filter(status=Placement.Status.ACTIVE).count()
            placement.staff_request.status = StaffRequest.Status.FILLED if active_matches >= placement.staff_request.people_count else StaffRequest.Status.MATCHING
            placement.staff_request.save(update_fields=["status", "updated_at"])
        audit(request, "placement.updated" if instance else "placement.created", placement)
        messages.success(request, "Werknemer is gekoppeld aan de opdrachtgever.")
        return redirect("admin_requests")
    return render(request, "shared/form_page.html", {"form": form, "title": "Plaatsing wijzigen" if instance else "Werknemer koppelen", "back_url": reverse("admin_requests")})


def _planning_queryset(user):
    qs = Shift.objects.select_related("placement__employee__user", "placement__organization").filter(starts_at__gte=timezone.now() - timedelta(days=14))
    if user.role == User.Role.EMPLOYER:
        qs = qs.filter(placement__organization=user.organization)
    elif user.role == User.Role.EMPLOYEE:
        qs = qs.filter(placement__employee__user=user)
    return qs


@role_required(User.Role.ADMIN)
def admin_planning(request):
    form = ShiftForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        shift = form.save(commit=False)
        shift.created_by = request.user
        shift.save()
        audit(request, "shift.created", shift)
        messages.success(request, "Dienst toegevoegd.")
        return redirect("admin_planning")
    return render(request, "admin_portal/planning.html", {"shifts": _planning_queryset(request.user), "form": form})


@role_required(User.Role.ADMIN, User.Role.EMPLOYER)
def shift_edit(request, pk):
    queryset = Shift.objects.select_related("placement__organization")
    if request.user.role == User.Role.EMPLOYER:
        queryset = queryset.filter(placement__organization=request.user.organization)
    shift = get_object_or_404(queryset, pk=pk)
    if hasattr(shift, "time_entry"):
        raise PermissionDenied("Voor deze dienst zijn al uren vastgelegd. Corrigeer de uren via het urenoverzicht.")
    form = ShiftForm(request.POST or None, instance=shift)
    if request.user.role == User.Role.EMPLOYER:
        form.fields["placement"].queryset = Placement.objects.filter(organization=request.user.organization, status=Placement.Status.ACTIVE)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        if request.user.role == User.Role.EMPLOYER and updated.placement.organization_id != request.user.organization_id:
            raise PermissionDenied
        updated.save()
        audit(request, "shift.updated", updated)
        messages.success(request, "Dienst gewijzigd.")
        return redirect("admin_planning" if request.user.role == User.Role.ADMIN else "employer_planning")
    back_name = "admin_planning" if request.user.role == User.Role.ADMIN else "employer_planning"
    return render(request, "shared/form_page.html", {"form": form, "title": "Dienst wijzigen", "back_url": reverse(back_name)})


@role_required(User.Role.ADMIN)
def admin_hours(request):
    entries = TimeEntry.objects.select_related("shift__placement__employee__user", "shift__placement__organization")
    return render(request, "admin_portal/hours.html", {"entries": entries})


@role_required(User.Role.ADMIN)
def time_entry_correct(request, pk):
    entry = get_object_or_404(TimeEntry, pk=pk)
    if entry.locked_at:
        raise PermissionDenied("Deze uren zijn al geëxporteerd en vergrendeld.")
    form = TimeEntryCorrectionForm(request.POST or None, instance=entry)
    if request.method == "POST" and form.is_valid():
        corrected = form.save(commit=False)
        corrected.corrected_by = request.user
        corrected.employer_approval = TimeEntry.Approval.PENDING
        corrected.employee_approval = TimeEntry.Approval.PENDING
        corrected.employer_approved_by = None
        corrected.employer_approved_at = None
        corrected.employee_approved_at = None
        corrected.employee_dispute_reason = ""
        corrected.save()
        audit(request, "time_entry.corrected", corrected, {"reason": corrected.correction_reason})
        messages.success(request, "Uren gecorrigeerd; beide partijen moeten opnieuw accorderen.")
        return redirect("admin_hours")
    return render(request, "shared/form_page.html", {"form": form, "title": "Uren corrigeren", "back_url": reverse("admin_hours")})


@role_required(User.Role.ADMIN)
def admin_documents(request):
    form = DocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        document = form.save(commit=False)
        document.sha256 = sha256_file(document.file)
        document.uploaded_by = request.user
        document.save()
        audit(request, "document.uploaded", document, {"category": document.category, "visibility": document.visibility})
        messages.success(request, "Document beveiligd opgeslagen.")
        return redirect("admin_documents")
    return render(request, "admin_portal/documents.html", {"documents": Document.objects.select_related("employee__user", "organization"), "form": form})


@role_required(User.Role.ADMIN)
def payroll_exports(request):
    form = PayrollExportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        export = create_payroll_export(created_by=request.user, **form.cleaned_data)
        audit(request, "payroll.export.generated", export, {"items": export.item_count, "hours": str(export.total_hours)})
        if export.item_count:
            messages.success(request, f"Export gemaakt met {export.item_count} urenregels en {export.total_hours} uur.")
        else:
            messages.warning(request, "Export gemaakt, maar er stonden geen volledig geaccordeerde uren klaar.")
        return redirect("payroll_exports")
    ready = TimeEntry.objects.filter(employer_approval=TimeEntry.Approval.APPROVED, employee_approval=TimeEntry.Approval.APPROVED, locked_at__isnull=True).aggregate(count=Count("id"), hours=Sum("total_hours"))
    return render(request, "admin_portal/payroll_exports.html", {"form": form, "exports": PayrollExport.objects.all(), "ready": ready})


@role_required(User.Role.ADMIN)
def payroll_export_download(request, pk, format):
    export = get_object_or_404(PayrollExport, pk=pk)
    field = export.csv_file if format == "csv" else export.xlsx_file if format == "xlsx" else None
    if not field:
        raise Http404
    audit(request, "payroll.export.downloaded", export, {"format": format})
    return FileResponse(field.open("rb"), as_attachment=True, filename=field.name.rsplit("/", 1)[-1])


@role_required(User.Role.ADMIN)
def audit_logs(request):
    logs = AuditLog.objects.select_related("actor")[:250]
    return render(request, "admin_portal/audit_logs.html", {"logs": logs})


@role_required(User.Role.EMPLOYER)
def employer_dashboard(request):
    org = request.user.organization
    if not org:
        raise PermissionDenied("Dit werkgeversaccount is niet aan een opdrachtgever gekoppeld.")
    context = {
        "organization": org,
        "active_placements": Placement.objects.filter(organization=org, status=Placement.Status.ACTIVE).count(),
        "open_requests": StaffRequest.objects.filter(organization=org, status__in=[StaffRequest.Status.OPEN, StaffRequest.Status.MATCHING]).count(),
        "pending_hours": TimeEntry.objects.filter(shift__placement__organization=org, employer_approval=TimeEntry.Approval.PENDING).count(),
        "upcoming_shifts": _planning_queryset(request.user).filter(starts_at__gte=timezone.now())[:8],
    }
    return render(request, "employer_portal/dashboard.html", context)


@role_required(User.Role.EMPLOYER)
def employer_requests(request):
    form = StaffRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.organization = request.user.organization
        item.created_by = request.user
        item.save()
        audit(request, "staff_request.created", item)
        messages.success(request, "Personeelsaanvraag ingediend.")
        return redirect("employer_requests")
    items = StaffRequest.objects.filter(organization=request.user.organization)
    return render(request, "employer_portal/requests.html", {"form": form, "staff_requests": items})


@role_required(User.Role.EMPLOYER)
def employer_workers(request):
    placements = Placement.objects.select_related("employee__user").filter(organization=request.user.organization).exclude(status=Placement.Status.ENDED)
    return render(request, "employer_portal/workers.html", {"placements": placements})


@role_required(User.Role.EMPLOYER)
def employer_worker_detail(request, pk):
    placement = get_object_or_404(Placement.objects.select_related("employee__user"), pk=pk, organization=request.user.organization)
    return render(request, "employer_portal/worker_detail.html", {"placement": placement})


@role_required(User.Role.EMPLOYER)
def employer_planning(request):
    form = ShiftForm(request.POST or None)
    form.fields["placement"].queryset = Placement.objects.filter(organization=request.user.organization, status=Placement.Status.ACTIVE)
    if request.method == "POST" and form.is_valid():
        shift = form.save(commit=False)
        if shift.placement.organization_id != request.user.organization_id:
            raise PermissionDenied
        shift.created_by = request.user
        shift.save()
        audit(request, "shift.created", shift)
        messages.success(request, "Dienst toegevoegd aan de planning.")
        return redirect("employer_planning")
    return render(request, "employer_portal/planning.html", {"form": form, "shifts": _planning_queryset(request.user)})


@role_required(User.Role.EMPLOYER)
def employer_hours(request):
    shifts = _planning_queryset(request.user).filter(starts_at__lte=timezone.now()).order_by("-starts_at")
    return render(request, "employer_portal/hours.html", {"shifts": shifts})


@role_required(User.Role.EMPLOYER)
def employer_approve_shift(request, pk):
    shift = get_object_or_404(Shift.objects.select_related("placement__organization"), pk=pk, placement__organization=request.user.organization)
    entry = TimeEntry.objects.filter(shift=shift).first()
    if entry and entry.locked_at:
        raise PermissionDenied("Deze uren zijn al geëxporteerd.")
    if entry and entry.employer_approval == TimeEntry.Approval.APPROVED:
        messages.info(request, "Deze uren zijn al goedgekeurd. Een wijziging loopt via Human Potentials.")
        return redirect("employer_hours")
    instance = entry or TimeEntry(shift=shift, actual_start=shift.starts_at, actual_end=shift.ends_at, break_minutes=shift.break_minutes)
    form = EmployerHoursApprovalForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        entry = form.save(commit=False)
        entry.shift = shift
        entry.employer_approval = TimeEntry.Approval.APPROVED
        entry.employee_approval = TimeEntry.Approval.PENDING
        entry.employee_dispute_reason = ""
        entry.employer_approved_by = request.user
        entry.employer_approved_at = timezone.now()
        entry.employee_approved_at = None
        entry.save()
        shift.status = Shift.Status.WORKED
        shift.save(update_fields=["status", "updated_at"])
        audit(request, "time_entry.employer_approved", entry)
        messages.success(request, "Uren goedgekeurd. De werknemer kan nu accorderen.")
        return redirect("employer_hours")
    return render(request, "shared/form_page.html", {"form": form, "title": f"Werkelijke uren – {shift.placement.employee.user.display_name}", "back_url": reverse("employer_hours")})


@role_required(User.Role.EMPLOYER)
def employer_absence(request):
    form = AbsenceForm(request.POST or None)
    form.fields["placement"].queryset = Placement.objects.filter(organization=request.user.organization, status=Placement.Status.ACTIVE)
    if request.method == "POST" and form.is_valid():
        report = form.save(commit=False)
        if report.placement.organization_id != request.user.organization_id:
            raise PermissionDenied
        report.employee = report.placement.employee
        report.reported_by = request.user
        report.save()
        audit(request, "absence.reported", report)
        messages.success(request, "Ziekteverzuim vastgelegd. Leg geen medische details in het systeem vast.")
        return redirect("employer_absence")
    reports = AbsenceReport.objects.select_related("employee__user").filter(placement__organization=request.user.organization)
    return render(request, "employer_portal/absence.html", {"form": form, "reports": reports})


@role_required(User.Role.EMPLOYER)
def employer_documents(request):
    documents = Document.objects.filter(organization=request.user.organization, visibility__in=[Document.Visibility.EMPLOYER, Document.Visibility.BOTH]).select_related("employee__user")
    return render(request, "employer_portal/documents.html", {"documents": documents})


@role_required(User.Role.EMPLOYEE)
def employee_dashboard(request):
    profile = get_object_or_404(EmployeeProfile, user=request.user)
    entries = TimeEntry.objects.filter(shift__placement__employee=profile, employer_approval=TimeEntry.Approval.APPROVED, employee_approval=TimeEntry.Approval.PENDING)
    context = {"profile": profile, "next_shift": _planning_queryset(request.user).filter(starts_at__gte=timezone.now()).first(), "pending_entries": entries, "active_placement": profile.placements.filter(status=Placement.Status.ACTIVE).select_related("organization").first()}
    return render(request, "employee_portal/dashboard.html", context)


@role_required(User.Role.EMPLOYEE)
def employee_schedule(request):
    return render(request, "employee_portal/schedule.html", {"shifts": _planning_queryset(request.user)})


@role_required(User.Role.EMPLOYEE)
def employee_hours(request):
    entries = TimeEntry.objects.select_related("shift__placement__organization").filter(shift__placement__employee__user=request.user)
    return render(request, "employee_portal/hours.html", {"entries": entries})


@require_POST
@role_required(User.Role.EMPLOYEE)
def employee_time_action(request, pk, action):
    entry = get_object_or_404(TimeEntry, pk=pk, shift__placement__employee__user=request.user)
    if entry.locked_at:
        raise PermissionDenied("Deze uren zijn al verwerkt.")
    if entry.employer_approval != TimeEntry.Approval.APPROVED:
        raise PermissionDenied("De werkgever moet de uren eerst goedkeuren.")
    if action == "approve":
        entry.employee_approval = TimeEntry.Approval.APPROVED
        entry.employee_approved_at = timezone.now()
        entry.employee_dispute_reason = ""
        label = "Uren geaccordeerd en klaargezet voor de payroll-export."
    elif action == "dispute":
        reason = request.POST.get("reason", "").strip()
        if not reason:
            messages.error(request, "Geef kort aan welke tijd of pauze niet klopt.")
            return redirect("employee_hours")
        entry.employee_approval = TimeEntry.Approval.DISPUTED
        entry.employee_approved_at = None
        entry.employee_dispute_reason = reason[:300]
        label = "Uren gemarkeerd voor controle door Human Potentials."
    else:
        raise Http404
    entry.save()
    audit(request, f"time_entry.employee_{action}", entry, {"reason": entry.employee_dispute_reason} if action == "dispute" else None)
    messages.success(request, label)
    return redirect("employee_hours")


@role_required(User.Role.EMPLOYEE)
def employee_availability(request):
    profile = get_object_or_404(EmployeeProfile, user=request.user)
    form = AvailabilityForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        item, _ = Availability.objects.update_or_create(
            employee=profile,
            date=data["date"],
            defaults={
                "available": data["available"],
                "available_from": data.get("available_from"),
                "available_until": data.get("available_until"),
                "note": data.get("note", ""),
            },
        )
        audit(request, "availability.updated", item)
        messages.success(request, "Beschikbaarheid opgeslagen.")
        return redirect("employee_availability")
    return render(request, "employee_portal/availability.html", {"form": form, "items": profile.availability.all()[:60]})


@role_required(User.Role.EMPLOYEE)
def employee_documents(request):
    profile = get_object_or_404(EmployeeProfile, user=request.user)
    form = EmployeeDocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        document = form.save(commit=False)
        document.category = Document.Category.EMPLOYEE_UPLOAD
        document.visibility = Document.Visibility.ADMIN
        document.employee = profile
        document.uploaded_by = request.user
        document.sha256 = sha256_file(document.file)
        document.save()
        audit(request, "document.employee_uploaded", document)
        messages.success(request, "Document beveiligd geüpload voor Human Potentials.")
        return redirect("employee_documents")
    documents = Document.objects.filter(employee=profile, visibility__in=[Document.Visibility.EMPLOYEE, Document.Visibility.BOTH])
    return render(request, "employee_portal/documents.html", {"form": form, "documents": documents})


@login_required
def document_download(request, pk):
    document = get_object_or_404(Document, pk=pk)
    if not can_access_document(request.user, document):
        raise PermissionDenied
    audit(request, "document.downloaded", document)
    response = FileResponse(document.file.open("rb"), as_attachment=True, filename=document.file.name.rsplit("/", 1)[-1])
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@require_POST
@login_required
def document_sign(request, pk):
    document = get_object_or_404(Document, pk=pk)
    if not can_access_document(request.user, document):
        raise PermissionDenied
    allowed = (request.user.role == User.Role.EMPLOYER and document.requires_employer_signature) or (request.user.role == User.Role.EMPLOYEE and document.requires_employee_signature)
    if not allowed:
        raise PermissionDenied("Voor dit document is geen handtekening van uw rol gevraagd.")
    signature, created = DocumentSignature.objects.get_or_create(document=document, signer=request.user, defaults={"signed_hash": document.sha256, "signer_name": request.user.display_name, "ip_address": client_ip(request), "user_agent": request.META.get("HTTP_USER_AGENT", "")[:300]})
    if created:
        audit(request, "document.signed", document, {"hash": document.sha256})
        messages.success(request, "Ondertekening vastgelegd met tijdstip en documenthash.")
    return redirect("employer_documents" if request.user.role == User.Role.EMPLOYER else "employee_documents")
