import io
import zipfile
from datetime import datetime, time, timedelta
from decimal import Decimal
from xml.sax.saxutils import escape

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from operations.models import (
    Document,
    EmployeeProfile,
    Organization,
    Placement,
    Shift,
    StaffRequest,
    TimeEntry,
    User,
)
from operations.security import sha256_file


DEMO_PASSWORD = "Demo-Human-2026!"


def aware(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def simple_docx(title, paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in [title, *paragraphs])
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}<w:sectPr/></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
    return output.getvalue()


class Command(BaseCommand):
    help = "Maakt een veilige, herhaalbare demo voor de vier Human Potentials-portalen."

    def _user(self, email, first_name, last_name, role, organization=None):
        user, _ = User.objects.get_or_create(
            username=email,
            defaults={"email": email, "first_name": first_name, "last_name": last_name},
        )
        user.email = email
        user.first_name = first_name
        user.last_name = last_name
        user.role = role
        user.organization = organization
        user.is_active = True
        user.set_password(DEMO_PASSWORD)
        user.save()
        return user

    def _document(self, *, title, category, visibility, uploaded_by, employee=None, organization=None, placement=None, employer_sign=False, employee_sign=False):
        document = Document.objects.filter(title=title, employee=employee, organization=organization).first()
        if document:
            return document
        content = ContentFile(
            simple_docx(title, ["Demodocument voor de testomgeving.", "Niet gebruiken als juridisch document."]),
            name=title.lower().replace(" ", "-") + ".docx",
        )
        document = Document(
            title=title,
            category=category,
            visibility=visibility,
            employee=employee,
            organization=organization,
            placement=placement,
            uploaded_by=uploaded_by,
            requires_employer_signature=employer_sign,
            requires_employee_signature=employee_sign,
            file=content,
        )
        document.sha256 = sha256_file(document.file)
        document.save()
        return document

    def handle(self, *args, **options):
        intercedent = self._user("intercedent@humanpotentials.nl", "Noor", "de Vries", User.Role.INTERCEDENT)
        organization, _ = Organization.objects.update_or_create(
            customer_code="VDM001",
            defaults={
                "name": "Van der Meer Productie BV",
                "kvk_number": "12345678",
                "contact_name": "Eva van der Meer",
                "contact_email": "eva@vandermeerproductie.nl",
                "contact_phone": "023-555 01 20",
                "address": "Diamantlaan 18",
                "postal_code": "2132 WV",
                "city": "Hoofddorp",
                "status": Organization.Status.ACTIVE,
                "crm_stage": Organization.CRMStage.CUSTOMER,
                "contract_status": Organization.ContractStatus.SIGNED,
                "default_multiplier": Decimal("2.30"),
                "sectors": "Productie, verpakking, logistiek",
                "assigned_intercedent": intercedent,
                "payroll_customer_code": "VDM",
            },
        )
        admin = self._user("admin@humanpotentials.nl", "Luke", "Ruijs", User.Role.ADMIN)
        employer = self._user("planner@vandermeerproductie.nl", "Eva", "van der Meer", User.Role.EMPLOYER, organization)
        employee_user = self._user("samira@humanpotentials.nl", "Samira", "Hassan", User.Role.EMPLOYEE)

        employee, _ = EmployeeProfile.objects.update_or_create(
            user=employee_user,
            defaults={
                "payroll_employee_number": "HP-00001",
                "document_full_name": "Samira Hassan",
                "nationality": "Syrisch",
                "coa_location": "Hoofddorp",
                "reachability": "Telefonisch en WhatsApp, overdag bereikbaar.",
                "address": "Marktlaan 7",
                "postal_code": "2132 DM",
                "city": "Hoofddorp",
                "transport": EmployeeProfile.Transport.BIKE,
                "travel_radius_minutes": 60,
                "desired_sector": "Productie",
                "experience": "Inpakwerk, kwaliteitscontrole en magazijnondersteuning.",
                "skills": "Nauwkeurig, Nederlands A2, Engels B1.",
                "availability_notes": "Maandag tot en met vrijdag, dag- en avonddiensten.",
                "status": EmployeeProfile.Status.PLACED,
                "compliance_checked": True,
                "work_authorization_status": "Demo: dossier gecontroleerd",
            },
        )
        request_item, _ = StaffRequest.objects.get_or_create(
            organization=organization,
            job_title="Productiemedewerker verpakking",
            defaults={
                "created_by": employer,
                "sector": "Productie",
                "location": "Hoofddorp",
                "people_count": 2,
                "hours_per_week": Decimal("36.00"),
                "start_date": timezone.localdate() + timedelta(days=7),
                "required_language": "Nederlands of Engels",
                "shift_description": "Dagdienst 07:30–16:00",
                "requirements": "Nauwkeurig werken; veiligheidsschoenen worden verstrekt.",
                "status": StaffRequest.Status.MATCHING,
            },
        )
        placement, _ = Placement.objects.update_or_create(
            employee=employee,
            organization=organization,
            defaults={
                "staff_request": request_item,
                "job_title": "Productiemedewerker verpakking",
                "work_location": "Diamantlaan 18, Hoofddorp",
                "start_date": timezone.localdate() - timedelta(days=30),
                "hourly_wage": Decimal("15.25"),
                "billing_multiplier": Decimal("2.30"),
                "status": Placement.Status.ACTIVE,
                "contract_status": Placement.ContractStatus.SIGNED,
            },
        )

        today = timezone.localdate()
        past_ready, _ = Shift.objects.get_or_create(
            placement=placement,
            starts_at=aware(today - timedelta(days=3), 7, 30),
            defaults={"ends_at": aware(today - timedelta(days=3), 16), "break_minutes": 30, "created_by": employer, "status": Shift.Status.WORKED},
        )
        ready_entry, _ = TimeEntry.objects.get_or_create(
            shift=past_ready,
            defaults={
                "actual_start": past_ready.starts_at,
                "actual_end": past_ready.ends_at,
                "break_minutes": 30,
                "employer_approval": TimeEntry.Approval.APPROVED,
                "employee_approval": TimeEntry.Approval.APPROVED,
                "employer_approved_by": employer,
                "employer_approved_at": timezone.now(),
                "employee_approved_at": timezone.now(),
            },
        )
        ready_entry.save()

        past_pending, _ = Shift.objects.get_or_create(
            placement=placement,
            starts_at=aware(today - timedelta(days=1), 7, 30),
            defaults={"ends_at": aware(today - timedelta(days=1), 16), "break_minutes": 30, "created_by": employer, "status": Shift.Status.WORKED},
        )
        pending_entry, _ = TimeEntry.objects.get_or_create(
            shift=past_pending,
            defaults={
                "actual_start": past_pending.starts_at,
                "actual_end": past_pending.ends_at,
                "break_minutes": 30,
                "employer_approval": TimeEntry.Approval.APPROVED,
                "employee_approval": TimeEntry.Approval.PENDING,
                "employer_approved_by": employer,
                "employer_approved_at": timezone.now(),
            },
        )
        pending_entry.save()
        for offset in (1, 2, 4):
            Shift.objects.get_or_create(
                placement=placement,
                starts_at=aware(today + timedelta(days=offset), 7, 30),
                defaults={"ends_at": aware(today + timedelta(days=offset), 16), "break_minutes": 30, "created_by": employer},
            )

        self._document(
            title="Werkcontract Samira Hassan",
            category=Document.Category.WORK_CONTRACT,
            visibility=Document.Visibility.BOTH,
            uploaded_by=admin,
            employee=employee,
            organization=organization,
            placement=placement,
            employer_sign=True,
            employee_sign=True,
        )
        self._document(
            title="Loonstrook juni 2026",
            category=Document.Category.PAYSLIP,
            visibility=Document.Visibility.EMPLOYEE,
            uploaded_by=admin,
            employee=employee,
            placement=placement,
        )
        self._document(
            title="Inleenovereenkomst Van der Meer",
            category=Document.Category.LOAN_AGREEMENT,
            visibility=Document.Visibility.EMPLOYER,
            uploaded_by=admin,
            organization=organization,
            employer_sign=True,
        )

        self.stdout.write(self.style.SUCCESS("Demo gereed."))
        self.stdout.write(f"Admin: admin@humanpotentials.nl / {DEMO_PASSWORD}")
        self.stdout.write(f"Intercedent: intercedent@humanpotentials.nl / {DEMO_PASSWORD}")
        self.stdout.write(f"Werkgever: planner@vandermeerproductie.nl / {DEMO_PASSWORD}")
        self.stdout.write(f"Werknemer: samira@humanpotentials.nl / {DEMO_PASSWORD}")
        self.stdout.write("Bij de eerste login stelt elke gebruiker de verplichte 2FA in.")
