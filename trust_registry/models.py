"""Evidence-based fraud reporting, investigation, company response, and appeals models."""
from django.conf import settings
from django.db import models

from core.models import Company
from core.storage import private_storage
from verification.models import Offer


class FraudCase(models.Model):
    """Investigation case separating allegations from verified trust registry findings."""

    class Category(models.TextChoices):
        FEE_DEMAND = "FEE_DEMAND", "Recruitment / Security Fee Demand"
        COMPANY_IMPERSONATION = "COMPANY_IMPERSONATION", "Company / HR Impersonation"
        FAKE_EMAIL_DOMAIN = "FAKE_EMAIL_DOMAIN", "Spoofed / Mismatched Recruiter Domain"
        DUPLICATE_TEMPLATE = "DUPLICATE_TEMPLATE", "Duplicate / Mass-Circulated Offer"
        MISLEADING_TERMS = "MISLEADING_TERMS", "Misleading Compensation or Terms"
        OTHER = "OTHER", "Other Suspicious Activity"

    class Status(models.TextChoices):
        REPORTED = "REPORTED", "Reported Allegation"
        UNDER_INVESTIGATION = "UNDER_INVESTIGATION", "Under Investigation"
        AWAITING_COMPANY_RESPONSE = "AWAITING_COMPANY_RESPONSE", "Awaiting Company Response"
        RESOLVED_VERIFIED_WARNING = "RESOLVED_VERIFIED_WARNING", "Verified Finding (Warning Published)"
        RESOLVED_UNSUBSTANTIATED = "RESOLVED_UNSUBSTANTIATED", "Reviewed - Unsubstantiated"
        APPEALED = "APPEALED", "Under Appeal Review"
        CLOSED = "CLOSED", "Closed / Corrected"

    case_number = models.CharField(max_length=32, unique=True, db_index=True)
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reported_fraud_cases",
    )
    company = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="fraud_cases",
    )
    suspected_company_name = models.CharField(max_length=200, db_index=True)
    suspected_domain_or_email = models.CharField(max_length=200, blank=True)
    offer = models.ForeignKey(
        Offer,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="fraud_cases",
    )
    category = models.CharField(
        max_length=30,
        choices=Category.choices,
        db_index=True,
    )
    title = models.CharField(max_length=200)
    description = models.TextField()
    allegation_status = models.CharField(
        max_length=35,
        choices=Status.choices,
        default=Status.REPORTED,
        db_index=True,
    )
    assigned_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_fraud_cases",
    )
    company_response = models.TextField(blank=True)
    company_responded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="company_case_responses",
    )
    company_responded_at = models.DateTimeField(null=True, blank=True)
    investigation_decision = models.TextField(blank=True)
    public_warning_published = models.BooleanField(default=False, db_index=True)
    public_warning_summary = models.TextField(blank=True)
    warning_published_at = models.DateTimeField(null=True, blank=True)
    next_review_due_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["allegation_status", "public_warning_published"]),
            models.Index(fields=["reporter", "-created_at"]),
        ]

    @property
    def is_verified_finding(self) -> bool:
        return (
            self.allegation_status == self.Status.RESOLVED_VERIFIED_WARNING
            and self.public_warning_published
        )

    def __str__(self) -> str:
        return f"{self.case_number} - {self.suspected_company_name} ({self.allegation_status})"


class Evidence(models.Model):
    """Privately stored supporting evidence file with SHA-256 fingerprint."""

    fraud_case = models.ForeignKey(
        FraudCase,
        on_delete=models.CASCADE,
        related_name="evidences",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="uploaded_evidences",
    )
    evidence_file = models.FileField(
        storage=private_storage,
        upload_to="evidence/%Y/%m/",
    )
    original_filename = models.CharField(max_length=255)
    safe_filename = models.CharField(max_length=255)
    file_size = models.PositiveIntegerField()
    mime_type = models.CharField(max_length=100, blank=True)
    sha256_hash = models.CharField(max_length=64, db_index=True)
    description = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["fraud_case", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"Evidence({self.original_filename} for {self.fraud_case.case_number})"


class Appeal(models.Model):
    """Formal appeal and correction request against a fraud case decision or warning."""

    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Admin Review"
        ACCEPTED = "ACCEPTED", "Appeal Accepted / Corrected"
        REJECTED = "REJECTED", "Appeal Rejected"

    fraud_case = models.ForeignKey(
        FraudCase,
        on_delete=models.CASCADE,
        related_name="appeals",
    )
    appellant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="submitted_appeals",
    )
    reason = models.TextField()
    supporting_notes = models.TextField(blank=True)
    supporting_document = models.FileField(
        storage=private_storage,
        upload_to="appeals/%Y/%m/",
        null=True,
        blank=True,
    )
    supporting_doc_sha256 = models.CharField(max_length=64, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SUBMITTED,
        db_index=True,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_appeals",
    )
    review_decision = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["fraud_case", "status"]),
        ]

    def __str__(self) -> str:
        return f"Appeal #{self.id} for {self.fraud_case.case_number} ({self.status})"
