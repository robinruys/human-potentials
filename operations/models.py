from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Organization(TimeStampedModel):
    class Status(models.TextChoices):
        LEAD = "lead", "Lead"
        ACTIVE = "active", "Actief"
        PAUSED = "paused", "Gepauzeerd"
        CLOSED = "closed", "Gesloten"

    class ContractStatus(models.TextChoices):
        DRAFT = "draft", "Concept"
        SENT = "sent", "Verzonden"
        SIGNED = "signed", "Ondertekend"
        EXPIRED = "expired", "Verlopen"

    class CRMStage(models.TextChoices):
        LEAD = "lead", "Lead"
        CONTACTED = "contacted", "Eerste contact"
        QUALIFIED = "qualified", "Gekwalificeerd"
        PROPOSAL = "proposal", "Voorstel uitgebracht"
        CUSTOMER = "customer", "Klant"
        DORMANT = "dormant", "Slapend"

    name = models.CharField(max_length=180)
    customer_code = models.CharField(max_length=40, unique=True)
    kvk_number = models.CharField(max_length=20, blank=True)
    contact_name = models.CharField(max_length=160)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(max_length=220, blank=True)
    postal_code = models.CharField(max_length=12, blank=True)
    city = models.CharField(max_length=100, default="Hoofddorp")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.LEAD)
    contract_status = models.CharField(max_length=20, choices=ContractStatus.choices, default=ContractStatus.DRAFT)
    default_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("2.30"), validators=[MinValueValidator(Decimal("1.00")), MaxValueValidator(Decimal("9.99"))])
    payroll_customer_code = models.CharField(max_length=50, blank=True)
    crm_stage = models.CharField(max_length=20, choices=CRMStage.choices, default=CRMStage.LEAD, db_index=True)
    sectors = models.CharField(max_length=300, blank=True, help_text="Kommaggescheiden sectoren, bijvoorbeeld productie, logistiek.")
    assigned_intercedent = models.ForeignKey(
        "User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_organizations",
        limit_choices_to={"role": "intercedent"},
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        INTERCEDENT = "intercedent", "Intercedent"
        EMPLOYER = "employer", "Werkgever"
        EMPLOYEE = "employee", "Werknemer"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.EMPLOYEE, db_index=True)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="users")
    phone = models.CharField(max_length=30, blank=True)
    preferred_language = models.CharField(max_length=10, default="nl")
    must_change_password = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(role="employer", organization__isnull=False)
                    | models.Q(role__in=["admin", "intercedent", "employee"], organization__isnull=True)
                ),
                name="user_role_organization_consistent",
            )
        ]

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    @property
    def is_internal_staff(self):
        return self.is_superuser or self.role in {self.Role.ADMIN, self.Role.INTERCEDENT}


class OrganizationContact(TimeStampedModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="contacts")
    full_name = models.CharField(max_length=180)
    job_title = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    is_primary = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_primary", "full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.organization.name})"


class OrganizationBranch(TimeStampedModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="branches")
    name = models.CharField(max_length=160)
    address = models.CharField(max_length=220)
    postal_code = models.CharField(max_length=12, blank=True)
    city = models.CharField(max_length=100)
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["organization__name", "name"]

    def __str__(self):
        return f"{self.name} · {self.city}"


class TwoFactorDevice(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="two_factor_device")
    encrypted_secret = models.TextField()
    confirmed = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_used_step = models.BigIntegerField(default=0)


class RecoveryCode(TimeStampedModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="recovery_codes")
    code_hash = models.CharField(max_length=255)
    used_at = models.DateTimeField(null=True, blank=True)


class AccountInvitation(TimeStampedModel):
    email = models.EmailField()
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    role = models.CharField(max_length=20, choices=User.Role.choices)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True, related_name="invitations")
    token_hash = models.CharField(max_length=64, unique=True)
    activation_code_hash = models.CharField(max_length=255, blank=True)
    invited_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="sent_invitations")
    expires_at = models.DateTimeField()
    email_sent_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_valid(self):
        return bool(
            not self.accepted_at
            and self.activation_code_hash
            and self.email_sent_at
            and self.expires_at > timezone.now()
        )


class EmployeeProfile(TimeStampedModel):
    class Transport(models.TextChoices):
        CAR = "car", "Auto"
        FATBIKE = "fatbike", "Fatbike"
        BIKE = "bike", "Fiets"
        PUBLIC = "public", "Openbaar vervoer"
        NONE = "none", "Geen eigen vervoer"

    class Status(models.TextChoices):
        NEW = "new", "Nieuw"
        INTAKE = "intake", "Intake"
        DOCUMENTS_COMPLETE = "documents_complete", "Documenten compleet"
        WORK_AUTHORIZED = "work_authorized", "Werkgerechtigd"
        AVAILABLE = "available", "Beschikbaar"
        PROPOSED = "proposed", "Voorgesteld"
        PLACED = "placed", "Geplaatst"
        ACTIVE = "active", "Actief"
        INACTIVE = "inactive", "Inactief"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="employee_profile")
    payroll_employee_number = models.CharField(max_length=50, unique=True)
    document_full_name = models.CharField(max_length=220, blank=True, help_text="Volledige naam exact zoals op het identiteitsdocument.")
    date_of_birth = models.DateField(null=True, blank=True)
    nationality = models.CharField(max_length=100, blank=True)
    bsn_encrypted = models.TextField(blank=True)
    bsn_last4 = models.CharField(max_length=4, blank=True)
    iban_encrypted = models.TextField(blank=True)
    iban_last4 = models.CharField(max_length=4, blank=True)
    asylum_application_date = models.DateField(null=True, blank=True)
    coa_location = models.CharField(max_length=180, blank=True)
    reachability = models.CharField(max_length=300, blank=True, help_text="Telefoon, voorkeurskanaal en praktische bereikbaarheid.")
    address = models.CharField(max_length=220, blank=True)
    postal_code = models.CharField(max_length=12, blank=True)
    city = models.CharField(max_length=100, default="Hoofddorp")
    transport = models.CharField(max_length=20, choices=Transport.choices, default=Transport.PUBLIC)
    travel_radius_minutes = models.PositiveSmallIntegerField(default=60, validators=[MaxValueValidator(180)])
    desired_sector = models.CharField(max_length=100, default="Productie")
    experience = models.TextField(blank=True)
    skills = models.TextField(blank=True)
    availability_notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW, db_index=True)
    compliance_checked = models.BooleanField(default=False)
    work_authorization_status = models.CharField(max_length=80, blank=True)
    work_authorization_expires_at = models.DateField(null=True, blank=True)
    work_authorization_checked_at = models.DateField(null=True, blank=True)
    privacy_notice_acknowledged_at = models.DateTimeField(null=True, blank=True)
    retention_review_at = models.DateField(null=True, blank=True, help_text="Datum waarop noodzaak en bewaartermijn opnieuw worden beoordeeld.")

    class Meta:
        ordering = ["user__last_name", "user__first_name"]

    def __str__(self):
        return f"{self.user.display_name} ({self.payroll_employee_number})"

    @property
    def masked_bsn(self):
        return f"*****{self.bsn_last4}" if self.bsn_last4 else "Niet vastgelegd"

    @property
    def masked_iban(self):
        return f"**** {self.iban_last4}" if self.iban_last4 else "Niet vastgelegd"

    def set_bsn(self, value):
        from .security import encrypt_secret

        normalized = "".join(ch for ch in (value or "") if ch.isdigit())
        self.bsn_encrypted = encrypt_secret(normalized) if normalized else ""
        self.bsn_last4 = normalized[-4:] if normalized else ""

    def set_iban(self, value):
        from .security import encrypt_secret

        normalized = "".join((value or "").split()).upper()
        self.iban_encrypted = encrypt_secret(normalized) if normalized else ""
        self.iban_last4 = normalized[-4:] if normalized else ""


class StaffRequest(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Concept"
        OPEN = "open", "Open"
        MATCHING = "matching", "Matching"
        FILLED = "filled", "Ingevuld"
        CANCELLED = "cancelled", "Geannuleerd"

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="staff_requests")
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="created_staff_requests")
    job_title = models.CharField(max_length=160)
    sector = models.CharField(max_length=100, default="Productie")
    location = models.CharField(max_length=220)
    people_count = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(50)])
    hours_per_week = models.DecimalField(max_digits=5, decimal_places=2, validators=[MinValueValidator(Decimal("1.00")), MaxValueValidator(Decimal("60.00"))])
    start_date = models.DateField()
    required_language = models.CharField(max_length=80, blank=True)
    shift_description = models.TextField()
    requirements = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.job_title} – {self.organization.name}"


class Placement(TimeStampedModel):
    class Status(models.TextChoices):
        PROPOSED = "proposed", "Voorgesteld"
        APPROVED = "approved", "Goedgekeurd"
        ACTIVE = "active", "Actief"
        ENDED = "ended", "Beëindigd"

    class ContractStatus(models.TextChoices):
        MISSING = "missing", "Ontbreekt"
        DRAFT = "draft", "Concept"
        SIGNING = "signing", "Ter ondertekening"
        SIGNED = "signed", "Ondertekend"

    employee = models.ForeignKey(EmployeeProfile, on_delete=models.PROTECT, related_name="placements")
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="placements")
    staff_request = models.ForeignKey(StaffRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name="placements")
    job_title = models.CharField(max_length=160)
    work_location = models.CharField(max_length=220)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    hourly_wage = models.DecimalField(max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("1.00"))])
    billing_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("2.30"))
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PROPOSED, db_index=True)
    contract_status = models.CharField(max_length=20, choices=ContractStatus.choices, default=ContractStatus.MISSING)
    admin_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-start_date"]

    @property
    def billing_rate(self):
        return (self.hourly_wage * self.billing_multiplier).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.employee.user.display_name} bij {self.organization.name}"


class Shift(TimeStampedModel):
    class Status(models.TextChoices):
        PLANNED = "planned", "Ingepland"
        WORKED = "worked", "Gewerkt"
        CANCELLED = "cancelled", "Geannuleerd"

    placement = models.ForeignKey(Placement, on_delete=models.CASCADE, related_name="shifts")
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField()
    break_minutes = models.PositiveSmallIntegerField(default=30, validators=[MaxValueValidator(240)])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="created_shifts")
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["starts_at"]
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="shift_ends_after_start")]

    @property
    def planned_hours(self):
        duration = Decimal(str((self.ends_at - self.starts_at).total_seconds() / 3600)) - Decimal(self.break_minutes) / Decimal(60)
        return max(duration.quantize(Decimal("0.01")), Decimal("0.00"))

    def __str__(self):
        return f"{self.placement.employee.user.display_name} – {self.starts_at:%d-%m-%Y %H:%M}"


class TimeEntry(TimeStampedModel):
    class Approval(models.TextChoices):
        PENDING = "pending", "Te beoordelen"
        APPROVED = "approved", "Goedgekeurd"
        DISPUTED = "disputed", "Betwist"

    shift = models.OneToOneField(Shift, on_delete=models.PROTECT, related_name="time_entry")
    actual_start = models.DateTimeField()
    actual_end = models.DateTimeField()
    break_minutes = models.PositiveSmallIntegerField(default=30, validators=[MaxValueValidator(240)])
    total_hours = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    employer_approval = models.CharField(max_length=20, choices=Approval.choices, default=Approval.PENDING, db_index=True)
    employee_approval = models.CharField(max_length=20, choices=Approval.choices, default=Approval.PENDING, db_index=True)
    employer_approved_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name="employer_approved_entries")
    employer_approved_at = models.DateTimeField(null=True, blank=True)
    employee_approved_at = models.DateTimeField(null=True, blank=True)
    employee_dispute_reason = models.CharField(max_length=300, blank=True)
    corrected_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name="corrected_entries")
    correction_reason = models.CharField(max_length=300, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-shift__starts_at"]
        constraints = [models.CheckConstraint(condition=models.Q(actual_end__gt=models.F("actual_start")), name="timeentry_end_after_start")]

    @property
    def ready_for_export(self):
        return self.employer_approval == self.Approval.APPROVED and self.employee_approval == self.Approval.APPROVED and not self.locked_at

    def calculate_hours(self):
        duration = Decimal(str((self.actual_end - self.actual_start).total_seconds() / 3600)) - Decimal(self.break_minutes) / Decimal(60)
        return max(duration.quantize(Decimal("0.01")), Decimal("0.00"))

    def save(self, *args, **kwargs):
        self.total_hours = self.calculate_hours()
        super().save(*args, **kwargs)


class AbsenceReport(TimeStampedModel):
    class Status(models.TextChoices):
        REPORTED = "reported", "Gemeld"
        RECOVERED = "recovered", "Hersteld"

    employee = models.ForeignKey(EmployeeProfile, on_delete=models.PROTECT, related_name="absence_reports")
    placement = models.ForeignKey(Placement, on_delete=models.PROTECT, related_name="absence_reports")
    reported_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="reported_absences")
    first_day = models.DateField()
    expected_duration_days = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
        help_text="Praktische inschatting in dagen; leg geen medische informatie vast.",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REPORTED)
    operational_note = models.CharField(max_length=300, blank=True, help_text="Leg geen medische details vast.")

    class Meta:
        ordering = ["-first_day"]

    @property
    def expected_return_date(self):
        if not self.expected_duration_days:
            return None
        return self.first_day + timedelta(days=self.expected_duration_days - 1)


class Availability(TimeStampedModel):
    employee = models.ForeignKey(EmployeeProfile, on_delete=models.CASCADE, related_name="availability")
    date = models.DateField(db_index=True)
    available = models.BooleanField(default=True)
    available_from = models.TimeField(null=True, blank=True)
    available_until = models.TimeField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["employee", "date"], name="unique_employee_availability_date")]


class LeaveRequest(TimeStampedModel):
    class LeaveType(models.TextChoices):
        VACATION = "vacation", "Verlof"
        UNAVAILABLE = "unavailable", "Niet beschikbaar"

    class Status(models.TextChoices):
        PENDING = "pending", "In behandeling"
        APPROVED = "approved", "Goedgekeurd"
        REJECTED = "rejected", "Afgewezen"
        CANCELLED = "cancelled", "Ingetrokken"

    employee = models.ForeignKey(EmployeeProfile, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.CharField(max_length=20, choices=LeaveType.choices, default=LeaveType.VACATION)
    start_date = models.DateField(db_index=True)
    end_date = models.DateField(db_index=True)
    employee_note = models.CharField(max_length=300, blank=True, help_text="Geen medische gegevens vastleggen.")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    reviewed_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name="reviewed_leave_requests")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-start_date", "-created_at"]
        constraints = [models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")), name="leave_end_on_or_after_start")]

    def __str__(self):
        return f"{self.employee.user.display_name}: {self.start_date}–{self.end_date}"


class CRMInteraction(TimeStampedModel):
    class Kind(models.TextChoices):
        CALL = "call", "Telefoongesprek"
        EMAIL = "email", "E-mail"
        MEETING = "meeting", "Afspraak"
        INTAKE = "intake", "Intake"
        EVALUATION = "evaluation", "Evaluatie"
        NOTE = "note", "Interne notitie"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True, related_name="interactions")
    employee = models.ForeignKey(EmployeeProfile, on_delete=models.CASCADE, null=True, blank=True, related_name="interactions")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    subject = models.CharField(max_length=180)
    notes = models.TextField(blank=True)
    follow_up_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="crm_interactions")

    class Meta:
        ordering = ["-occurred_at", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=False, employee__isnull=True)
                    | models.Q(organization__isnull=True, employee__isnull=False)
                ),
                name="crm_interaction_exactly_one_subject",
            )
        ]

    def __str__(self):
        subject = self.organization or self.employee
        return f"{self.get_kind_display()} · {subject}"


class ActionItem(TimeStampedModel):
    class Kind(models.TextChoices):
        START_CHECK = "start_check", "Startcheck"
        FIRST_WEEK_CHECK = "first_week_check", "Eerste-weekcheck"
        THIRTY_DAY_CHECK = "thirty_day_check", "30-dagencheck"
        ABSENCE_FOLLOW_UP = "absence_follow_up", "Verzuimopvolging"
        GUIDANCE = "guidance", "Begeleidingsmoment"
        CUSTOMER_FOLLOW_UP = "customer_follow_up", "Klantopvolging"
        OTHER = "other", "Overige actie"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        COMPLETED = "completed", "Afgerond"
        CANCELLED = "cancelled", "Geannuleerd"

    kind = models.CharField(max_length=30, choices=Kind.choices)
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    due_at = models.DateTimeField(db_index=True)
    assigned_to = models.ForeignKey(User, on_delete=models.PROTECT, related_name="assigned_action_items")
    employee = models.ForeignKey(EmployeeProfile, on_delete=models.CASCADE, null=True, blank=True, related_name="action_items")
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True, related_name="action_items")
    placement = models.ForeignKey(Placement, on_delete=models.CASCADE, null=True, blank=True, related_name="action_items")
    absence_report = models.ForeignKey(AbsenceReport, on_delete=models.CASCADE, null=True, blank=True, related_name="action_items")
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_action_items")
    auto_generated = models.BooleanField(default=False)
    dedupe_key = models.CharField(max_length=180, null=True, blank=True, unique=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completion_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["due_at", "created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(employee__isnull=False) | models.Q(organization__isnull=False),
                name="action_item_has_subject",
            )
        ]

    def __str__(self):
        return f"{self.title} - {self.due_at:%d-%m-%Y}"


class Notification(TimeStampedModel):
    class Kind(models.TextChoices):
        SHIFT_CREATED = "shift_created", "Nieuwe dienst"
        HOURS_DISPUTED = "hours_disputed", "Uren betwist"
        INVOICE_READY = "invoice_ready", "Factuur beschikbaar"
        GENERAL = "general", "Algemeen"

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=30, choices=Kind.choices, default=Kind.GENERAL, db_index=True)
    title = models.CharField(max_length=180)
    message = models.CharField(max_length=500)
    link = models.CharField(max_length=300, blank=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "read_at", "-created_at"])]

    @property
    def is_unread(self):
        return self.read_at is None


def document_upload_path(instance, filename):
    owner = instance.employee_id or instance.organization_id or "general"
    return f"documents/{instance.category}/{owner}/{timezone.now():%Y/%m}/{filename}"


class Document(TimeStampedModel):
    class Category(models.TextChoices):
        LOAN_AGREEMENT = "loan_agreement", "Inleenovereenkomst"
        WORK_CONTRACT = "work_contract", "Werkcontract"
        PAYSLIP = "payslip", "Loonstrook"
        ANNUAL_STATEMENT = "annual_statement", "Jaaropgave"
        WORK_AUTHORIZATION = "work_authorization", "Werkvergunning / TWV"
        W_DOCUMENT_FRONT = "w_document_front", "W-/verblijfsdocument voorzijde"
        W_DOCUMENT_BACK = "w_document_back", "W-/verblijfsdocument achterzijde"
        INVOICE = "invoice", "Factuur"
        EMPLOYEE_UPLOAD = "employee_upload", "Document werknemer"
        OTHER = "other", "Overig"

    class Visibility(models.TextChoices):
        ADMIN = "admin", "Alleen admin"
        STAFF = "staff", "Admin en intercedent"
        EMPLOYER = "employer", "Admin en werkgever"
        EMPLOYEE = "employee", "Admin en werknemer"
        BOTH = "both", "Admin, werkgever en werknemer"

    title = models.CharField(max_length=180)
    category = models.CharField(max_length=40, choices=Category.choices)
    visibility = models.CharField(max_length=20, choices=Visibility.choices, default=Visibility.ADMIN)
    employee = models.ForeignKey(EmployeeProfile, on_delete=models.CASCADE, null=True, blank=True, related_name="documents")
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True, related_name="documents")
    placement = models.ForeignKey(Placement, on_delete=models.CASCADE, null=True, blank=True, related_name="documents")
    file = models.FileField(upload_to=document_upload_path, validators=[FileExtensionValidator(["pdf", "png", "jpg", "jpeg", "docx", "xlsx"] )])
    sha256 = models.CharField(max_length=64)
    uploaded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="uploaded_documents")
    requires_employer_signature = models.BooleanField(default=False)
    requires_employee_signature = models.BooleanField(default=False)
    expires_at = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class DocumentSignature(TimeStampedModel):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="signatures")
    signer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="document_signatures")
    signed_hash = models.CharField(max_length=64)
    signer_name = models.CharField(max_length=180)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["document", "signer"], name="unique_document_signer")]


class PayrollExport(TimeStampedModel):
    class Status(models.TextChoices):
        GENERATED = "generated", "Gegenereerd"
        SENT = "sent", "Verzonden naar payroller"
        ACCEPTED = "accepted", "Geaccepteerd"

    period_start = models.DateField()
    period_end = models.DateField()
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="payroll_exports")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.GENERATED)
    csv_file = models.FileField(upload_to="payroll_exports/%Y/%m/", blank=True)
    xlsx_file = models.FileField(upload_to="payroll_exports/%Y/%m/", blank=True)
    sha256 = models.CharField(max_length=64)
    item_count = models.PositiveIntegerField(default=0)
    total_hours = models.DecimalField(max_digits=9, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        ordering = ["-created_at"]


class PayrollExportItem(models.Model):
    payroll_export = models.ForeignKey(PayrollExport, on_delete=models.CASCADE, related_name="items")
    time_entry = models.OneToOneField(TimeEntry, on_delete=models.PROTECT, related_name="payroll_export_item")
    employee_number = models.CharField(max_length=50)
    employer_code = models.CharField(max_length=50)
    work_date = models.DateField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    hourly_wage = models.DecimalField(max_digits=7, decimal_places=2)
    billing_rate = models.DecimalField(max_digits=7, decimal_places=2)


class AuditLog(models.Model):
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_events")
    action = models.CharField(max_length=100, db_index=True)
    object_type = models.CharField(max_length=100, db_index=True)
    object_id = models.CharField(max_length=80, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["object_type", "object_id", "-created_at"])]
