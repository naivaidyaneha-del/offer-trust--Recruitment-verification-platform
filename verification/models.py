"""Offer verification, document analysis, events, and Digital Offer Passport models."""
from django.conf import settings
from django.db import models

from core.models import Company, HRProfile
from core.storage import private_storage


class Offer(models.Model):
    """Recruitment offer record submitted for intelligent analysis and issuer verification."""

    class VerificationStatus(models.TextChoices):
        ANALYZED = "ANALYZED", "Analyzed (Pending Issuer Request)"
        PENDING_HR = "PENDING_HR", "Pending HR Confirmation"
        VERIFIED = "VERIFIED", "Issuer Verified"
        NEEDS_REVIEW = "NEEDS_REVIEW", "Needs Review"
        DISPUTED = "DISPUTED", "Disputed by Issuer"
        REVOKED = "REVOKED", "Passport Revoked"

    class RiskBand(models.TextChoices):
        LOW = "LOW", "0-29: Few Detected Risk Signals"
        MODERATE = "MODERATE", "30-59: Additional Review Recommended"
        HIGH = "HIGH", "60-100: High-Priority Manual Review"

    class DuplicateStatus(models.TextChoices):
        NONE = "NONE", "No Duplicate Detected"
        EXACT_DUPLICATE = "EXACT_DUPLICATE", "Exact File Duplicate Alert"
        SIMILAR_DOCUMENT = "SIMILAR_DOCUMENT", "Similar Document Flagged for Review"
        METADATA_MATCH = "METADATA_MATCH", "Matching Offer Details Flagged"

    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="offers",
    )
    company = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="offers",
    )
    assigned_hr = models.ForeignKey(
        HRProfile,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_offers",
    )
    extracted_company_name = models.CharField(max_length=200, blank=True)
    candidate_name = models.CharField(max_length=150, blank=True)
    job_designation = models.CharField(max_length=180, blank=True)
    annual_ctc_raw = models.CharField(max_length=120, blank=True)
    annual_ctc_numeric = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    currency = models.CharField(max_length=10, default="INR")
    offer_date = models.DateField(null=True, blank=True)
    joining_date = models.DateField(null=True, blank=True)
    offer_reference_number = models.CharField(max_length=120, blank=True, db_index=True)
    recruiter_name = models.CharField(max_length=150, blank=True)
    recruiter_email = models.EmailField(blank=True)

    verification_status = models.CharField(
        max_length=25,
        choices=VerificationStatus.choices,
        default=VerificationStatus.ANALYZED,
        db_index=True,
    )
    risk_score = models.PositiveSmallIntegerField(default=0)
    risk_band = models.CharField(
        max_length=20,
        choices=RiskBand.choices,
        default=RiskBand.LOW,
    )
    risk_signals_json = models.JSONField(default=list, blank=True)
    verification_checklist_json = models.JSONField(default=list, blank=True)
    recommended_action = models.CharField(max_length=255, blank=True)

    duplicate_status = models.CharField(
        max_length=25,
        choices=DuplicateStatus.choices,
        default=DuplicateStatus.NONE,
        db_index=True,
    )
    duplicate_matches_json = models.JSONField(default=list, blank=True)

    hr_decision_notes = models.TextField(blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    is_demo_sample = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["candidate", "verification_status"]),
            models.Index(fields=["company", "verification_status"]),
            models.Index(fields=["candidate", "-created_at"]),
        ]

    @property
    def primary_document(self):
        return self.documents.order_by("-created_at").first()

    @property
    def has_active_passport(self) -> bool:
        passport = getattr(self, "passport", None)
        return bool(passport and passport.is_currently_valid)

    def __str__(self) -> str:
        label = self.extracted_company_name or (self.company.name if self.company else "Unknown Company")
        return f"Offer #{self.id} - {label} ({self.verification_status})"


class OfferDocument(models.Model):
    """Private stored offer PDF, SHA-256 fingerprint, and extracted intelligence."""

    offer = models.ForeignKey(
        Offer,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    private_file = models.FileField(
        storage=private_storage,
        upload_to="offers/%Y/%m/",
    )
    original_filename = models.CharField(max_length=255)
    safe_filename = models.CharField(max_length=255)
    file_size = models.PositiveIntegerField()
    mime_type = models.CharField(max_length=100, default="application/pdf")
    sha256_hash = models.CharField(max_length=64, db_index=True)
    page_count = models.PositiveIntegerField(default=0)
    extraction_method = models.CharField(max_length=30, default="PYMUPDF")
    extraction_confidence = models.CharField(max_length=20, default="MEDIUM")
    extracted_text = models.TextField(blank=True)
    normalized_text = models.TextField(blank=True)
    extracted_fields_json = models.JSONField(default=dict, blank=True)
    consistency_checks_json = models.JSONField(default=list, blank=True)
    pdf_metadata_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["offer", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.original_filename} ({self.sha256_hash[:12]}...)"


class VerificationEvent(models.Model):
    """Timeline of automated checks, HR requests, issuer decisions, and passport actions."""

    class EventType(models.TextChoices):
        DOCUMENT_ANALYZED = "DOCUMENT_ANALYZED", "Document Intelligence Analyzed"
        DUPLICATE_FLAGGED = "DUPLICATE_FLAGGED", "Duplicate Alert Recorded"
        HR_REQUESTED = "HR_REQUESTED", "Issuer Verification Requested"
        HR_CONFIRMED = "HR_CONFIRMED", "Authorized HR Confirmed Offer"
        HR_DISPUTED = "HR_DISPUTED", "Authorized HR Disputed Offer"
        ADMIN_REVIEWED = "ADMIN_REVIEWED", "Administrator Reviewed Offer"
        PASSPORT_ISSUED = "PASSPORT_ISSUED", "Digital Offer Passport Issued"
        PASSPORT_REVOKED = "PASSPORT_REVOKED", "Digital Offer Passport Revoked"

    offer = models.ForeignKey(
        Offer,
        on_delete=models.CASCADE,
        related_name="verification_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="verification_events",
    )
    actor_role = models.CharField(max_length=30, blank=True)
    event_type = models.CharField(
        max_length=30,
        choices=EventType.choices,
        db_index=True,
    )
    summary = models.CharField(max_length=255)
    notes = models.TextField(blank=True)
    details_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["offer", "event_type"]),
            models.Index(fields=["offer", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} on Offer #{self.offer_id}"


class OfferPassport(models.Model):
    """Cryptographically signed, QR-verifiable Digital Offer Passport issued after HR confirmation."""

    class ConfirmationStatus(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Issuer Confirmed"
        REVOKED = "REVOKED", "Revoked"
        EXPIRED = "EXPIRED", "Expired"

    offer = models.OneToOneField(
        Offer,
        on_delete=models.CASCADE,
        related_name="passport",
    )
    passport_id = models.CharField(max_length=32, unique=True, db_index=True)
    verification_token = models.CharField(max_length=64, unique=True, db_index=True)
    issuing_company_name = models.CharField(max_length=200)
    issuing_company_cin = models.CharField(max_length=21, blank=True)
    hr_verifier_name = models.CharField(max_length=150)
    hr_verifier_role = models.CharField(max_length=120, default="Authorized HR Representative")
    issuer_confirmation_status = models.CharField(
        max_length=20,
        choices=ConfirmationStatus.choices,
        default=ConfirmationStatus.CONFIRMED,
        db_index=True,
    )
    document_fingerprint = models.CharField(max_length=64)
    receipt_payload_json = models.JSONField(default=dict)
    cryptographic_signature = models.TextField()
    signature_algorithm = models.CharField(max_length=40, default="Ed25519")
    key_id = models.CharField(max_length=40, default="offertrust-ed25519-v1")
    qr_image = models.FileField(
        storage=private_storage,
        upload_to="passports/qr/",
        blank=True,
    )
    issued_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.TextField(blank=True)
    verification_count = models.PositiveIntegerField(default=0)
    last_verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-issued_at"]

    @property
    def is_expired(self) -> bool:
        from django.utils import timezone

        return timezone.now() > self.expires_at

    @property
    def effective_status(self) -> str:
        if self.issuer_confirmation_status == self.ConfirmationStatus.REVOKED:
            return self.ConfirmationStatus.REVOKED
        if self.is_expired:
            return self.ConfirmationStatus.EXPIRED
        return self.issuer_confirmation_status

    @property
    def is_currently_valid(self) -> bool:
        return self.effective_status == self.ConfirmationStatus.CONFIRMED

    def __str__(self) -> str:
        return f"{self.passport_id} ({self.effective_status})"
