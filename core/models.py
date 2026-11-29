"""Core identity, company, HR authority, audit, and notification models."""
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user account with explicit recruitment trust role."""

    class Role(models.TextChoices):
        CANDIDATE = "CANDIDATE", "Candidate"
        HR = "HR", "HR Representative"
        COMPANY = "COMPANY", "Company Representative"
        ADMIN = "ADMIN", "Platform Administrator"

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CANDIDATE,
        db_index=True,
    )
    phone = models.CharField(max_length=20, blank=True)
    is_demo_account = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        if not self.username and self.email:
            self.username = self.email
        if self.is_superuser and self.role != self.Role.ADMIN:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def display_name(self) -> str:
        return self.full_name or self.get_full_name() or self.email or self.username

    def __str__(self) -> str:
        return f"{self.display_name} ({self.role})"


class CandidateProfile(models.Model):
    """Additional profile details for candidate accounts."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="candidate_profile",
    )
    headline = models.CharField(max_length=180, blank=True)
    location = models.CharField(max_length=120, blank=True)
    institution_or_college = models.CharField(max_length=180, blank=True)
    dpdp_consent_acknowledged = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"CandidateProfile({self.user.email})"


class Company(models.Model):
    """Registered company identity with CIN and verification state."""

    class VerificationStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Verification"
        VERIFIED = "VERIFIED", "Verified Identity"
        DISPUTED = "DISPUTED", "Disputed / Under Review"
        SUSPENDED = "SUSPENDED", "Suspended"

    name = models.CharField(max_length=200, db_index=True)
    legal_name = models.CharField(max_length=255, blank=True)
    cin_number = models.CharField(max_length=21, blank=True, db_index=True)
    official_domain = models.CharField(max_length=150, db_index=True)
    website = models.URLField(blank=True)
    headquarters = models.CharField(max_length=200, blank=True)
    industry = models.CharField(max_length=120, blank=True)
    owner = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="managed_companies",
    )
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING,
        db_index=True,
    )
    mca_check_status = models.CharField(max_length=40, default="NOT_CHECKED")
    mca_details_json = models.JSONField(default=dict, blank=True)
    verified_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="verified_companies",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_notes = models.TextField(blank=True)
    is_demo_company = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Companies"
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if self.official_domain:
            self.official_domain = self.official_domain.strip().lower().lstrip("@")
        if self.cin_number:
            self.cin_number = self.cin_number.strip().upper()
        super().save(*args, **kwargs)

    @property
    def is_verified(self) -> bool:
        return self.verification_status == self.VerificationStatus.VERIFIED

    def __str__(self) -> str:
        return f"{self.name} ({self.verification_status})"


class HRProfile(models.Model):
    """Company-authorized HR representative membership."""

    class AuthorityStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Company Approval"
        AUTHORIZED = "AUTHORIZED", "Authorized HR Issuer"
        REVOKED = "REVOKED", "Authority Revoked"

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="hr_profile",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="hr_members",
    )
    employee_id = models.CharField(max_length=60, blank=True)
    official_email = models.EmailField(db_index=True)
    designation = models.CharField(max_length=120, default="HR Representative")
    department = models.CharField(max_length=120, default="Talent Acquisition")
    authority_status = models.CharField(
        max_length=20,
        choices=AuthorityStatus.choices,
        default=AuthorityStatus.PENDING,
        db_index=True,
    )
    authorized_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="authorized_hr_profiles",
    )
    authorized_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "authority_status"]),
        ]

    def save(self, *args, **kwargs):
        if self.official_email:
            self.official_email = self.official_email.strip().lower()
        super().save(*args, **kwargs)

    @property
    def email_domain(self) -> str:
        return self.official_email.split("@")[-1].lower() if "@" in self.official_email else ""

    @property
    def is_authorized(self) -> bool:
        return (
            self.authority_status == self.AuthorityStatus.AUTHORIZED
            and self.company.is_verified
            and self.email_domain == self.company.official_domain
        )

    def __str__(self) -> str:
        return f"{self.user.display_name} - {self.company.name} ({self.authority_status})"


class AuditEvent(models.Model):
    """Immutable audit trail for sensitive platform actions and document access."""

    actor = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    actor_email = models.CharField(max_length=254, blank=True)
    actor_role = models.CharField(max_length=30, blank=True)
    action = models.CharField(max_length=80, db_index=True)
    target_model = models.CharField(max_length=80, db_index=True)
    target_id = models.CharField(max_length=64, blank=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    summary = models.CharField(max_length=255)
    metadata_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["target_model", "target_id"]),
            models.Index(fields=["actor", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {self.action}: {self.summary}"


class Notification(models.Model):
    """In-app notifications for workflow transitions and alerts."""

    class Level(models.TextChoices):
        INFO = "INFO", "Info"
        SUCCESS = "SUCCESS", "Success"
        WARNING = "WARNING", "Warning"
        DANGER = "DANGER", "Danger"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    title = models.CharField(max_length=160)
    message = models.TextField()
    link_url = models.CharField(max_length=255, blank=True)
    level = models.CharField(max_length=20, choices=Level.choices, default=Level.INFO)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_read"]),
            models.Index(fields=["user", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.user.email}: {self.title}"
