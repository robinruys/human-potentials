from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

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
    Shift,
    StaffRequest,
    TimeEntry,
    TwoFactorDevice,
    User,
)


@admin.register(User)
class HumanPotentialsUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Human Potentials", {"fields": ("role", "organization", "phone", "preferred_language", "must_change_password")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Human Potentials", {"fields": ("email", "role", "organization")}),)
    list_display = ("username", "email", "role", "organization", "is_active")
    list_filter = ("role", "is_active", "organization")


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "customer_code", "status", "contract_status", "default_multiplier")
    search_fields = ("name", "customer_code", "kvk_number")


@admin.register(EmployeeProfile)
class EmployeeProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "payroll_employee_number", "city", "status", "compliance_checked")
    list_filter = ("status", "compliance_checked", "city")
    search_fields = ("user__first_name", "user__last_name", "user__email", "payroll_employee_number")


@admin.register(Placement)
class PlacementAdmin(admin.ModelAdmin):
    list_display = ("employee", "organization", "job_title", "start_date", "status", "contract_status")
    list_filter = ("status", "contract_status", "organization")


@admin.register(TimeEntry)
class TimeEntryAdmin(admin.ModelAdmin):
    list_display = ("shift", "total_hours", "employer_approval", "employee_approval", "locked_at")
    list_filter = ("employer_approval", "employee_approval", "locked_at")


admin.site.register([
    ActionItem,
    AbsenceReport,
    AccountInvitation,
    AuditLog,
    Availability,
    CRMInteraction,
    Document,
    DocumentSignature,
    PayrollExport,
    LeaveRequest,
    Notification,
    OrganizationBranch,
    OrganizationContact,
    Shift,
    StaffRequest,
    TwoFactorDevice,
])

admin.site.site_header = "Human Potentials systeembeheer"
admin.site.site_title = "Human Potentials"
