"""Privacy-first Salary Vault consent management and access control services."""
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from core.models import Notification
from core.services.audit import notify_user, record_audit_event
from vault.models import CompensationRecord, ConsentGrant

User = get_user_model()
VALID_FIELD_KEYS = {key for key, _ in ConsentGrant.ALLOWED_FIELDS}


@transaction.atomic
def create_consent_grant(
    *,
    candidate,
    compensation_record: CompensationRecord,
    recipient_email: str,
    recipient_organization: str,
    purpose: str,
    shared_fields: list[str],
    expiry_hours: int = 72,
    request=None,
) -> ConsentGrant:
    """Create an explicit, recipient-bound, time-limited compensation consent grant."""
    if compensation_record.candidate_id != candidate.id:
        raise PermissionError("You can only share your own verified compensation records.")
    if not compensation_record.employer_confirmed:
        raise PermissionError("Salary sharing is available only for employer-confirmed compensation.")

    cleaned_fields = [f for f in shared_fields if f in VALID_FIELD_KEYS]
    if not cleaned_fields:
        raise ValueError("Select at least one compensation field to share.")

    normalized_email = recipient_email.strip().lower()
    normalized_organization = recipient_organization.strip()
    normalized_purpose = purpose.strip()
    if not normalized_email:
        raise ValueError("Enter the authorized recipient email.")
    if not normalized_organization:
        raise ValueError("Enter the recipient organization.")
    if not normalized_purpose:
        raise ValueError("Enter a purpose for salary disclosure.")
    recipient_user = User.objects.filter(email__iexact=normalized_email).first()
    expires_at = timezone.now() + timedelta(hours=max(1, min(int(expiry_hours), 24 * 90)))
    token = secrets.token_urlsafe(24)

    grant = ConsentGrant.objects.create(
        compensation_record=compensation_record,
        candidate=candidate,
        recipient_user=recipient_user,
        recipient_email=normalized_email,
        recipient_organization=normalized_organization,
        purpose=normalized_purpose,
        shared_fields_json=cleaned_fields,
        access_token=token,
        expires_at=expires_at,
    )

    record_audit_event(
        action="CONSENT_GRANT_CREATED",
        target_model="ConsentGrant",
        target_id=grant.id,
        summary=f"Candidate granted salary access to {normalized_email} ({grant.recipient_organization})",
        actor=candidate,
        request=request,
        metadata={"shared_fields": cleaned_fields, "expires_at": expires_at.isoformat()},
    )
    if recipient_user:
        notify_user(
            recipient_user,
            title="Compensation Consent Shared With You",
            message=f"{candidate.display_name} granted time-limited access to selected compensation fields.",
            link_url=reverse("vault:consent_share_view", kwargs={"access_token": grant.access_token}),
            level=Notification.Level.INFO,
        )
    return grant


@transaction.atomic
def revoke_consent_grant(grant: ConsentGrant, *, actor, request=None) -> ConsentGrant:
    """Immediately revoke an active compensation consent grant."""
    if grant.candidate_id != actor.id and not actor.is_superuser:
        raise PermissionError("Only the candidate owner may revoke this consent grant.")

    if not grant.is_revoked:
        grant.is_revoked = True
        grant.revoked_at = timezone.now()
        grant.save(update_fields=["is_revoked", "revoked_at"])

        record_audit_event(
            action="CONSENT_GRANT_REVOKED",
            target_model="ConsentGrant",
            target_id=grant.id,
            summary=f"Revoked salary consent grant for {grant.recipient_email}",
            actor=actor,
            request=request,
        )
    return grant


def evaluate_consent_access(
    grant: ConsentGrant,
    *,
    viewer_user,
    request=None,
) -> tuple[bool, int, str, dict | None]:
    """
    Enforce server-side consent RBAC, expiry, revocation, and full access audit logging.
    Returns (allowed, http_status_code, reason_message, disclosed_payload_or_none).
    """
    if viewer_user is None or not viewer_user.is_authenticated:
        return False, 401, "Authentication required to access private compensation consent records.", None

    viewer_email = (viewer_user.email or "").strip().lower()
    is_owner = viewer_user.id == grant.candidate_id
    is_intended_recipient = viewer_email == grant.recipient_email.lower()

    if not (is_owner or is_intended_recipient):
        record_audit_event(
            action="CONSENT_ACCESS_DENIED_UNAUTHORIZED",
            target_model="ConsentGrant",
            target_id=grant.id,
            summary=f"Blocked unauthorized salary vault access attempt by {viewer_email}",
            actor=viewer_user,
            request=request,
        )
        return (
            False,
            403,
            f"Access denied: this consent grant is strictly restricted to {grant.recipient_email}.",
            None,
        )

    if grant.is_revoked:
        record_audit_event(
            action="CONSENT_ACCESS_DENIED_REVOKED",
            target_model="ConsentGrant",
            target_id=grant.id,
            summary=f"Blocked access to revoked consent grant #{grant.id}",
            actor=viewer_user,
            request=request,
        )
        return False, 403, "This consent grant has been revoked by the candidate.", None

    if grant.is_expired:
        record_audit_event(
            action="CONSENT_ACCESS_DENIED_EXPIRED",
            target_model="ConsentGrant",
            target_id=grant.id,
            summary=f"Blocked access to expired consent grant #{grant.id}",
            actor=viewer_user,
            request=request,
        )
        return False, 410, "This consent grant has expired and is no longer accessible.", None

    if is_intended_recipient:
        grant.access_count += 1
        grant.last_accessed_at = timezone.now()
        grant.save(update_fields=["access_count", "last_accessed_at"])
        notify_user(
            grant.candidate,
            title="Salary Consent Viewed",
            message=f"{viewer_email} ({grant.recipient_organization}) accessed your consented salary record.",
            link_url=reverse("vault:salary_vault"),
            level=Notification.Level.INFO,
        )

    record_audit_event(
        action="CONSENT_GRANT_ACCESSED",
        target_model="ConsentGrant",
        target_id=grant.id,
        summary=f"{viewer_email} viewed consented salary fields ({', '.join(grant.shared_fields_json)})",
        actor=viewer_user,
        request=request,
    )
    return True, 200, "Authorized consent access verified.", grant.extract_disclosed_payload()
