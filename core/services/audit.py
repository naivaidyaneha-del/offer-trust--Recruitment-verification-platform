"""Audit logging, notifications, hashing, and safe filename helpers."""
import hashlib
import os
import uuid
from django.utils.text import get_valid_filename

from core.models import AuditEvent, Notification
from core.permissions import get_client_ip


def compute_sha256_bytes(data: bytes) -> str:
    """Return lowercase hexadecimal SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def build_safe_filename(original_name: str) -> str:
    """Create a collision-free sanitized filename preserving safe extension."""
    base_name = os.path.basename(original_name or "document.pdf")
    cleaned = get_valid_filename(base_name)
    if not cleaned:
        cleaned = "document.pdf"
    stem, ext = os.path.splitext(cleaned)
    return f"{uuid.uuid4().hex[:12]}_{stem[:80]}{ext.lower()}"


def record_audit_event(
    *,
    action: str,
    target_model: str,
    target_id: str | int = "",
    summary: str = "",
    actor=None,
    request=None,
    metadata: dict | None = None,
) -> AuditEvent:
    """Persist an immutable audit log entry."""
    user = actor
    if user is None and request is not None and getattr(request, "user", None) and request.user.is_authenticated:
        user = request.user

    return AuditEvent.objects.create(
        actor=user,
        actor_email=getattr(user, "email", "") if user else "",
        actor_role=getattr(user, "role", "SYSTEM") if user else "ANONYMOUS",
        action=action,
        target_model=target_model,
        target_id=str(target_id) if target_id != "" else "",
        ip_address=get_client_ip(request),
        summary=summary[:255],
        metadata_json=metadata or {},
    )


def notify_user(
    user,
    *,
    title: str,
    message: str,
    link_url: str = "",
    level: str = Notification.Level.INFO,
) -> Notification | None:
    """Create an in-app notification for a target user."""
    if user is None:
        return None
    return Notification.objects.create(
        user=user,
        title=title[:160],
        message=message,
        link_url=link_url[:255],
        level=level,
    )
