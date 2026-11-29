"""Privacy-first compensation records and candidate-controlled consent grants."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from verification.models import Offer


class CompensationRecord(models.Model):
    """Private candidate compensation record derived from verified offers."""

    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="compensation_records",
    )
    offer = models.OneToOneField(
        Offer,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="compensation_record",
    )
    company_name = models.CharField(max_length=200)
    job_role = models.CharField(max_length=180)
    annual_ctc_display = models.CharField(max_length=120)
    annual_ctc_numeric = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    currency = models.CharField(max_length=10, default="INR")
    joining_date = models.DateField(null=True, blank=True)
    employer_confirmed = models.BooleanField(default=False, db_index=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["candidate", "employer_confirmed"]),
        ]

    def __str__(self) -> str:
        return f"CompensationRecord({self.candidate.email} @ {self.company_name})"


class ConsentGrant(models.Model):
    """Explicit, field-scoped, time-limited, revocable permission to view compensation."""

    ALLOWED_FIELDS = (
        ("annual_ctc", "Verified Annual CTC"),
        ("job_role", "Job Role / Designation"),
        ("employer_confirmation_status", "Employer Confirmation Status"),
        ("company_name", "Issuing Company Name"),
        ("joining_date", "Joining Date"),
    )

    compensation_record = models.ForeignKey(
        CompensationRecord,
        on_delete=models.CASCADE,
        related_name="consent_grants",
    )
    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="consent_grants",
    )
    recipient_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="received_consent_grants",
    )
    recipient_email = models.EmailField(db_index=True)
    recipient_organization = models.CharField(max_length=200)
    purpose = models.CharField(max_length=255)
    shared_fields_json = models.JSONField(default=list)
    access_token = models.CharField(max_length=64, unique=True, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    is_revoked = models.BooleanField(default=False, db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    access_count = models.PositiveIntegerField(default=0)
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["candidate", "is_revoked", "expires_at"]),
        ]

    def save(self, *args, **kwargs):
        if self.recipient_email:
            self.recipient_email = self.recipient_email.strip().lower()
        super().save(*args, **kwargs)

    @property
    def is_expired(self) -> bool:
        return timezone.now() > self.expires_at

    @property
    def is_active(self) -> bool:
        return not self.is_revoked and not self.is_expired

    @property
    def status_label(self) -> str:
        if self.is_revoked:
            return "REVOKED"
        if self.is_expired:
            return "EXPIRED"
        return "ACTIVE"

    def extract_disclosed_payload(self) -> dict:
        """Return only the candidate-approved subset of fields."""
        record = self.compensation_record
        allowed = set(self.shared_fields_json or [])
        payload = {}
        if "company_name" in allowed:
            payload["Company Name"] = record.company_name
        if "job_role" in allowed:
            payload["Job Role"] = record.job_role
        if "annual_ctc" in allowed:
            payload["Verified Annual CTC"] = record.annual_ctc_display
        if "employer_confirmation_status" in allowed:
            payload["Employer Confirmation Status"] = (
                "Employer Confirmed" if record.employer_confirmed else "Pending Confirmation"
            )
        if "joining_date" in allowed:
            payload["Joining Date"] = (
                record.joining_date.strftime("%Y-%m-%d") if record.joining_date else "Not specified"
            )
        return payload

    def __str__(self) -> str:
        return f"ConsentGrant({self.recipient_email} - {self.status_label})"
