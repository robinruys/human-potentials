from datetime import date, timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.hashers import check_password
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from .models import (
    ActionItem,
    AbsenceReport,
    AccountInvitation,
    Availability,
    CRMInteraction,
    Document,
    EmployeeProfile,
    LeaveRequest,
    Organization,
    OrganizationBranch,
    OrganizationContact,
    Placement,
    Shift,
    StaffRequest,
    TimeEntry,
    User,
)


FIELD_LABELS = {
    "email": "E-mailadres",
    "password": "Wachtwoord",
    "code": "Authenticatorcode",
    "first_name": "Voornaam",
    "last_name": "Achternaam",
    "phone": "Telefoonnummer",
    "role": "Rol",
    "organization": "Opdrachtgever",
    "name": "Bedrijfsnaam",
    "customer_code": "Klantcode",
    "kvk_number": "KvK-nummer",
    "contact_name": "Contactpersoon",
    "contact_email": "Contact e-mailadres",
    "contact_phone": "Contact telefoonnummer",
    "address": "Adres",
    "postal_code": "Postcode",
    "city": "Woonplaats",
    "status": "Status",
    "contract_status": "Contractstatus",
    "default_multiplier": "Tarieffactor",
    "payroll_customer_code": "Payroll-klantcode",
    "crm_stage": "CRM-fase",
    "sectors": "Sectoren",
    "assigned_intercedent": "Verantwoordelijke intercedent",
    "notes": "Notities",
    "payroll_employee_number": "Payroll-werknemersnummer",
    "document_full_name": "Volledige naam volgens document",
    "date_of_birth": "Geboortedatum",
    "nationality": "Nationaliteit",
    "bsn": "BSN",
    "iban": "Bankrekening (IBAN)",
    "asylum_application_date": "Datum asielaanvraag/procedure",
    "coa_location": "COA-locatie",
    "reachability": "Bereikbaarheid",
    "transport": "Vervoer",
    "travel_radius_minutes": "Maximale reistijd in minuten",
    "desired_sector": "Gewenste sector",
    "experience": "Ervaring",
    "skills": "Vaardigheden",
    "availability_notes": "Opmerkingen beschikbaarheid",
    "compliance_checked": "Dossier gecontroleerd",
    "work_authorization_status": "Arbeidsgerechtigdheid",
    "work_authorization_expires_at": "Vervaldatum arbeidsgerechtigdheid",
    "work_authorization_checked_at": "Datum controle arbeidsgerechtigdheid",
    "privacy_notice_acknowledged_at": "Privacyinformatie bevestigd op",
    "retention_review_at": "Herbeoordeling bewaartermijn",
    "job_title": "Functie",
    "sector": "Sector",
    "location": "Locatie",
    "people_count": "Aantal personen",
    "hours_per_week": "Uren per week",
    "start_date": "Startdatum",
    "end_date": "Einddatum",
    "required_language": "Vereiste taal",
    "shift_description": "Ploegendienst en werktijden",
    "requirements": "Vereisten",
    "employee": "Werknemer",
    "staff_request": "Personeelsaanvraag",
    "work_location": "Standplaats",
    "hourly_wage": "Bruto uurloon",
    "billing_multiplier": "Tarieffactor",
    "admin_notes": "Interne notities",
    "placement": "Plaatsing",
    "starts_at": "Begintijd",
    "ends_at": "Eindtijd",
    "actual_start": "Werkelijke begintijd",
    "actual_end": "Werkelijke eindtijd",
    "break_minutes": "Pauze in minuten",
    "correction_reason": "Reden van correctie",
    "first_day": "Eerste ziektedag",
    "expected_duration_days": "Verwachte duur in dagen",
    "operational_note": "Operationele notitie",
    "date": "Datum",
    "available": "Beschikbaar",
    "available_from": "Beschikbaar vanaf",
    "available_until": "Beschikbaar tot",
    "note": "Notitie",
    "title": "Titel",
    "category": "Categorie",
    "visibility": "Zichtbaarheid",
    "file": "Bestand",
    "requires_employer_signature": "Handtekening werkgever nodig",
    "requires_employee_signature": "Handtekening werknemer nodig",
    "expires_at": "Vervaldatum",
    "period_start": "Van",
    "period_end": "Tot en met",
    "full_name": "Naam contactpersoon",
    "is_primary": "Primair contact",
    "active": "Actief",
    "leave_type": "Type aanvraag",
    "employee_note": "Toelichting",
    "decision_note": "Toelichting beslissing",
    "kind": "Contactsoort",
    "occurred_at": "Contactmoment",
    "subject": "Onderwerp",
    "follow_up_at": "Opvolgen op",
    "due_at": "Gepland op",
    "description": "Toelichting",
    "completion_note": "Afrondingsnotitie",
    "current_password": "Huidig wachtwoord",
    "confirmation": "Bevestig het e-mailadres",
}


class StyledFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name in FIELD_LABELS:
                field.label = FIELD_LABELS[name]
            field.widget.attrs.setdefault("class", "form-control")


class LoginForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(label="E-mailadres")
    password = forms.CharField(label="Wachtwoord", widget=forms.PasswordInput)

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        email = cleaned.get("email", "").lower().strip()
        password = cleaned.get("password")
        if email and password:
            self.user_cache = authenticate(self.request, username=email, password=password)
            if self.user_cache is None:
                raise ValidationError("De combinatie van e-mailadres en wachtwoord klopt niet.")
            if not self.user_cache.is_active:
                raise ValidationError("Dit account is geblokkeerd.")
        return cleaned

    def get_user(self):
        return self.user_cache


class OTPForm(StyledFormMixin, forms.Form):
    code = forms.CharField(label="Authenticatorcode", min_length=6, max_length=32, help_text="Gebruik de zescijferige code of een herstelcode.")


class InvitationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = AccountInvitation
        fields = ["email", "first_name", "last_name", "role", "organization"]

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        organization = cleaned.get("organization")
        if role == User.Role.EMPLOYER and not organization:
            self.add_error("organization", "Kies een opdrachtgever voor een werkgeversaccount.")
        if role != User.Role.EMPLOYER:
            cleaned["organization"] = None
        return cleaned

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        if User.objects.filter(username=email).exists():
            raise ValidationError("Voor dit e-mailadres bestaat al een account.")
        if AccountInvitation.objects.filter(
            email__iexact=email,
            accepted_at__isnull=True,
            email_sent_at__isnull=False,
            expires_at__gt=timezone.now(),
        ).exists():
            raise ValidationError("Voor dit e-mailadres staat al een geldige uitnodiging open.")
        return email


class InvitationAcceptForm(StyledFormMixin, SetPasswordForm):
    activation_code = forms.CharField(
        label="Tijdelijke code",
        min_length=10,
        max_length=16,
        help_text="Neem de tijdelijke code exact over uit de welkomstmail.",
    )
    field_order = ["activation_code", "new_password1", "new_password2"]

    def __init__(self, user, *args, invitation, **kwargs):
        self.invitation = invitation
        super().__init__(user, *args, **kwargs)

    def clean_activation_code(self):
        code = self.cleaned_data["activation_code"].replace(" ", "").replace("-", "").upper()
        if not self.invitation.activation_code_hash or not check_password(code, self.invitation.activation_code_hash):
            raise ValidationError("De tijdelijke code is ongeldig.")
        return code


class OrganizationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Organization
        fields = ["name", "customer_code", "kvk_number", "contact_name", "contact_email", "contact_phone", "address", "postal_code", "city", "status", "crm_stage", "contract_status", "default_multiplier", "sectors", "assigned_intercedent", "payroll_customer_code", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}


class OrganizationContactForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = OrganizationContact
        fields = ["full_name", "job_title", "email", "phone", "is_primary", "active"]


class OrganizationBranchForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = OrganizationBranch
        fields = ["name", "address", "postal_code", "city", "notes"]


class EmployeeProfileForm(StyledFormMixin, forms.ModelForm):
    first_name = forms.CharField(label="Voornaam")
    last_name = forms.CharField(label="Achternaam")
    email = forms.EmailField(label="E-mailadres")
    phone = forms.CharField(label="Telefoonnummer", required=False)
    bsn = forms.CharField(
        label="BSN",
        required=False,
        max_length=11,
        widget=forms.PasswordInput(render_value=False),
        help_text="Alleen vastleggen als daarvoor een aantoonbare wettelijke noodzaak bestaat. Leeg laten behoudt de bestaande versleutelde waarde.",
    )
    iban = forms.CharField(
        label="Bankrekening (IBAN)",
        required=False,
        max_length=34,
        widget=forms.PasswordInput(render_value=False),
        help_text="Uiterlijk vóór verloning. Leeg laten behoudt de bestaande versleutelde waarde.",
    )

    class Meta:
        model = EmployeeProfile
        fields = [
            "payroll_employee_number", "document_full_name", "date_of_birth", "nationality",
            "asylum_application_date", "coa_location", "reachability", "address", "postal_code", "city",
            "transport", "travel_radius_minutes", "desired_sector", "experience", "skills", "availability_notes",
            "status", "compliance_checked", "work_authorization_status", "work_authorization_expires_at",
            "work_authorization_checked_at", "privacy_notice_acknowledged_at", "retention_review_at",
        ]
        widgets = {
            "experience": forms.Textarea(attrs={"rows": 3}),
            "skills": forms.Textarea(attrs={"rows": 2}),
            "availability_notes": forms.Textarea(attrs={"rows": 2}),
            "reachability": forms.Textarea(attrs={"rows": 2}),
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "asylum_application_date": forms.DateInput(attrs={"type": "date"}),
            "work_authorization_expires_at": forms.DateInput(attrs={"type": "date"}),
            "work_authorization_checked_at": forms.DateInput(attrs={"type": "date"}),
            "privacy_notice_acknowledged_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "retention_review_at": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["first_name"].initial = self.instance.user.first_name
            self.fields["last_name"].initial = self.instance.user.last_name
            self.fields["email"].initial = self.instance.user.email
            self.fields["phone"].initial = self.instance.user.phone

    def save(self, commit=True):
        profile = super().save(commit=False)
        user = profile.user
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"].lower().strip()
        user.username = user.email
        user.phone = self.cleaned_data["phone"]
        if commit:
            user.save()
            if self.cleaned_data.get("bsn"):
                profile.set_bsn(self.cleaned_data["bsn"])
            if self.cleaned_data.get("iban"):
                profile.set_iban(self.cleaned_data["iban"])
            profile.save()
        return profile

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        if User.objects.exclude(pk=self.instance.user_id).filter(username=email).exists():
            raise ValidationError("Dit e-mailadres is al aan een ander account gekoppeld.")
        return email

    def clean_bsn(self):
        value = "".join(ch for ch in self.cleaned_data.get("bsn", "") if ch.isdigit())
        if not value:
            return ""
        weights = [9, 8, 7, 6, 5, 4, 3, 2, -1]
        if len(value) != 9 or sum(int(number) * weight for number, weight in zip(value, weights)) % 11:
            raise ValidationError("Vul een geldig BSN van 9 cijfers in.")
        return value

    def clean_iban(self):
        value = "".join(self.cleaned_data.get("iban", "").split()).upper()
        if not value:
            return ""
        if len(value) < 15 or len(value) > 34 or not value[:2].isalpha() or not value[2:4].isdigit():
            raise ValidationError("Vul een geldig IBAN in.")
        rearranged = value[4:] + value[:4]
        numeric = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged)
        if not numeric.isdigit() or int(numeric) % 97 != 1:
            raise ValidationError("Vul een geldig IBAN in.")
        return value


class EmployeeSelfServiceForm(StyledFormMixin, forms.ModelForm):
    first_name = forms.CharField(label="Voornaam")
    last_name = forms.CharField(label="Achternaam")
    email = forms.EmailField(label="E-mailadres")
    phone = forms.CharField(label="Telefoonnummer", required=False)
    current_password = forms.CharField(
        label="Huidig wachtwoord",
        required=False,
        widget=forms.PasswordInput,
        help_text="Alleen nodig wanneer u uw e-mailadres wijzigt.",
    )

    class Meta:
        model = EmployeeProfile
        fields = [
            "address",
            "postal_code",
            "city",
            "transport",
            "travel_radius_minutes",
            "reachability",
            "desired_sector",
            "availability_notes",
        ]
        widgets = {
            "reachability": forms.Textarea(attrs={"rows": 2}),
            "availability_notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        self.fields["first_name"].initial = user.first_name
        self.fields["last_name"].initial = user.last_name
        self.fields["email"].initial = user.email
        self.fields["phone"].initial = user.phone
        self.order_fields(
            [
                "first_name",
                "last_name",
                "email",
                "phone",
                "address",
                "postal_code",
                "city",
                "transport",
                "travel_radius_minutes",
                "reachability",
                "desired_sector",
                "availability_notes",
                "current_password",
            ]
        )

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        if User.objects.exclude(pk=self.instance.user_id).filter(username=email).exists():
            raise ValidationError("Dit e-mailadres is al aan een ander account gekoppeld.")
        return email

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("email") and cleaned["email"] != self.instance.user.email.lower():
            if not self.instance.user.check_password(cleaned.get("current_password", "")):
                self.add_error("current_password", "Vul uw huidige wachtwoord in om het e-mailadres te wijzigen.")
        return cleaned

    def save(self, commit=True):
        profile = super().save(commit=False)
        user = profile.user
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"]
        user.username = user.email
        user.phone = self.cleaned_data["phone"]
        if commit:
            user.save(update_fields=["first_name", "last_name", "email", "username", "phone"])
            profile.save()
        return profile


class StaffRequestForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = StaffRequest
        fields = ["job_title", "sector", "location", "people_count", "hours_per_week", "start_date", "required_language", "shift_description", "requirements"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "shift_description": forms.Textarea(attrs={"rows": 3}),
            "requirements": forms.Textarea(attrs={"rows": 3}),
        }


class StaffRequestManagementForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = StaffRequest
        fields = ["organization", "job_title", "sector", "location", "people_count", "hours_per_week", "start_date", "required_language", "shift_description", "requirements", "status"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "shift_description": forms.Textarea(attrs={"rows": 3}),
            "requirements": forms.Textarea(attrs={"rows": 3}),
        }


class PlacementForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Placement
        fields = ["employee", "organization", "staff_request", "job_title", "work_location", "start_date", "end_date", "hourly_wage", "billing_multiplier", "status", "contract_status", "admin_notes"]
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}), "end_date": forms.DateInput(attrs={"type": "date"}), "admin_notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = EmployeeProfile.objects.exclude(status=EmployeeProfile.Status.INACTIVE).select_related("user")
        self.fields["organization"].queryset = Organization.objects.filter(status=Organization.Status.ACTIVE)
        request_qs = StaffRequest.objects.filter(status__in=[StaffRequest.Status.OPEN, StaffRequest.Status.MATCHING])
        if self.instance and self.instance.pk and self.instance.staff_request_id:
            request_qs = request_qs | StaffRequest.objects.filter(pk=self.instance.staff_request_id)
        self.fields["staff_request"].queryset = request_qs.select_related("organization").distinct()
        if self.instance and self.instance.pk:
            self.fields["employee"].disabled = True
            self.fields["organization"].disabled = True

    def clean(self):
        cleaned = super().clean()
        employee = cleaned.get("employee")
        organization = cleaned.get("organization")
        staff_request = cleaned.get("staff_request")
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "De einddatum ligt vóór de startdatum.")
        if staff_request and organization and staff_request.organization_id != organization.pk:
            self.add_error("staff_request", "Deze aanvraag hoort bij een andere opdrachtgever.")
        if cleaned.get("status") == Placement.Status.ACTIVE and employee:
            if not employee.compliance_checked or not employee.work_authorization_status:
                self.add_error("status", "Maak de dossier- en arbeidsgerechtigdheidscontrole compleet voordat de plaatsing actief wordt.")
        if employee and start and cleaned.get("status") in {Placement.Status.APPROVED, Placement.Status.ACTIVE}:
            overlap_end = end or date.max
            overlapping = (
                Placement.objects.filter(
                    employee=employee,
                    status__in=[Placement.Status.APPROVED, Placement.Status.ACTIVE],
                    start_date__lte=overlap_end,
                )
                .filter(Q(end_date__isnull=True) | Q(end_date__gte=start))
            )
            if self.instance and self.instance.pk:
                overlapping = overlapping.exclude(pk=self.instance.pk)
            if overlapping.exists():
                self.add_error("employee", "Deze werknemer heeft in deze periode al een goedgekeurde of actieve plaatsing.")
        return cleaned


class ShiftForm(StyledFormMixin, forms.ModelForm):
    WEEKDAYS = [
        ("0", "Maandag"),
        ("1", "Dinsdag"),
        ("2", "Woensdag"),
        ("3", "Donderdag"),
        ("4", "Vrijdag"),
        ("5", "Zaterdag"),
        ("6", "Zondag"),
    ]
    repeat_service = forms.BooleanField(
        label="Repeterende dienst",
        required=False,
        help_text="Maak dezelfde dienst automatisch aan op de gekozen weekdagen.",
    )
    repeat_weekdays = forms.MultipleChoiceField(
        label="Herhalen op",
        required=False,
        choices=WEEKDAYS,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "weekday-options"}),
    )
    repeat_until = forms.DateField(
        label="Herhalen tot en met",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Maximaal 26 weken vanaf de eerste dienst.",
    )

    class Meta:
        model = Shift
        fields = ["placement", "starts_at", "ends_at", "break_minutes", "notes"]
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local", "step": "300"}, format="%Y-%m-%dT%H:%M"),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local", "step": "300"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, allow_recurrence=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.allow_recurrence = allow_recurrence
        if not allow_recurrence:
            self.fields.pop("repeat_service")
            self.fields.pop("repeat_weekdays")
            self.fields.pop("repeat_until")
        self.fields["starts_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["ends_at"].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("starts_at") and cleaned.get("ends_at") and cleaned["ends_at"] <= cleaned["starts_at"]:
            self.add_error("ends_at", "De eindtijd moet na de starttijd liggen.")
        placement = cleaned.get("placement")
        starts_at = cleaned.get("starts_at")
        if placement and placement.status not in {Placement.Status.APPROVED, Placement.Status.ACTIVE}:
            self.add_error("placement", "De plaatsing moet goedgekeurd of actief zijn voordat u kunt inplannen.")
        if placement and starts_at:
            work_date = timezone.localtime(starts_at).date()
            if work_date < placement.start_date or (placement.end_date and work_date > placement.end_date):
                self.add_error("starts_at", "De dienst valt buiten de looptijd van de plaatsing.")
        if self.allow_recurrence and cleaned.get("repeat_service"):
            weekdays = cleaned.get("repeat_weekdays") or []
            repeat_until = cleaned.get("repeat_until")
            if not weekdays:
                self.add_error("repeat_weekdays", "Kies minimaal één weekdag.")
            if not repeat_until:
                self.add_error("repeat_until", "Kies tot en met welke datum de dienst wordt herhaald.")
            elif starts_at:
                first_date = timezone.localtime(starts_at).date()
                if repeat_until < first_date:
                    self.add_error("repeat_until", "De einddatum ligt vóór de eerste dienst.")
                if repeat_until > first_date + timedelta(weeks=26):
                    self.add_error("repeat_until", "Een repeterende dienst kan maximaal 26 weken vooruit worden gepland.")
                if placement and placement.end_date and repeat_until > placement.end_date:
                    self.add_error("repeat_until", "De herhaling loopt door na het einde van de plaatsing.")
                if str(first_date.weekday()) not in weekdays:
                    self.add_error("repeat_weekdays", "Kies ook de weekdag waarop de eerste dienst valt.")
        return cleaned


class TimeEntryCorrectionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TimeEntry
        fields = ["actual_start", "actual_end", "break_minutes", "correction_reason"]
        widgets = {
            "actual_start": forms.DateTimeInput(attrs={"type": "datetime-local", "step": "300"}, format="%Y-%m-%dT%H:%M"),
            "actual_end": forms.DateTimeInput(attrs={"type": "datetime-local", "step": "300"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["actual_start"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["actual_end"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["correction_reason"].required = True


class EmployerHoursApprovalForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TimeEntry
        fields = ["actual_start", "actual_end", "break_minutes"]
        widgets = {
            "actual_start": forms.DateTimeInput(attrs={"type": "datetime-local", "step": "300"}, format="%Y-%m-%dT%H:%M"),
            "actual_end": forms.DateTimeInput(attrs={"type": "datetime-local", "step": "300"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["actual_start"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["actual_end"].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("actual_start") and cleaned.get("actual_end") and cleaned["actual_end"] <= cleaned["actual_start"]:
            self.add_error("actual_end", "De eindtijd moet na de starttijd liggen.")
        return cleaned


class AbsenceForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = AbsenceReport
        fields = ["placement", "first_day", "expected_duration_days", "operational_note"]
        widgets = {
            "first_day": forms.DateInput(attrs={"type": "date"}),
            "expected_duration_days": forms.NumberInput(attrs={"min": "1", "max": "365", "step": "1"}),
        }

class AbsenceFollowUpForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = AbsenceReport
        fields = ["status", "expected_duration_days", "operational_note"]
        widgets = {
            "expected_duration_days": forms.NumberInput(attrs={"min": "1", "max": "365", "step": "1"}),
            "operational_note": forms.Textarea(attrs={"rows": 3}),
        }


class ActionItemForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ActionItem
        fields = ["kind", "title", "due_at", "description"]
        widgets = {
            "due_at": forms.DateTimeInput(attrs={"type": "datetime-local", "step": "300"}, format="%Y-%m-%dT%H:%M"),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, subject_type=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["due_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        allowed = {
            "employee": {ActionItem.Kind.GUIDANCE, ActionItem.Kind.ABSENCE_FOLLOW_UP, ActionItem.Kind.OTHER},
            "organization": {ActionItem.Kind.CUSTOMER_FOLLOW_UP, ActionItem.Kind.OTHER},
        }.get(subject_type, {ActionItem.Kind.GUIDANCE, ActionItem.Kind.CUSTOMER_FOLLOW_UP, ActionItem.Kind.OTHER})
        self.fields["kind"].choices = [choice for choice in ActionItem.Kind.choices if choice[0] in allowed]


class ActionCompletionForm(StyledFormMixin, forms.Form):
    completion_note = forms.CharField(
        label="Afrondingsnotitie",
        required=False,
        max_length=300,
        widget=forms.Textarea(attrs={"rows": 2}),
    )


class AccountDeleteForm(StyledFormMixin, forms.Form):
    confirmation = forms.CharField(
        label="Bevestig het e-mailadres",
        help_text="Typ het volledige e-mailadres van het account om definitief te verwijderen.",
    )

    def __init__(self, *args, account, **kwargs):
        self.account = account
        super().__init__(*args, **kwargs)

    def clean_confirmation(self):
        value = self.cleaned_data["confirmation"].strip().lower()
        if value != self.account.email.lower():
            raise ValidationError("Het e-mailadres komt niet overeen.")
        return value


class AvailabilityForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Availability
        fields = ["date", "available", "available_from", "available_until", "note"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}), "available_from": forms.TimeInput(attrs={"type": "time"}), "available_until": forms.TimeInput(attrs={"type": "time"})}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("available_from") and cleaned.get("available_until") and cleaned["available_until"] <= cleaned["available_from"]:
            self.add_error("available_until", "De eindtijd moet na de starttijd liggen.")
        return cleaned


class DocumentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Document
        fields = ["title", "category", "visibility", "employee", "organization", "placement", "file", "requires_employer_signature", "requires_employee_signature", "expires_at"]
        widgets = {"expires_at": forms.DateInput(attrs={"type": "date"})}

    def clean_file(self):
        file = self.cleaned_data.get("file")
        if file and file.size > settings.MAX_UPLOAD_SIZE:
            raise ValidationError(f"Bestand is groter dan {settings.MAX_UPLOAD_SIZE // (1024 * 1024)} MB.")
        return file

    def clean(self):
        cleaned = super().clean()
        placement = cleaned.get("placement")
        employee = cleaned.get("employee")
        organization = cleaned.get("organization")
        visibility = cleaned.get("visibility")
        if placement:
            if employee and placement.employee_id != employee.pk:
                self.add_error("employee", "De werknemer hoort niet bij deze plaatsing.")
            if organization and placement.organization_id != organization.pk:
                self.add_error("organization", "De opdrachtgever hoort niet bij deze plaatsing.")
        if visibility in {Document.Visibility.EMPLOYER, Document.Visibility.BOTH} and not organization:
            self.add_error("organization", "Kies een opdrachtgever voor zichtbaarheid aan de werkgever.")
        if visibility in {Document.Visibility.EMPLOYEE, Document.Visibility.BOTH} and not employee:
            self.add_error("employee", "Kies een werknemer voor zichtbaarheid aan de werknemer.")
        if cleaned.get("requires_employer_signature") and not organization:
            self.add_error("requires_employer_signature", "Een werkgever kan alleen tekenen als een opdrachtgever is gekoppeld.")
        if cleaned.get("requires_employee_signature") and not employee:
            self.add_error("requires_employee_signature", "Een werknemer kan alleen tekenen als een werknemer is gekoppeld.")
        if cleaned.get("category") == Document.Category.INVOICE:
            if not organization:
                self.add_error("organization", "Kies de opdrachtgever voor deze factuur.")
            if visibility not in {Document.Visibility.EMPLOYER, Document.Visibility.BOTH}:
                self.add_error("visibility", "Een factuur moet zichtbaar zijn voor de werkgever.")
        return cleaned


class EmployeeDocumentForm(DocumentForm):
    class Meta(DocumentForm.Meta):
        fields = ["title", "file"]


class CandidateDocumentForm(DocumentForm):
    class Meta(DocumentForm.Meta):
        fields = ["title", "category", "file", "expires_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        allowed = {
            Document.Category.W_DOCUMENT_FRONT,
            Document.Category.W_DOCUMENT_BACK,
            Document.Category.WORK_AUTHORIZATION,
            Document.Category.EMPLOYEE_UPLOAD,
            Document.Category.OTHER,
        }
        self.fields["category"].choices = [choice for choice in Document.Category.choices if choice[0] in allowed]


class LeaveRequestForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ["leave_type", "start_date", "end_date", "employee_note"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("start_date") and cleaned.get("end_date") and cleaned["end_date"] < cleaned["start_date"]:
            self.add_error("end_date", "De einddatum ligt vóór de startdatum.")
        return cleaned


class LeaveDecisionForm(StyledFormMixin, forms.Form):
    decision = forms.ChoiceField(
        label="Beslissing",
        choices=[
            (LeaveRequest.Status.APPROVED, "Goedkeuren"),
            (LeaveRequest.Status.REJECTED, "Afwijzen"),
        ],
    )
    decision_note = forms.CharField(label="Toelichting beslissing", required=False, max_length=300, widget=forms.Textarea(attrs={"rows": 2}))


class CRMInteractionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CRMInteraction
        fields = ["kind", "occurred_at", "subject", "notes", "follow_up_at"]
        widgets = {
            "occurred_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "follow_up_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["occurred_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["follow_up_at"].input_formats = ["%Y-%m-%dT%H:%M"]


class PayrollExportForm(StyledFormMixin, forms.Form):
    period_start = forms.DateField(label="Van", widget=forms.DateInput(attrs={"type": "date"}))
    period_end = forms.DateField(label="Tot en met", widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("period_start") and cleaned.get("period_end") and cleaned["period_end"] < cleaned["period_start"]:
            self.add_error("period_end", "De einddatum ligt vóór de startdatum.")
        return cleaned
