"""Admin registrations for core models."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import AuditEvent, CandidateProfile, Company, HRProfile, Notification, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("email", "full_name", "role", "is_active", "is_demo_account")
    list_filter = ("role", "is_active", "is_demo_account")
    search_fields = ("email", "full_name", "username")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Offer Trust Role", {"fields": ("full_name", "role", "phone", "is_demo_account")}),
    )


admin.site.register(CandidateProfile)
admin.site.register(Company)
admin.site.register(HRProfile)
admin.site.register(AuditEvent)
admin.site.register(Notification)
