import re
import shutil
import tempfile
from datetime import datetime, time, timedelta
from decimal import Decimal

import pyotp
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    ActionItem,
    AbsenceReport,
    AccountInvitation,
    Document,
    EmployeeProfile,
    LeaveRequest,
    Notification,
    Organization,
    Placement,
    Shift,
    StaffRequest,
    TimeEntry,
    TwoFactorDevice,
    User,
)
from .security import encrypt_secret, verify_totp
from .services import create_payroll_export, ensure_placement_checkins


def at(day, hour):
    return timezone.make_aware(datetime.combine(day, time(hour)))


@override_settings(
    ENFORCE_2FA=False,
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class PortalWorkflowTests(TestCase):
    password = "Test-Human-2026!"

    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix="hp-tests-")
        self.media_override = override_settings(MEDIA_ROOT=self.media_root)
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, True)

        self.org_a = Organization.objects.create(
            name="Productie A",
            customer_code="A001",
            contact_name="A Contact",
            contact_email="a@example.nl",
            status=Organization.Status.ACTIVE,
        )
        self.org_b = Organization.objects.create(
            name="Productie B",
            customer_code="B001",
            contact_name="B Contact",
            contact_email="b@example.nl",
            status=Organization.Status.ACTIVE,
        )
        self.admin = User.objects.create_user(
            username="admin@example.nl", email="admin@example.nl", password=self.password, role=User.Role.ADMIN
        )
        self.intercedent = User.objects.create_user(
            username="intercedent@example.nl",
            email="intercedent@example.nl",
            password=self.password,
            role=User.Role.INTERCEDENT,
        )
        self.employer_a = User.objects.create_user(
            username="a@example.nl", email="a@example.nl", password=self.password, role=User.Role.EMPLOYER, organization=self.org_a
        )
        self.employer_b = User.objects.create_user(
            username="b@example.nl", email="b@example.nl", password=self.password, role=User.Role.EMPLOYER, organization=self.org_b
        )
        self.employee_user = User.objects.create_user(
            username="worker@example.nl", email="worker@example.nl", password=self.password, role=User.Role.EMPLOYEE
        )
        self.employee = EmployeeProfile.objects.create(
            user=self.employee_user,
            payroll_employee_number="HP-T001",
            status=EmployeeProfile.Status.PLACED,
            compliance_checked=True,
        )
        self.placement = Placement.objects.create(
            employee=self.employee,
            organization=self.org_a,
            job_title="Productiemedewerker",
            work_location="Hoofddorp",
            start_date=timezone.localdate() - timedelta(days=20),
            hourly_wage=Decimal("15.00"),
            billing_multiplier=Decimal("2.30"),
            status=Placement.Status.ACTIVE,
        )
        day = timezone.localdate() - timedelta(days=1)
        self.shift = Shift.objects.create(
            placement=self.placement,
            starts_at=at(day, 8),
            ends_at=at(day, 16),
            break_minutes=30,
            created_by=self.employer_a,
        )

    def test_billing_rate_uses_multiplier_2_3(self):
        self.assertEqual(self.placement.billing_rate, Decimal("34.50"))

    def test_employer_cannot_view_other_organization_worker(self):
        self.client.force_login(self.employer_b)
        response = self.client.get(reverse("employer_worker_detail", args=[self.placement.pk]))
        self.assertEqual(response.status_code, 404)

    def test_employer_approval_then_employee_approval(self):
        self.client.force_login(self.employer_a)
        response = self.client.post(
            reverse("employer_approve_shift", args=[self.shift.pk]),
            {
                "actual_start": timezone.localtime(self.shift.starts_at).strftime("%Y-%m-%dT%H:%M"),
                "actual_end": timezone.localtime(self.shift.ends_at).strftime("%Y-%m-%dT%H:%M"),
                "break_minutes": 30,
            },
        )
        self.assertRedirects(response, reverse("employer_hours"))
        entry = TimeEntry.objects.get(shift=self.shift)
        self.assertEqual(entry.employer_approval, TimeEntry.Approval.APPROVED)
        self.assertEqual(entry.employee_approval, TimeEntry.Approval.PENDING)

        self.client.force_login(self.employee_user)
        response = self.client.post(reverse("employee_time_action", args=[entry.pk, "approve"]))
        self.assertRedirects(response, reverse("employee_hours"))
        entry.refresh_from_db()
        self.assertTrue(entry.ready_for_export)
        self.assertEqual(entry.total_hours, Decimal("7.50"))

    def test_employee_cannot_approve_before_employer(self):
        entry = TimeEntry.objects.create(
            shift=self.shift,
            actual_start=self.shift.starts_at,
            actual_end=self.shift.ends_at,
            break_minutes=30,
        )
        self.client.force_login(self.employee_user)
        response = self.client.post(reverse("employee_time_action", args=[entry.pk, "approve"]))
        self.assertEqual(response.status_code, 403)

    def test_payroll_export_contains_only_dual_approved_and_locks(self):
        entry = TimeEntry.objects.create(
            shift=self.shift,
            actual_start=self.shift.starts_at,
            actual_end=self.shift.ends_at,
            break_minutes=30,
            employer_approval=TimeEntry.Approval.APPROVED,
            employee_approval=TimeEntry.Approval.APPROVED,
        )
        export = create_payroll_export(
            period_start=self.shift.starts_at.date(),
            period_end=self.shift.starts_at.date(),
            created_by=self.admin,
        )
        entry.refresh_from_db()
        self.assertEqual(export.item_count, 1)
        self.assertEqual(export.total_hours, Decimal("7.50"))
        self.assertIsNotNone(entry.locked_at)
        self.assertTrue(export.csv_file.name.endswith(".csv"))
        self.assertTrue(export.xlsx_file.name.endswith(".xlsx"))
        with export.csv_file.open("rb") as output:
            text = output.read().decode("utf-8-sig")
        self.assertIn("HP-T001", text)
        self.assertIn("2.30", text)

    def test_document_access_is_role_scoped(self):
        document = Document.objects.create(
            title="Werkcontract",
            category=Document.Category.WORK_CONTRACT,
            visibility=Document.Visibility.BOTH,
            employee=self.employee,
            organization=self.org_a,
            placement=self.placement,
            file=SimpleUploadedFile("contract.pdf", b"%PDF-1.4 test", content_type="application/pdf"),
            sha256="0" * 64,
            uploaded_by=self.admin,
        )
        self.client.force_login(self.employer_b)
        self.assertEqual(self.client.get(reverse("document_download", args=[document.pk])).status_code, 403)
        self.client.force_login(self.employer_a)
        self.assertEqual(self.client.get(reverse("document_download", args=[document.pk])).status_code, 200)
        self.client.force_login(self.employee_user)
        self.assertEqual(self.client.get(reverse("document_download", args=[document.pk])).status_code, 200)

    def test_confidential_candidate_document_is_staff_only(self):
        document = Document.objects.create(
            title="W-document voorzijde",
            category=Document.Category.W_DOCUMENT_FRONT,
            visibility=Document.Visibility.STAFF,
            employee=self.employee,
            file=SimpleUploadedFile("w-document.pdf", b"%PDF-1.4 test", content_type="application/pdf"),
            sha256="1" * 64,
            uploaded_by=self.intercedent,
        )
        self.client.force_login(self.intercedent)
        self.assertEqual(self.client.get(reverse("document_download", args=[document.pk])).status_code, 200)
        self.client.force_login(self.employer_a)
        self.assertEqual(self.client.get(reverse("document_download", args=[document.pk])).status_code, 403)
        self.client.force_login(self.employee_user)
        self.assertEqual(self.client.get(reverse("document_download", args=[document.pk])).status_code, 403)

    def test_sensitive_candidate_fields_are_encrypted_and_masked(self):
        self.employee.document_full_name = "Samira Voorbeeld"
        self.employee.set_bsn("111222333")
        self.employee.set_iban("NL91ABNA0417164300")
        self.employee.save()
        self.assertNotIn("111222333", self.employee.bsn_encrypted)
        self.assertNotIn("NL91ABNA0417164300", self.employee.iban_encrypted)
        self.assertEqual(self.employee.masked_bsn, "*****2333")
        self.assertEqual(self.employee.masked_iban, "**** 4300")

        self.client.force_login(self.intercedent)
        response = self.client.get(reverse("intercedent_candidate_detail", args=[self.employee.pk]))
        self.assertContains(response, "*****2333")
        self.assertContains(response, "**** 4300")
        self.assertNotContains(response, "111222333")
        self.client.force_login(self.employer_a)
        self.assertEqual(
            self.client.get(reverse("intercedent_candidate_detail", args=[self.employee.pk])).status_code,
            403,
        )
    def test_availability_for_same_date_is_updated(self):
        day = timezone.localdate() + timedelta(days=5)
        self.client.force_login(self.employee_user)
        url = reverse("employee_availability")
        self.client.post(url, {"date": day, "available": "on", "note": "Dag"})
        self.client.post(url, {"date": day, "note": "Niet beschikbaar"})
        item = self.employee.availability.get(date=day)
        self.assertFalse(item.available)
        self.assertEqual(item.note, "Niet beschikbaar")
        self.assertEqual(self.employee.availability.filter(date=day).count(), 1)

    def test_admin_can_block_account_but_not_self(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("account_toggle_active", args=[self.employer_a.pk]))
        self.employer_a.refresh_from_db()
        self.assertFalse(self.employer_a.is_active)
        response = self.client.post(reverse("account_toggle_active", args=[self.admin.pk]))
        self.assertEqual(response.status_code, 403)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_sends_one_time_link(self):
        response = self.client.post(reverse("password_reset"), {"email": self.employee_user.email})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("wachtwoord-herstellen", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].from_email, "Human Potentials <accounts@humanpotentials.nl>")

    def test_employee_can_view_and_update_own_profile(self):
        self.client.force_login(self.employee_user)
        response = self.client.post(
            reverse("employee_profile"),
            {
                "first_name": "Robin",
                "last_name": "Werknemer",
                "email": self.employee_user.email,
                "phone": "0612345678",
                "address": "Werkstraat 1",
                "postal_code": "2132AA",
                "city": "Hoofddorp",
                "transport": EmployeeProfile.Transport.BIKE,
                "travel_radius_minutes": 45,
                "reachability": "Overdag bereikbaar",
                "desired_sector": "Productie",
                "availability_notes": "Maandag tot vrijdag",
                "current_password": "",
            },
        )
        self.assertRedirects(response, reverse("employee_profile"))
        self.employee.refresh_from_db()
        self.employee_user.refresh_from_db()
        self.assertEqual(self.employee.city, "Hoofddorp")
        self.assertEqual(self.employee_user.phone, "0612345678")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_new_shift_creates_employee_notification_and_email(self):
        mail.outbox.clear()
        work_day = timezone.localdate() + timedelta(days=7)
        self.client.force_login(self.employer_a)
        response = self.client.post(
            reverse("employer_planning"),
            {
                "placement": self.placement.pk,
                "starts_at": timezone.localtime(at(work_day, 8)).strftime("%Y-%m-%dT%H:%M"),
                "ends_at": timezone.localtime(at(work_day, 16)).strftime("%Y-%m-%dT%H:%M"),
                "break_minutes": 30,
                "notes": "Nieuwe dienst",
            },
        )
        self.assertRedirects(response, reverse("employer_planning"))
        notification = Notification.objects.get(recipient=self.employee_user, kind=Notification.Kind.SHIFT_CREATED)
        self.assertIsNotNone(notification.emailed_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("nieuwe dienst", mail.outbox[0].subject.lower())
        self.client.force_login(self.employee_user)
        self.assertContains(self.client.get(reverse("employee_dashboard")), "Nieuwe dienst ingepland")

    def test_employee_can_dispute_before_employer_and_employer_can_correct(self):
        entry = TimeEntry.objects.create(
            shift=self.shift,
            actual_start=self.shift.starts_at,
            actual_end=self.shift.ends_at,
            break_minutes=30,
        )
        self.client.force_login(self.employee_user)
        response = self.client.post(
            reverse("employee_time_action", args=[entry.pk, "dispute"]),
            {"reason": "De eindtijd was 15:30"},
        )
        self.assertRedirects(response, reverse("employee_hours"))
        entry.refresh_from_db()
        self.assertEqual(entry.employer_approval, TimeEntry.Approval.DISPUTED)
        self.assertTrue(Notification.objects.filter(recipient=self.employer_a, kind=Notification.Kind.HOURS_DISPUTED).exists())

        self.client.force_login(self.employer_a)
        page = self.client.get(reverse("employer_hours"))
        self.assertContains(page, "De eindtijd was 15:30")
        response = self.client.post(
            reverse("employer_approve_shift", args=[self.shift.pk]),
            {
                "actual_start": timezone.localtime(self.shift.starts_at).strftime("%Y-%m-%dT%H:%M"),
                "actual_end": timezone.localtime(self.shift.ends_at - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M"),
                "break_minutes": 30,
            },
        )
        self.assertRedirects(response, reverse("employer_hours"))
        entry.refresh_from_db()
        self.assertEqual(entry.employer_approval, TimeEntry.Approval.APPROVED)
        self.assertEqual(entry.employee_approval, TimeEntry.Approval.PENDING)
        self.assertEqual(entry.employee_dispute_reason, "")

    def test_absence_uses_duration_and_creates_follow_up(self):
        self.client.force_login(self.employer_a)
        response = self.client.post(
            reverse("employer_absence"),
            {
                "placement": self.placement.pk,
                "first_day": timezone.localdate().isoformat(),
                "expected_duration_days": 7,
                "operational_note": "Niet inzetbaar",
            },
        )
        self.assertRedirects(response, reverse("employer_absence"))
        report = AbsenceReport.objects.get(employee=self.employee)
        self.assertEqual(report.expected_duration_days, 7)
        self.assertEqual(report.expected_return_date, report.first_day + timedelta(days=6))
        self.assertTrue(
            ActionItem.objects.filter(
                absence_report=report,
                kind=ActionItem.Kind.ABSENCE_FOLLOW_UP,
            ).exists()
        )

    def test_signed_placement_creates_automatic_guidance_schedule(self):
        self.placement.contract_status = Placement.ContractStatus.SIGNED
        self.placement.save(update_fields=["contract_status", "updated_at"])
        created = ensure_placement_checkins(placement=self.placement, created_by=self.admin)
        kinds = {item.kind for item in created}
        self.assertIn(ActionItem.Kind.START_CHECK, kinds)
        self.assertIn(ActionItem.Kind.FIRST_WEEK_CHECK, kinds)
        self.assertIn(ActionItem.Kind.THIRTY_DAY_CHECK, kinds)
        self.assertTrue(all(item.auto_generated for item in created))

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_admin_invoice_upload_notifies_employer(self):
        mail.outbox.clear()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("admin_documents"),
            {
                "title": "Factuur juli",
                "category": Document.Category.INVOICE,
                "visibility": Document.Visibility.EMPLOYER,
                "employee": "",
                "organization": self.org_a.pk,
                "placement": "",
                "expires_at": "",
                "file": SimpleUploadedFile("factuur.pdf", b"%PDF-1.4 invoice", content_type="application/pdf"),
            },
        )
        self.assertRedirects(response, reverse("admin_documents"))
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.employer_a,
                kind=Notification.Kind.INVOICE_READY,
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 1)

    def test_admin_can_hard_delete_unused_account(self):
        unused = User.objects.create_user(
            username="unused@example.nl",
            email="unused@example.nl",
            password=self.password,
            role=User.Role.EMPLOYEE,
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("account_delete", args=[unused.pk]),
            {"confirmation": unused.email},
        )
        self.assertRedirects(response, reverse("invitations"))
        self.assertFalse(User.objects.filter(pk=unused.pk).exists())

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="Human Potentials <welkom@example.nl>",
    )
    def test_admin_account_creation_sends_code_and_invitee_can_activate(self):
        mail.outbox.clear()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("invitations"),
            {
                "email": "nieuwe.werknemer@example.nl",
                "first_name": "Nieuwe",
                "last_name": "Werknemer",
                "role": User.Role.EMPLOYEE,
                "organization": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("activeer uw account", mail.outbox[0].subject.lower())

        invitation = AccountInvitation.objects.get(email="nieuwe.werknemer@example.nl")
        self.assertIsNotNone(invitation.email_sent_at)
        code_match = re.search(r"\b([A-Z2-9]{5}-[A-Z2-9]{5})\b", mail.outbox[0].body)
        link_match = re.search(r"http://testserver(/uitnodiging/[^\s]+/)", mail.outbox[0].body)
        self.assertIsNotNone(code_match)
        self.assertIsNotNone(link_match)
        self.assertNotIn(code_match.group(1).replace("-", ""), invitation.activation_code_hash)

        self.client.logout()
        activation_response = self.client.post(
            link_match.group(1),
            {
                "activation_code": code_match.group(1),
                "new_password1": "Welkom-Human-2026!",
                "new_password2": "Welkom-Human-2026!",
            },
        )
        self.assertRedirects(
            activation_response,
            reverse("dashboard"),
            fetch_redirect_response=False,
        )
        account = User.objects.get(username="nieuwe.werknemer@example.nl")
        self.assertEqual(account.role, User.Role.EMPLOYEE)
        self.assertTrue(hasattr(account, "employee_profile"))
        invitation.refresh_from_db()
        self.assertIsNotNone(invitation.accepted_at)

    def test_employer_can_create_recurring_services_on_selected_weekdays(self):
        first_monday = timezone.localdate() + timedelta(days=7 - timezone.localdate().weekday())
        starts_at = at(first_monday, 8)
        ends_at = at(first_monday, 16)
        self.client.force_login(self.employer_a)
        response = self.client.post(
            reverse("employer_planning"),
            {
                "placement": self.placement.pk,
                "starts_at": timezone.localtime(starts_at).strftime("%Y-%m-%dT%H:%M"),
                "ends_at": timezone.localtime(ends_at).strftime("%Y-%m-%dT%H:%M"),
                "break_minutes": 30,
                "notes": "Vaste ochtenddienst",
                "repeat_service": "on",
                "repeat_weekdays": ["0", "2", "4"],
                "repeat_until": (first_monday + timedelta(days=13)).isoformat(),
            },
        )
        self.assertRedirects(response, reverse("employer_planning"))
        recurring = Shift.objects.filter(
            placement=self.placement,
            created_by=self.employer_a,
            starts_at__date__gte=first_monday,
        ).order_by("starts_at")
        self.assertEqual(recurring.count(), 6)
        self.assertEqual(
            [timezone.localtime(item.starts_at).date().weekday() for item in recurring],
            [0, 2, 4, 0, 2, 4],
        )

    def test_admin_can_place_employee_with_client_and_fill_request(self):
        candidate_user = User.objects.create_user(
            username="plaatsing@example.nl",
            email="plaatsing@example.nl",
            password=self.password,
            first_name="Kandidaat",
            last_name="Plaatsing",
            role=User.Role.EMPLOYEE,
        )
        candidate = EmployeeProfile.objects.create(
            user=candidate_user,
            payroll_employee_number="HP-T002",
            status=EmployeeProfile.Status.AVAILABLE,
            compliance_checked=True,
            work_authorization_status="Arbeid toegestaan",
        )
        staff_request = StaffRequest.objects.create(
            organization=self.org_b,
            created_by=self.employer_b,
            job_title="Inpakmedewerker",
            sector="Productie",
            location="Hoofddorp",
            people_count=1,
            hours_per_week=Decimal("32.00"),
            start_date=timezone.localdate() + timedelta(days=7),
            shift_description="Dagdienst",
            status=StaffRequest.Status.OPEN,
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("placement_create_for_employee", args=[candidate.pk]),
            {
                "employee": candidate.pk,
                "organization": self.org_b.pk,
                "staff_request": staff_request.pk,
                "job_title": "Inpakmedewerker",
                "work_location": "Hoofddorp",
                "start_date": staff_request.start_date.isoformat(),
                "end_date": "",
                "hourly_wage": "15.00",
                "billing_multiplier": "2.30",
                "status": Placement.Status.ACTIVE,
                "contract_status": Placement.ContractStatus.SIGNED,
                "admin_notes": "Plaatsing gecontroleerd",
            },
        )
        self.assertRedirects(response, reverse("admin_requests"))
        placement = Placement.objects.get(employee=candidate, organization=self.org_b)
        self.assertEqual(placement.staff_request, staff_request)
        self.assertEqual(placement.status, Placement.Status.ACTIVE)
        candidate.refresh_from_db()
        staff_request.refresh_from_db()
        self.assertEqual(candidate.status, EmployeeProfile.Status.ACTIVE)
        self.assertEqual(staff_request.status, StaffRequest.Status.FILLED)

        self.client.force_login(self.employer_b)
        workers_page = self.client.get(reverse("employer_workers"))
        self.assertContains(workers_page, "Kandidaat Plaatsing")

    def test_authenticated_pages_have_private_cache_and_security_headers(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])

    def test_all_role_overview_pages_render(self):
        role_pages = [
            (
                self.admin,
                ["admin_dashboard", "admin_compliance", "organizations", "employees", "invitations", "admin_requests", "admin_planning", "admin_hours", "admin_documents", "payroll_exports", "audit_logs"],
            ),
            (
                self.intercedent,
                ["intercedent_dashboard", "intercedent_agenda", "intercedent_candidates", "intercedent_customers", "intercedent_vacancies", "intercedent_matching", "leave_requests_review"],
            ),
            (
                self.employer_a,
                ["employer_dashboard", "employer_requests", "employer_workers", "employer_planning", "employer_hours", "employer_absence", "employer_documents"],
            ),
            (
                self.employee_user,
                ["employee_dashboard", "employee_profile", "employee_schedule", "employee_leave", "employee_hours", "employee_availability", "employee_documents"],
            ),
        ]
        for account, pages in role_pages:
            self.client.force_login(account)
            for name in pages:
                with self.subTest(role=account.role, page=name):
                    self.assertEqual(self.client.get(reverse(name)).status_code, 200)

        self.client.force_login(self.intercedent)
        self.assertEqual(self.client.get(reverse("intercedent_candidate_detail", args=[self.employee.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("intercedent_customer_detail", args=[self.org_a.pk])).status_code, 200)

    def test_employee_leave_request_can_be_approved_by_intercedent(self):
        start = timezone.localdate() + timedelta(days=14)
        self.client.force_login(self.employee_user)
        response = self.client.post(
            reverse("employee_leave"),
            {
                "leave_type": LeaveRequest.LeaveType.VACATION,
                "start_date": start.isoformat(),
                "end_date": (start + timedelta(days=2)).isoformat(),
                "employee_note": "Familiebezoek",
            },
        )
        self.assertRedirects(response, reverse("employee_leave"))
        item = LeaveRequest.objects.get(employee=self.employee)
        self.assertEqual(item.status, LeaveRequest.Status.PENDING)

        self.client.force_login(self.intercedent)
        response = self.client.post(
            reverse("leave_request_decision", args=[item.pk]),
            {"decision": LeaveRequest.Status.APPROVED, "decision_note": "Planning afgestemd"},
        )
        self.assertRedirects(response, reverse("leave_requests_review"))
        item.refresh_from_db()
        self.assertEqual(item.status, LeaveRequest.Status.APPROVED)
        self.assertEqual(item.reviewed_by, self.intercedent)

    def test_language_switch_is_limited_to_employee_portal(self):
        self.client.post(reverse("set_language"), {"language": "so", "next": "/"})
        self.client.force_login(self.employer_a)
        page = self.client.get(reverse("employer_dashboard"))
        self.assertContains(page, '<html lang="nl" dir="ltr">', html=False)
        self.assertNotContains(page, "data-language-switch")
        self.client.force_login(self.employee_user)
        page = self.client.get(reverse("employee_dashboard"))
        self.assertContains(page, '<html lang="so" dir="ltr">', html=False)
        self.assertContains(page, "data-language-switch")

    def test_all_requested_languages_can_be_selected(self):
        expected = {
            "nl": "Goede mensen vinden is één ding. Zorgen dat het blijft werken, doen wij.",
            "en": "Finding good people is one thing. We help make the placement last.",
            "ar": "العثور على أشخاص جيدين خطوة أولى. ونحن نعمل على استمرار نجاح التوظيف.",
            "uk": "Знайти хороших людей — це перший крок. Ми допомагаємо, щоб співпраця тривала.",
            "so": "Helidda dad wanaagsan waa tallaabada koowaad. Annagu waxaan ka shaqaynaa in shaqaalaysiintu sii guulaysato.",
            "fa": "پیدا کردن نیروی خوب قدم اول است. ما کمک می‌کنیم همکاری پایدار بماند.",
        }
        for language, phrase in expected.items():
            with self.subTest(language=language):
                response = self.client.post(reverse("set_language"), {"language": language, "next": "/"})
                self.assertRedirects(response, "/")
                self.assertEqual(response.cookies["django_language"].value, language)
                page = self.client.get(reverse("home"))
                self.assertContains(page, phrase)
                direction = "rtl" if language in {"ar", "fa"} else "ltr"
                self.assertContains(page, f'<html lang="{language}" dir="{direction}">', html=False)

    def test_public_website_pages_render_and_link_to_portal(self):
        pages = [
            ("home", "Goede mensen vinden is één ding."),
            ("public_employers", "bruto uurloon × 2,3"),
            ("public_workers", "Werk dat past bij wat jij kunt"),
            ("public_apply", "Beschikbaar vervoersmiddel"),
            ("public_about", "Voormalig woonbegeleider bij het COA"),
            ("public_contact", "contact@humanpotentials.nl"),
        ]
        for name, phrase in pages:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, phrase)
                self.assertContains(response, reverse("login"))
                self.assertNotContains(response, "Hoofddorp")
                self.assertNotContains(response, "productiebedrijven")

        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("public_employers")})
        response = self.client.get(reverse("public_employers"))
        self.assertContains(response, "Human Potentials helps employers across sectors with staffing")
        self.assertContains(response, '<option>Retail</option>', html=True)
        self.assertNotContains(response, "Hoofddorp")

    def test_jobseeker_public_page_is_translated_to_somali_and_farsi(self):
        expected = {
            "so": ["Shaqo ku habboon kartidaada", "Gaadiidka aad haysato", "Gal xariirka shaqaalaha"],
            "fa": ["کاری متناسب با توانایی", "وسیله رفت‌وآمد", "ورود به پرتال کارمند"],
        }
        for language, phrases in expected.items():
            with self.subTest(language=language):
                self.client.post(
                    reverse("set_language"),
                    {"language": language, "next": reverse("public_workers")},
                )
                workers_page = self.client.get(reverse("public_workers"))
                apply_page = self.client.get(reverse("public_apply"))
                self.assertContains(workers_page, phrases[0])
                self.assertContains(apply_page, phrases[1])
                self.assertContains(workers_page, phrases[2])

    def test_language_choice_is_saved_on_the_account(self):
        self.client.force_login(self.employee_user)
        response = self.client.post(reverse("set_language"), {"language": "so", "next": reverse("employee_dashboard")})
        self.assertRedirects(response, reverse("employee_dashboard"))
        self.employee_user.refresh_from_db()
        self.assertEqual(self.employee_user.preferred_language, "so")
        page = self.client.get(reverse("employee_dashboard"))
        self.assertContains(page, "Jadwalkaaga, astaantaada, fasaxa, saacadaha iyo dukumentiyada")
        self.assertContains(page, '<html lang="so" dir="ltr">', html=False)

    def test_employee_weekdays_translate_in_every_language(self):
        expected = {
            "en": "Monday",
            "ar": "الاثنين",
            "uk": "Понеділок",
            "so": "Isniin",
            "fa": "دوشنبه",
        }
        self.client.force_login(self.employee_user)
        for language, monday in expected.items():
            with self.subTest(language=language):
                self.client.post(
                    reverse("set_language"),
                    {"language": language, "next": reverse("employee_schedule")},
                )
                page = self.client.get(reverse("employee_schedule"))
                self.assertContains(page, monday)

    def test_dynamic_employee_hours_are_fully_translated(self):
        TimeEntry.objects.create(
            shift=self.shift,
            actual_start=self.shift.starts_at,
            actual_end=self.shift.ends_at,
            break_minutes=30,
            employer_approval=TimeEntry.Approval.APPROVED,
            employee_approval=TimeEntry.Approval.PENDING,
        )
        self.client.force_login(self.employee_user)
        self.client.post(
            reverse("set_language"),
            {"language": "so", "next": reverse("employee_dashboard")},
        )
        page = self.client.get(reverse("employee_dashboard"))
        self.assertContains(page, "7.50")
        self.assertContains(page, "saacadood")
        self.assertContains(page, "Loo-shaqeeyuhu wuu ansixiyay")
        self.assertContains(page, 'aria-label="Xir liiska"', html=False)
        self.assertNotContains(page, "goedgekeurd door werkgever")


class TwoFactorSecurityTests(TestCase):
    def test_totp_cannot_be_replayed(self):
        user = User.objects.create_user(username="twofactor@example.nl", password="Test-Human-2026!", role=User.Role.ADMIN)
        secret = pyotp.random_base32()
        device = TwoFactorDevice.objects.create(user=user, encrypted_secret=encrypt_secret(secret), confirmed=True)
        code = pyotp.TOTP(secret).now()
        self.assertTrue(verify_totp(device, code))
        self.assertFalse(verify_totp(device, code))
