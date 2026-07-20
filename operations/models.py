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
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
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
                    | models.Q(role__in=["admin", "employee"], organization__isnull=True)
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
    invited_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="sent_invitations")
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_valid(self):
        return not self.accepted_at and self.expires_at > timezone.now()


class EmployeeProfile(TimeStampedModel):
    class Transport(models.TextChoices):
        CAR = "car", "Auto"
        FATBIKE = "fatbike", "Fatbike"
        BIKE = "bike", "Fiets"
        PUBLIC = "public", "Openbaar vervoer"
        NONE = "none", "Geen eigen vervoer"

    class Status(models.TextChoices):
        NEW = "new", "Nieuw"
        SCREENING = "screening", "Screening"
        AVAILABLE = "available", "Beschikbaar"
        PLACED = "placed", "Geplaatst"
        INACTIVE = "inactive", "Inactief"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="employee_profile")
    payroll_employee_number = models.CharField(max_length=50, unique=True)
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

    class Meta:
        ordering = ["user__last_name", "user__first_name"]

    def __str__(self):
        return f"{self.user.display_name} ({self.payroll_employee_number})"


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
    expected_return = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REPORTED)
    operational_note = models.CharField(max_length=300, blank=True, help_text="Leg geen medische details vast.")

    class Meta:
        ordering = ["-first_day"]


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
        EMPLOYEE_UPLOAD = "employee_upload", "Document werknemer"
        OTHER = "other", "Overig"

    class Visibility(models.TextChoices):
        ADMIN = "admin", "Alleen admin"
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
