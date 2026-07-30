import hashlib
import logging
import secrets
from datetime import date, datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.utils import translation
from django.views.decorators.http import require_POST

from .decorators import role_required
from .forms import (
    AccountDeleteForm,
    ActionCompletionForm,
    ActionItemForm,
    AbsenceForm,
    AbsenceFollowUpForm,
    AvailabilityForm,
    CandidateDocumentForm,
    CRMInteractionForm,
    DocumentForm,
    EmployeeDocumentForm,
    EmployeeProfileForm,
    EmployeeSelfServiceForm,
    EmployerHoursApprovalForm,
    InvitationAcceptForm,
    InvitationForm,
    LeaveDecisionForm,
    LeaveRequestForm,
    LoginForm,
    OrganizationForm,
    OrganizationBranchForm,
    OrganizationContactForm,
    OTPForm,
    PayrollExportForm,
    PlacementForm,
    ShiftForm,
    StaffRequestForm,
    StaffRequestManagementForm,
    TimeEntryCorrectionForm,
)
from .models import (
    ActionItem,
    AbsenceReport,
    AccountInvitation,
    AuditLog,
    Availability,
    CRMInteraction,
    Document,
    DocumentSignature,
    EmployeeProfile,
    LeaveRequest,
    Notification,
    Organization,
    OrganizationBranch,
    OrganizationContact,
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
from .services import (
    audit,
    can_access_document,
    client_ip,
    create_payroll_export,
    create_shifts_from_form,
    ensure_absence_follow_up,
    ensure_time_entry,
    notify_hours_disputed,
    notify_invoice_ready,
    notify_new_shifts,
    synchronize_placement,
)


logger = logging.getLogger(__name__)


def home(request):
    return render(request, "public/home.html")


def public_employers(request):
    return render(request, "public/employers.html")


def public_workers(request):
    return render(request, "public/workers.html")


def public_apply(request):
    return render(request, "public/apply.html")


def public_about(request):
    return render(request, "public/about.html")


def public_contact(request):
    return render(request, "public/contact.html")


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
    form = InvitationAcceptForm(unsaved_user, request.POST or None, invitation=invitation)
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
    if request.user.role == User.Role.INTERCEDENT:
        return redirect("intercedent_dashboard")
    if request.user.role == User.Role.EMPLOYER:
        return redirect("employer_dashboard")
    return redirect("employee_dashboard")


@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    today = timezone.localdate()
    context = {
        "active_workers": Placement.objects.filter(status=Placement.Status.ACTIVE).values("employee").distinct().count(),
        "organizations": Organization.objects.filter(status=Organization.Status.ACTIVE).count(),
        "open_requests": StaffRequest.objects.filter(status__in=[StaffRequest.Status.OPEN, StaffRequest.Status.MATCHING]).count(),
        "pending_hours": TimeEntry.objects.filter(Q(employer_approval=TimeEntry.Approval.PENDING) | Q(employee_approval=TimeEntry.Approval.PENDING)).count(),
        "recent_requests": StaffRequest.objects.select_related("organization")[:6],
        "upcoming_shifts": Shift.objects.select_related("placement__employee__user", "placement__organization").filter(starts_at__gte=timezone.now())[:8],
        "compliance_attention": EmployeeProfile.objects.filter(
            Q(compliance_checked=False)
            | Q(work_authorization_status="")
            | Q(work_authorization_expires_at__lte=today + timedelta(days=30))
        ).distinct().count(),
        "pending_leave": LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING).count(),
    }
    return render(request, "admin_portal/dashboard.html", context)


@role_required(User.Role.ADMIN)
def admin_compliance(request):
    today = timezone.localdate()
    profiles = (
        EmployeeProfile.objects.select_related("user")
        .prefetch_related("documents")
        .order_by("work_authorization_expires_at", "user__last_name")
    )
    return render(
        request,
        "admin_portal/compliance.html",
        {
            "profiles": profiles,
            "today": today,
            "warning_date": today + timedelta(days=30),
            "pending_leave": LeaveRequest.objects.select_related("employee__user").filter(status=LeaveRequest.Status.PENDING),
        },
    )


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
    activation_code = None
    welcome_email_sent = False
    if request.method == "POST" and form.is_valid():
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        normalized_code = "".join(secrets.choice(alphabet) for _ in range(10))
        activation_code = f"{normalized_code[:5]}-{normalized_code[5:]}"
        try:
            with transaction.atomic():
                invitation = form.save(commit=False)
                raw_token = secrets.token_urlsafe(32)
                invitation.token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
                invitation.activation_code_hash = make_password(normalized_code)
                invitation.invited_by = request.user
                invitation.expires_at = timezone.now() + timedelta(hours=settings.INVITATION_HOURS)
                invitation.save()
                invitation_link = request.build_absolute_uri(reverse("accept_invitation", args=[raw_token]))
                email_context = {
                    "invitation": invitation,
                    "invitation_link": invitation_link,
                    "activation_code": activation_code,
                    "expires_at": timezone.localtime(invitation.expires_at),
                }
                email = EmailMultiAlternatives(
                    subject="Welkom bij Human Potentials – activeer uw account",
                    body=render_to_string("accounts/welcome_email.txt", email_context),
                    from_email=settings.ACCOUNTS_FROM_EMAIL,
                    to=[invitation.email],
                )
                email.attach_alternative(render_to_string("accounts/welcome_email.html", email_context), "text/html")
                email.send(fail_silently=False)
                invitation.email_sent_at = timezone.now()
                invitation.save(update_fields=["email_sent_at", "updated_at"])
                audit(request, "account.invited", invitation, {"role": invitation.role, "welcome_email_sent": True})
                welcome_email_sent = True
                messages.success(request, f"De welkomstmail is verzonden naar {invitation.email}.")
        except Exception:
            logger.exception("Welkomstmail kon niet worden verzonden")
            invitation_link = None
            activation_code = None
            form.add_error(None, "Het account is niet aangemaakt omdat de welkomstmail niet kon worden verzonden. Controleer de e-mailinstellingen en probeer opnieuw.")
    recent = AccountInvitation.objects.select_related("organization", "invited_by")[:20]
    accounts = User.objects.select_related("organization").order_by("role", "last_name", "first_name")
    return render(
        request,
        "admin_portal/invitations.html",
        {
            "form": form,
            "invitation_link": invitation_link,
            "activation_code": activation_code,
            "welcome_email_sent": welcome_email_sent,
            "invitations": recent,
            "accounts": accounts,
        },
    )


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
def account_delete(request, pk):
    account = get_object_or_404(User.objects.select_related("organization"), pk=pk)
    if account == request.user:
        raise PermissionDenied("U kunt uw eigen account niet verwijderen.")
    if account.role == User.Role.ADMIN and User.objects.filter(role=User.Role.ADMIN, is_active=True).count() <= 1:
        raise PermissionDenied("Het laatste actieve adminaccount kan niet worden verwijderd.")
    form = AccountDeleteForm(request.POST or None, account=account)
    if request.method == "POST" and form.is_valid():
        documents = list(Document.objects.filter(employee__user=account))
        file_references = [(document.file.storage, document.file.name) for document in documents if document.file]
        try:
            with transaction.atomic():
                audit(request, "account.deleted", account, {"email": account.email, "role": account.role})
                account.delete()
        except ProtectedError:
            form.add_error(
                None,
                "Dit account hoort bij verplichte operationele historie en kan daarom niet volledig worden verwijderd. Blokkeer het account en laat de bewaartermijn eerst beoordelen.",
            )
        else:
            for storage, name in file_references:
                transaction.on_commit(lambda storage=storage, name=name: storage.delete(name))
            messages.success(request, "Het account en de verwijderbare persoonsgegevens zijn definitief verwijderd.")
            return redirect("invitations")
    return render(
        request,
        "admin_portal/account_delete.html",
        {"account": account, "form": form},
    )


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_dashboard(request):
    today = timezone.localdate()
    actions = ActionItem.objects.select_related(
        "employee__user",
        "organization",
        "assigned_to",
    ).filter(status=ActionItem.Status.OPEN)
    if request.user.role == User.Role.INTERCEDENT:
        actions = actions.filter(assigned_to=request.user)
    context = {
        "new_candidates": EmployeeProfile.objects.filter(status__in=[EmployeeProfile.Status.NEW, EmployeeProfile.Status.INTAKE]).count(),
        "available_candidates": EmployeeProfile.objects.filter(status=EmployeeProfile.Status.AVAILABLE).count(),
        "open_vacancies": StaffRequest.objects.filter(status__in=[StaffRequest.Status.OPEN, StaffRequest.Status.MATCHING]).count(),
        "active_customers": Organization.objects.filter(crm_stage=Organization.CRMStage.CUSTOMER).count(),
        "pending_leave": LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING).count(),
        "follow_ups": actions.filter(due_at__date__lte=today).order_by("due_at")[:8],
        "today_actions": actions.filter(due_at__date=today).count(),
        "overdue_actions": actions.filter(due_at__date__lt=today).count(),
        "recent_candidates": EmployeeProfile.objects.select_related("user").order_by("-updated_at")[:8],
    }
    return render(request, "intercedent_portal/dashboard.html", context)


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_agenda(request):
    today = timezone.localdate()
    actions = ActionItem.objects.select_related(
        "employee__user",
        "organization",
        "assigned_to",
        "absence_report",
    ).filter(status=ActionItem.Status.OPEN)
    if request.user.role == User.Role.INTERCEDENT:
        actions = actions.filter(assigned_to=request.user)
    context = {
        "overdue_actions": actions.filter(due_at__date__lt=today).order_by("due_at"),
        "today_items": actions.filter(due_at__date=today).order_by("due_at"),
        "upcoming_actions": actions.filter(due_at__date__gt=today).order_by("due_at")[:80],
        "completed_actions": ActionItem.objects.select_related("employee__user", "organization")
        .filter(status=ActionItem.Status.COMPLETED)
        .order_by("-completed_at")[:15],
        "completion_form": ActionCompletionForm(),
    }
    return render(request, "intercedent_portal/agenda.html", context)


@require_POST
@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_action_complete(request, pk):
    queryset = ActionItem.objects.filter(status=ActionItem.Status.OPEN)
    if request.user.role == User.Role.INTERCEDENT:
        queryset = queryset.filter(assigned_to=request.user)
    item = get_object_or_404(queryset, pk=pk)
    form = ActionCompletionForm(request.POST)
    if form.is_valid():
        item.status = ActionItem.Status.COMPLETED
        item.completed_at = timezone.now()
        item.completion_note = form.cleaned_data["completion_note"]
        item.save(update_fields=["status", "completed_at", "completion_note", "updated_at"])
        audit(request, "action_item.completed", item, {"kind": item.kind})
        messages.success(request, "Actiepunt afgerond.")
    return redirect(request.POST.get("next") or "intercedent_agenda")


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_absence_followup(request, pk):
    report = get_object_or_404(
        AbsenceReport.objects.select_related("employee__user", "placement__organization"),
        pk=pk,
    )
    form = AbsenceFollowUpForm(request.POST or None, instance=report)
    if request.method == "POST" and form.is_valid():
        report = form.save()
        if report.status == AbsenceReport.Status.RECOVERED:
            report.action_items.filter(status=ActionItem.Status.OPEN).update(
                status=ActionItem.Status.COMPLETED,
                completed_at=timezone.now(),
                completion_note="Automatisch afgerond na herstelmelding.",
                updated_at=timezone.now(),
            )
        else:
            ensure_absence_follow_up(report=report, created_by=request.user)
        audit(request, "absence.followed_up", report, {"status": report.status})
        messages.success(request, "Verzuimopvolging opgeslagen.")
        return redirect("intercedent_agenda")
    return render(
        request,
        "shared/form_page.html",
        {
            "form": form,
            "title": f"Verzuim opvolgen - {report.employee.user.display_name}",
            "back_url": reverse("intercedent_agenda"),
        },
    )


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_candidates(request):
    profiles = EmployeeProfile.objects.select_related("user")
    status = request.GET.get("status", "")
    query = request.GET.get("q", "").strip()
    if status in EmployeeProfile.Status.values:
        profiles = profiles.filter(status=status)
    if query:
        profiles = profiles.filter(
            Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(user__email__icontains=query)
            | Q(payroll_employee_number__icontains=query)
            | Q(city__icontains=query)
            | Q(desired_sector__icontains=query)
        )
    profiles = list(profiles)
    pipeline_columns = [
        {
            "code": code,
            "label": label,
            "profiles": [profile for profile in profiles if profile.status == code],
        }
        for code, label in EmployeeProfile.Status.choices
    ]
    return render(
        request,
        "intercedent_portal/candidates.html",
        {
            "profiles": profiles,
            "pipeline_columns": pipeline_columns,
            "statuses": EmployeeProfile.Status.choices,
            "selected_status": status,
            "query": query,
        },
    )


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_candidate_detail(request, pk):
    profile = get_object_or_404(EmployeeProfile.objects.select_related("user"), pk=pk)
    allowed_visibility = [Document.Visibility.STAFF]
    if request.user.role == User.Role.ADMIN:
        allowed_visibility.append(Document.Visibility.ADMIN)
    documents = profile.documents.filter(visibility__in=allowed_visibility).select_related("uploaded_by")
    audit(request, "candidate.viewed", profile, {"sensitive_summary": True})
    return render(
        request,
        "intercedent_portal/candidate_detail.html",
        {
            "profile": profile,
            "documents": documents,
            "interactions": profile.interactions.select_related("created_by")[:30],
            "placements": profile.placements.select_related("organization", "staff_request"),
            "document_form": CandidateDocumentForm(prefix="document"),
            "interaction_form": CRMInteractionForm(prefix="interaction"),
            "action_form": ActionItemForm(prefix="action", subject_type="employee"),
            "action_items": profile.action_items.select_related("assigned_to").filter(status=ActionItem.Status.OPEN)[:20],
            "absence_reports": profile.absence_reports.select_related("placement__organization")[:20],
            "pipeline": EmployeeProfile.Status.choices,
        },
    )


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_candidate_edit(request, pk):
    profile = get_object_or_404(EmployeeProfile.objects.select_related("user"), pk=pk)
    previous_status = profile.status
    form = EmployeeProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        profile = form.save()
        audit(request, "candidate.updated", profile, {"status_from": previous_status, "status_to": profile.status})
        messages.success(request, "Kandidatenprofiel en ATS-status opgeslagen.")
        return redirect("intercedent_candidate_detail", pk=profile.pk)
    return render(request, "shared/form_page.html", {"form": form, "title": f"Kandidaat · {profile.user.display_name}", "back_url": reverse("intercedent_candidate_detail", args=[profile.pk]), "privacy_context": True})


@require_POST
@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_candidate_document(request, pk):
    profile = get_object_or_404(EmployeeProfile, pk=pk)
    form = CandidateDocumentForm(request.POST, request.FILES, prefix="document")
    if form.is_valid():
        document = form.save(commit=False)
        document.employee = profile
        document.visibility = Document.Visibility.STAFF
        document.uploaded_by = request.user
        document.sha256 = sha256_file(document.file)
        document.save()
        audit(request, "candidate.document.uploaded", document, {"category": document.category})
        messages.success(request, "Document intern en afgeschermd opgeslagen.")
    else:
        messages.error(request, "Het document kon niet worden opgeslagen. Controleer type en bestandsgrootte.")
    return redirect("intercedent_candidate_detail", pk=profile.pk)


@require_POST
@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_candidate_interaction(request, pk):
    profile = get_object_or_404(EmployeeProfile, pk=pk)
    form = CRMInteractionForm(request.POST, prefix="interaction")
    if form.is_valid():
        interaction = form.save(commit=False)
        interaction.employee = profile
        interaction.created_by = request.user
        interaction.save()
        audit(request, "candidate.crm.created", interaction)
        messages.success(request, "Contactmoment toegevoegd.")
    else:
        messages.error(request, "Contactmoment is niet opgeslagen; controleer de velden.")
    return redirect("intercedent_candidate_detail", pk=profile.pk)


@require_POST
@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_candidate_action(request, pk):
    profile = get_object_or_404(EmployeeProfile, pk=pk)
    form = ActionItemForm(request.POST, prefix="action", subject_type="employee")
    if form.is_valid():
        item = form.save(commit=False)
        item.employee = profile
        item.assigned_to = request.user
        item.created_by = request.user
        item.save()
        audit(request, "candidate.action.created", item)
        messages.success(request, "Begeleidingsmoment toegevoegd aan de agenda.")
    else:
        messages.error(request, "Het begeleidingsmoment kon niet worden opgeslagen.")
    return redirect("intercedent_candidate_detail", pk=profile.pk)


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_customers(request):
    open_actions = ActionItem.objects.filter(status=ActionItem.Status.OPEN).order_by("due_at")
    customers = Organization.objects.select_related("assigned_intercedent").prefetch_related(
        Prefetch("action_items", queryset=open_actions, to_attr="open_actions")
    ).annotate(
        contact_count=Count("contacts", distinct=True), branch_count=Count("branches", distinct=True)
    )
    return render(request, "intercedent_portal/customers.html", {"customers": customers})


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_customer_form(request, pk=None):
    instance = get_object_or_404(Organization, pk=pk) if pk else None
    form = OrganizationForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        customer = form.save()
        audit(request, "customer.updated" if instance else "customer.created", customer, {"crm_stage": customer.crm_stage})
        messages.success(request, "Klant en CRM-fase opgeslagen.")
        return redirect("intercedent_customer_detail", pk=customer.pk)
    return render(request, "shared/form_page.html", {"form": form, "title": "Klant wijzigen" if instance else "Klant toevoegen", "back_url": reverse("intercedent_customers")})


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_customer_detail(request, pk):
    customer = get_object_or_404(Organization, pk=pk)
    contact_form = OrganizationContactForm(prefix="contact")
    branch_form = OrganizationBranchForm(prefix="branch")
    interaction_form = CRMInteractionForm(prefix="interaction")
    action_form = ActionItemForm(prefix="action", subject_type="organization")
    if request.method == "POST":
        form_type = request.POST.get("form_type")
        if form_type == "contact":
            contact_form = OrganizationContactForm(request.POST, prefix="contact")
            if contact_form.is_valid():
                contact = contact_form.save(commit=False)
                contact.organization = customer
                if contact.is_primary:
                    customer.contacts.update(is_primary=False)
                contact.save()
                audit(request, "customer.contact.created", contact)
                messages.success(request, "Contactpersoon toegevoegd.")
                return redirect("intercedent_customer_detail", pk=customer.pk)
        elif form_type == "branch":
            branch_form = OrganizationBranchForm(request.POST, prefix="branch")
            if branch_form.is_valid():
                branch = branch_form.save(commit=False)
                branch.organization = customer
                branch.save()
                audit(request, "customer.branch.created", branch)
                messages.success(request, "Vestiging toegevoegd.")
                return redirect("intercedent_customer_detail", pk=customer.pk)
        elif form_type == "interaction":
            interaction_form = CRMInteractionForm(request.POST, prefix="interaction")
            if interaction_form.is_valid():
                interaction = interaction_form.save(commit=False)
                interaction.organization = customer
                interaction.created_by = request.user
                interaction.save()
                audit(request, "customer.crm.created", interaction)
                messages.success(request, "Contactmoment toegevoegd.")
                return redirect("intercedent_customer_detail", pk=customer.pk)
        elif form_type == "action":
            action_form = ActionItemForm(request.POST, prefix="action", subject_type="organization")
            if action_form.is_valid():
                item = action_form.save(commit=False)
                item.organization = customer
                item.assigned_to = customer.assigned_intercedent or request.user
                item.created_by = request.user
                item.save()
                audit(request, "customer.action.created", item)
                messages.success(request, "Klantactie toegevoegd aan de agenda.")
                return redirect("intercedent_customer_detail", pk=customer.pk)
        messages.error(request, "De invoer kon niet worden opgeslagen; controleer de gemarkeerde velden.")
    return render(
        request,
        "intercedent_portal/customer_detail.html",
        {
            "customer": customer,
            "contact_form": contact_form,
            "branch_form": branch_form,
            "interaction_form": interaction_form,
            "action_form": action_form,
            "interactions": customer.interactions.select_related("created_by")[:30],
            "action_items": customer.action_items.select_related("assigned_to").filter(status=ActionItem.Status.OPEN)[:20],
        },
    )


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_vacancies(request):
    vacancies = StaffRequest.objects.select_related("organization", "created_by").prefetch_related("placements")
    return render(request, "intercedent_portal/vacancies.html", {"vacancies": vacancies})


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_vacancy_form(request, pk=None):
    instance = get_object_or_404(StaffRequest, pk=pk) if pk else None
    form = StaffRequestManagementForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        vacancy = form.save(commit=False)
        if not vacancy.created_by_id:
            vacancy.created_by = request.user
        vacancy.save()
        audit(request, "vacancy.updated" if instance else "vacancy.created", vacancy, {"status": vacancy.status})
        messages.success(request, "Vacature opgeslagen.")
        return redirect("intercedent_vacancies")
    return render(request, "shared/form_page.html", {"form": form, "title": "Vacature wijzigen" if instance else "Vacature toevoegen", "back_url": reverse("intercedent_vacancies")})


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def intercedent_matching(request):
    initial = {}
    vacancy_id = request.GET.get("vacature")
    employee_id = request.GET.get("werknemer")
    if vacancy_id:
        vacancy = get_object_or_404(StaffRequest, pk=vacancy_id)
        initial = {
            "staff_request": vacancy,
            "organization": vacancy.organization,
            "job_title": vacancy.job_title,
            "work_location": vacancy.location,
            "start_date": vacancy.start_date,
        }
    if employee_id:
        initial["employee"] = get_object_or_404(EmployeeProfile, pk=employee_id)
    form = PlacementForm(request.POST or None, initial=initial)
    form.fields["employee"].queryset = EmployeeProfile.objects.filter(
        status__in=[EmployeeProfile.Status.WORK_AUTHORIZED, EmployeeProfile.Status.AVAILABLE, EmployeeProfile.Status.PROPOSED, EmployeeProfile.Status.PLACED]
    ).select_related("user")
    if request.method == "POST" and form.is_valid():
        placement = form.save()
        synchronize_placement(placement=placement)
        audit(request, "matching.placement.created", placement, {"status": placement.status})
        messages.success(request, "Match en plaatsingsstatus opgeslagen.")
        return redirect("intercedent_matching")
    placements = Placement.objects.select_related("employee__user", "organization", "staff_request")[:100]
    return render(request, "intercedent_portal/matching.html", {"form": form, "placements": placements})


@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def leave_requests_review(request):
    requests_qs = LeaveRequest.objects.select_related("employee__user", "reviewed_by")
    return render(request, "intercedent_portal/leave_requests.html", {"leave_requests": requests_qs})


@require_POST
@role_required(User.Role.INTERCEDENT, User.Role.ADMIN)
def leave_request_decision(request, pk):
    item = get_object_or_404(LeaveRequest, pk=pk, status=LeaveRequest.Status.PENDING)
    form = LeaveDecisionForm(request.POST)
    if form.is_valid():
        item.status = form.cleaned_data["decision"]
        item.decision_note = form.cleaned_data["decision_note"]
        item.reviewed_by = request.user
        item.reviewed_at = timezone.now()
        item.save()
        audit(request, "leave.decided", item, {"decision": item.status})
        messages.success(request, "Verlofaanvraag beoordeeld.")
    return redirect("leave_requests_review")


@role_required(User.Role.ADMIN)
def admin_requests(request):
    requests_qs = StaffRequest.objects.select_related("organization", "created_by").prefetch_related("placements")
    placements = Placement.objects.select_related("employee__user", "organization")[:100]
    return render(request, "admin_portal/requests.html", {"staff_requests": requests_qs, "placements": placements})


@role_required(User.Role.ADMIN)
def placement_form(request, request_pk=None, pk=None, employee_pk=None):
    instance = get_object_or_404(Placement, pk=pk) if pk else None
    previous_staff_request_id = instance.staff_request_id if instance else None
    initial = {}
    if request_pk:
        staff_request = get_object_or_404(StaffRequest, pk=request_pk)
        initial = {"staff_request": staff_request, "organization": staff_request.organization, "job_title": staff_request.job_title, "work_location": staff_request.location, "start_date": staff_request.start_date, "billing_multiplier": staff_request.organization.default_multiplier}
    if employee_pk:
        initial["employee"] = get_object_or_404(EmployeeProfile, pk=employee_pk)
    form = PlacementForm(request.POST or None, initial=initial, instance=instance)
    if request.method == "POST" and form.is_valid():
        placement = form.save()
        synchronize_placement(placement=placement, previous_staff_request_id=previous_staff_request_id)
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


def _schedulable_placements(organization=None):
    placements = Placement.objects.filter(
        status__in=[Placement.Status.APPROVED, Placement.Status.ACTIVE],
    )
    if organization:
        placements = placements.filter(organization=organization)
    return placements.select_related("employee__user", "organization")


def _selected_week(request):
    raw = request.GET.get("week", "")
    try:
        selected = date.fromisoformat(raw)
    except ValueError:
        selected = timezone.localdate()
    monday = selected - timedelta(days=selected.weekday())
    return monday


def _week_context(request, shifts, leave_requests=None):
    monday = _selected_week(request)
    sunday = monday + timedelta(days=6)
    shifts = list(shifts.filter(starts_at__date__range=(monday, sunday)).order_by("starts_at"))
    leave_requests = list(leave_requests or [])
    days = []
    weekday_labels = ("Maandag", "Dinsdag", "Woensdag", "Donderdag", "Vrijdag", "Zaterdag", "Zondag")
    for offset in range(7):
        day = monday + timedelta(days=offset)
        days.append(
            {
                "date": day,
                "label": weekday_labels[offset],
                "shifts": [shift for shift in shifts if timezone.localtime(shift.starts_at).date() == day],
                "leave": [item for item in leave_requests if item.start_date <= day <= item.end_date],
            }
        )
    return {
        "week_days": days,
        "today": timezone.localdate(),
        "week_start": monday,
        "week_end": sunday,
        "previous_week": (monday - timedelta(days=7)).isoformat(),
        "next_week": (monday + timedelta(days=7)).isoformat(),
    }


@role_required(User.Role.ADMIN)
def admin_planning(request):
    form = ShiftForm(request.POST or None, allow_recurrence=True)
    form.fields["placement"].queryset = _schedulable_placements()
    if request.method == "POST" and form.is_valid():
        try:
            shifts, skipped = create_shifts_from_form(form=form, created_by=request.user)
        except ValidationError as exc:
            form.add_error(None, exc.messages[0])
        else:
            for shift in shifts:
                audit(request, "shift.created", shift, {"recurring_batch": len(shifts) > 1})
            notify_new_shifts(
                shifts=shifts,
                schedule_url=request.build_absolute_uri(reverse("employee_schedule")),
            )
            message = f"{len(shifts)} dienst{'en' if len(shifts) != 1 else ''} toegevoegd."
            if skipped:
                message += f" {skipped} bestaande of overlappende dienst{'en' if skipped != 1 else ''} overgeslagen."
            messages.success(request, message)
            return redirect("admin_planning")
    return render(request, "admin_portal/planning.html", {"shifts": _planning_queryset(request.user), "form": form})


@role_required(User.Role.ADMIN, User.Role.EMPLOYER)
def shift_edit(request, pk):
    queryset = Shift.objects.select_related("placement__organization")
    if request.user.role == User.Role.EMPLOYER:
        queryset = queryset.filter(placement__organization=request.user.organization)
    shift = get_object_or_404(queryset, pk=pk)
    entry = TimeEntry.objects.filter(shift=shift).first()
    if entry and (
        entry.locked_at
        or entry.employer_approval != TimeEntry.Approval.PENDING
        or entry.employee_approval != TimeEntry.Approval.PENDING
        or shift.ends_at <= timezone.now()
    ):
        raise PermissionDenied("Voor deze dienst loopt de urencontrole al. Wijzig de tijden via het urenoverzicht.")
    form = ShiftForm(request.POST or None, instance=shift)
    if request.user.role == User.Role.EMPLOYER:
        form.fields["placement"].queryset = _schedulable_placements(request.user.organization)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        if request.user.role == User.Role.EMPLOYER and updated.placement.organization_id != request.user.organization_id:
            raise PermissionDenied
        updated.save()
        entry = ensure_time_entry(updated)
        entry.actual_start = updated.starts_at
        entry.actual_end = updated.ends_at
        entry.break_minutes = updated.break_minutes
        entry.save(update_fields=["actual_start", "actual_end", "break_minutes", "total_hours", "updated_at"])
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
        if document.category == Document.Category.INVOICE:
            notify_invoice_ready(
                document=document,
                documents_url=request.build_absolute_uri(reverse("employer_documents")),
            )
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
        "pending_hours": TimeEntry.objects.filter(
            shift__placement__organization=org,
            employer_approval__in=[TimeEntry.Approval.PENDING, TimeEntry.Approval.DISPUTED],
        ).count(),
        "disputed_hours": TimeEntry.objects.filter(
            shift__placement__organization=org,
            employee_approval=TimeEntry.Approval.DISPUTED,
        ).count(),
        "upcoming_shifts": _planning_queryset(request.user).filter(starts_at__gte=timezone.now())[:8],
        "notifications": request.user.notifications.filter(read_at__isnull=True)[:8],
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
    form = ShiftForm(request.POST or None, allow_recurrence=True)
    form.fields["placement"].queryset = _schedulable_placements(request.user.organization)
    if request.method == "POST" and form.is_valid():
        placement = form.cleaned_data["placement"]
        if placement.organization_id != request.user.organization_id:
            raise PermissionDenied
        try:
            shifts, skipped = create_shifts_from_form(form=form, created_by=request.user)
        except ValidationError as exc:
            form.add_error(None, exc.messages[0])
        else:
            for shift in shifts:
                audit(request, "shift.created", shift, {"recurring_batch": len(shifts) > 1})
            notify_new_shifts(
                shifts=shifts,
                schedule_url=request.build_absolute_uri(reverse("employee_schedule")),
            )
            message = f"{len(shifts)} dienst{'en' if len(shifts) != 1 else ''} toegevoegd aan de planning."
            if skipped:
                message += f" {skipped} bestaande of overlappende dienst{'en' if skipped != 1 else ''} overgeslagen."
            messages.success(request, message)
            return redirect("employer_planning")
    leave = LeaveRequest.objects.select_related("employee__user").filter(
        employee__placements__organization=request.user.organization,
        employee__placements__status__in=[Placement.Status.APPROVED, Placement.Status.ACTIVE],
        status=LeaveRequest.Status.APPROVED,
    ).distinct()
    context = {"form": form}
    context.update(_week_context(request, _planning_queryset(request.user), leave))
    return render(request, "employer_portal/planning.html", context)


@role_required(User.Role.EMPLOYER)
def employer_hours(request):
    shifts = list(
        _planning_queryset(request.user)
        .filter(ends_at__lte=timezone.now())
        .select_related("placement__employee__user")
        .order_by("-starts_at")
    )
    for shift in shifts:
        ensure_time_entry(shift)
    return render(request, "employer_portal/hours.html", {"shifts": shifts})


@role_required(User.Role.EMPLOYER)
def employer_approve_shift(request, pk):
    shift = get_object_or_404(Shift.objects.select_related("placement__organization"), pk=pk, placement__organization=request.user.organization)
    entry = TimeEntry.objects.filter(shift=shift).first()
    if entry and entry.locked_at:
        raise PermissionDenied("Deze uren zijn al geëxporteerd.")
    if entry and entry.employer_approval == TimeEntry.Approval.APPROVED and entry.employee_approval != TimeEntry.Approval.DISPUTED:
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
    return render(
        request,
        "shared/form_page.html",
        {
            "form": form,
            "title": f"Werkelijke uren – {shift.placement.employee.user.display_name}",
            "back_url": reverse("employer_hours"),
            "dispute_reason": entry.employee_dispute_reason if entry else "",
            "form_help": "Klik in het tijdveld om een uur en minuut te kiezen. Controleer ook de pauze.",
        },
    )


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
        ensure_absence_follow_up(report=report, created_by=request.user)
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
    context = {
        "profile": profile,
        "next_shift": _planning_queryset(request.user).filter(starts_at__gte=timezone.now()).first(),
        "pending_entries": entries,
        "active_placement": profile.placements.filter(
            status__in=[Placement.Status.APPROVED, Placement.Status.ACTIVE]
        ).select_related("organization").first(),
        "notifications": request.user.notifications.filter(read_at__isnull=True)[:8],
    }
    return render(request, "employee_portal/dashboard.html", context)


@role_required(User.Role.EMPLOYEE)
def employee_profile(request):
    profile = get_object_or_404(EmployeeProfile.objects.select_related("user"), user=request.user)
    original_email = request.user.email
    form = EmployeeSelfServiceForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(
            request,
            "employee.profile.updated",
            profile,
            {"email_changed": original_email.lower() != profile.user.email.lower()},
        )
        messages.success(request, "Uw profielgegevens zijn opgeslagen.")
        return redirect("employee_profile")
    return render(request, "employee_portal/profile.html", {"profile": profile, "form": form})


@role_required(User.Role.EMPLOYEE)
def employee_schedule(request):
    profile = get_object_or_404(EmployeeProfile, user=request.user)
    leave = profile.leave_requests.filter(status=LeaveRequest.Status.APPROVED)
    context = _week_context(request, _planning_queryset(request.user), leave)
    return render(request, "employee_portal/schedule.html", context)


@role_required(User.Role.EMPLOYEE)
def employee_hours(request):
    past_shifts = Shift.objects.filter(
        placement__employee__user=request.user,
        ends_at__lte=timezone.now(),
    )
    for shift in past_shifts:
        ensure_time_entry(shift)
    entries = TimeEntry.objects.select_related("shift__placement__organization").filter(
        shift__placement__employee__user=request.user,
        shift__ends_at__lte=timezone.now(),
    )
    return render(request, "employee_portal/hours.html", {"entries": entries})


@require_POST
@role_required(User.Role.EMPLOYEE)
def employee_time_action(request, pk, action):
    entry = get_object_or_404(TimeEntry, pk=pk, shift__placement__employee__user=request.user)
    if entry.locked_at:
        raise PermissionDenied("Deze uren zijn al verwerkt.")
    if entry.shift.ends_at > timezone.now():
        raise PermissionDenied("Uren kunnen pas na de dienst worden beoordeeld.")
    if action == "approve":
        if entry.employer_approval != TimeEntry.Approval.APPROVED:
            raise PermissionDenied("De werkgever moet de uren eerst goedkeuren.")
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
        entry.employer_approval = TimeEntry.Approval.DISPUTED
        entry.employer_approved_by = None
        entry.employer_approved_at = None
        entry.employee_approved_at = None
        entry.employee_dispute_reason = reason[:300]
        label = "Uren betwist. De werkgever heeft een melding ontvangen en moet de tijden opnieuw controleren."
    else:
        raise Http404
    entry.save()
    audit(request, f"time_entry.employee_{action}", entry, {"reason": entry.employee_dispute_reason} if action == "dispute" else None)
    if action == "dispute":
        notify_hours_disputed(
            entry=entry,
            hours_url=reverse("employer_approve_shift", args=[entry.shift_id]),
        )
    messages.success(request, label)
    return redirect("employee_hours")


@login_required
def notification_open(request, pk):
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at", "updated_at"])
    target = notification.link if notification.link.startswith("/") else reverse("dashboard")
    return redirect(target)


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
def employee_leave(request):
    profile = get_object_or_404(EmployeeProfile, user=request.user)
    form = LeaveRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.employee = profile
        overlaps = profile.leave_requests.exclude(status__in=[LeaveRequest.Status.REJECTED, LeaveRequest.Status.CANCELLED]).filter(
            start_date__lte=item.end_date,
            end_date__gte=item.start_date,
        )
        if overlaps.exists():
            form.add_error(None, "Er bestaat al een aanvraag die geheel of gedeeltelijk over deze periode loopt.")
        else:
            item.save()
            audit(request, "leave.requested", item)
            messages.success(request, "Uw verlofaanvraag is ingediend.")
            return redirect("employee_leave")
    return render(request, "employee_portal/leave.html", {"form": form, "leave_requests": profile.leave_requests.select_related("reviewed_by")})


@require_POST
@role_required(User.Role.EMPLOYEE)
def employee_leave_cancel(request, pk):
    item = get_object_or_404(LeaveRequest, pk=pk, employee__user=request.user, status=LeaveRequest.Status.PENDING)
    item.status = LeaveRequest.Status.CANCELLED
    item.save(update_fields=["status", "updated_at"])
    audit(request, "leave.cancelled", item)
    messages.success(request, "Uw aanvraag is ingetrokken.")
    return redirect("employee_leave")


@role_required(User.Role.EMPLOYEE)
def employee_documents(request):
    profile = get_object_or_404(EmployeeProfile, user=request.user)
    form = EmployeeDocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        document = form.save(commit=False)
        document.category = Document.Category.EMPLOYEE_UPLOAD
        document.visibility = Document.Visibility.STAFF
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
