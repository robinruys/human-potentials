from django import forms
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.forms import SetPasswordForm
from django.core.exceptions import ValidationError

from .models import (
    AbsenceReport,
    AccountInvitation,
    Availability,
    Document,
    EmployeeProfile,
    Organization,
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
    "notes": "Notities",
    "payroll_employee_number": "Payroll-werknemersnummer",
    "transport": "Vervoer",
    "travel_radius_minutes": "Maximale reistijd in minuten",
    "desired_sector": "Gewenste sector",
    "experience": "Ervaring",
    "skills": "Vaardigheden",
    "availability_notes": "Opmerkingen beschikbaarheid",
    "compliance_checked": "Dossier gecontroleerd",
    "work_authorization_status": "Arbeidsgerechtigdheid",
    "work_authorization_expires_at": "Vervaldatum arbeidsgerechtigdheid",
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
    "expected_return": "Verwachte terugkeer",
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
        return email


class InvitationAcceptForm(StyledFormMixin, SetPasswordForm):
    pass


class OrganizationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Organization
        fields = ["name", "customer_code", "kvk_number", "contact_name", "contact_email", "contact_phone", "address", "postal_code", "city", "status", "contract_status", "default_multiplier", "payroll_customer_code", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}


class EmployeeProfileForm(StyledFormMixin, forms.ModelForm):
    first_name = forms.CharField(label="Voornaam")
    last_name = forms.CharField(label="Achternaam")
    email = forms.EmailField(label="E-mailadres")
    phone = forms.CharField(label="Telefoonnummer", required=False)

    class Meta:
        model = EmployeeProfile
        fields = ["payroll_employee_number", "address", "postal_code", "city", "transport", "travel_radius_minutes", "desired_sector", "experience", "skills", "availability_notes", "status", "compliance_checked", "work_authorization_status", "work_authorization_expires_at"]
        widgets = {
            "experience": forms.Textarea(attrs={"rows": 3}),
            "skills": forms.Textarea(attrs={"rows": 2}),
            "availability_notes": forms.Textarea(attrs={"rows": 2}),
            "work_authorization_expires_at": forms.DateInput(attrs={"type": "date"}),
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
            profile.save()
        return profile

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        if User.objects.exclude(pk=self.instance.user_id).filter(username=email).exists():
            raise ValidationError("Dit e-mailadres is al aan een ander account gekoppeld.")
        return email


class StaffRequestForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = StaffRequest
        fields = ["job_title", "sector", "location", "people_count", "hours_per_week", "start_date", "required_language", "shift_description", "requirements"]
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
        return cleaned


class ShiftForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Shift
        fields = ["placement", "starts_at", "ends_at", "break_minutes", "notes"]
        widgets = {"starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"), "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["starts_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["ends_at"].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("starts_at") and cleaned.get("ends_at") and cleaned["ends_at"] <= cleaned["starts_at"]:
            self.add_error("ends_at", "De eindtijd moet na de starttijd liggen.")
        placement = cleaned.get("placement")
        starts_at = cleaned.get("starts_at")
        if placement and placement.status != Placement.Status.ACTIVE:
            self.add_error("placement", "Alleen een actieve plaatsing kan worden ingepland.")
        if placement and starts_at:
            work_date = starts_at.date()
            if work_date < placement.start_date or (placement.end_date and work_date > placement.end_date):
                self.add_error("starts_at", "De dienst valt buiten de looptijd van de plaatsing.")
        return cleaned


class TimeEntryCorrectionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TimeEntry
        fields = ["actual_start", "actual_end", "break_minutes", "correction_reason"]
        widgets = {"actual_start": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"), "actual_end": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")}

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
            "actual_start": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "actual_end": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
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
        fields = ["placement", "first_day", "expected_return", "operational_note"]
        widgets = {"first_day": forms.DateInput(attrs={"type": "date"}), "expected_return": forms.DateInput(attrs={"type": "date"})}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("first_day") and cleaned.get("expected_return") and cleaned["expected_return"] < cleaned["first_day"]:
            self.add_error("expected_return", "De verwachte terugkeerdatum ligt vóór de eerste ziektedag.")
        return cleaned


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
        return cleaned


class EmployeeDocumentForm(DocumentForm):
    class Meta(DocumentForm.Meta):
        fields = ["title", "file"]


class PayrollExportForm(StyledFormMixin, forms.Form):
    period_start = forms.DateField(label="Van", widget=forms.DateInput(attrs={"type": "date"}))
    period_end = forms.DateField(label="Tot en met", widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("period_start") and cleaned.get("period_end") and cleaned["period_end"] < cleaned["period_start"]:
            self.add_error("period_end", "De einddatum ligt vóór de startdatum.")
        return cleaned
