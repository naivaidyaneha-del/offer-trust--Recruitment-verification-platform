"""Cryptographic Digital Offer Passport issuance, Ed25519 signing, verification, and QR generation."""
import base64
import io
import json
import secrets
from datetime import timedelta
from pathlib import Path

import qrcode
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from django.conf import settings
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

from core.models import HRProfile, Notification
from core.services.audit import notify_user, record_audit_event
from verification.models import Offer, OfferPassport, VerificationEvent

PRIVATE_KEY_FILENAME = "offertrust_ed25519.pem"
PUBLIC_KEY_FILENAME = "offertrust_ed25519_pub.pem"
KEY_ID = "offertrust-ed25519-v1"


def _get_or_create_signing_keys() -> tuple[Ed25519PrivateKey, Ed25519PublicKey]:
    """Load or generate persistent Ed25519 signing keypair in private_keys directory."""
    keys_dir = Path(settings.PRIVATE_KEYS_ROOT)
    keys_dir.mkdir(parents=True, exist_ok=True)
    priv_path = keys_dir / PRIVATE_KEY_FILENAME
    pub_path = keys_dir / PUBLIC_KEY_FILENAME

    if priv_path.exists() and pub_path.exists():
        private_key = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
        public_key = serialization.load_pem_public_key(pub_path.read_bytes())
        return private_key, public_key

    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    priv_path.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    pub_path.write_bytes(
        public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    return private_key, public_key


def canonical_receipt_bytes(payload: dict) -> bytes:
    """Serialize receipt payload deterministically for signing and verification."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_receipt_payload(payload: dict) -> str:
    """Return Base64-encoded Ed25519 signature over canonical receipt JSON."""
    private_key, _ = _get_or_create_signing_keys()
    signature_bytes = private_key.sign(canonical_receipt_bytes(payload))
    return base64.b64encode(signature_bytes).decode("ascii")


def verify_passport_signature(passport: OfferPassport) -> dict:
    """Cryptographically verify the stored receipt signature using Ed25519 public key."""
    _, public_key = _get_or_create_signing_keys()
    signature_valid = False
    verification_note = "Signature verification failed."
    try:
        sig_bytes = base64.b64decode(passport.cryptographic_signature.encode("ascii"))
        public_key.verify(sig_bytes, canonical_receipt_bytes(passport.receipt_payload_json))
        signature_valid = True
        verification_note = "Ed25519 signature verified against Offer Trust public key."
    except (InvalidSignature, ValueError, TypeError):
        signature_valid = False
        verification_note = "Cryptographic signature does not match receipt payload — possible tampering."

    effective_status = passport.effective_status
    return {
        "passport_id": passport.passport_id,
        "issuing_company_name": passport.issuing_company_name,
        "issuing_company_cin": passport.issuing_company_cin,
        "hr_verifier_role": passport.hr_verifier_role,
        "effective_status": effective_status,
        "is_currently_valid": signature_valid and effective_status == OfferPassport.ConfirmationStatus.CONFIRMED,
        "signature_valid": signature_valid,
        "signature_algorithm": passport.signature_algorithm,
        "key_id": passport.key_id,
        "verification_note": verification_note,
        "issued_at": passport.issued_at,
        "expires_at": passport.expires_at,
        "revoked_at": passport.revoked_at,
        "revocation_reason": passport.revocation_reason,
        "document_fingerprint": passport.document_fingerprint,
        "verification_count": passport.verification_count,
    }


def _generate_qr_png_bytes(verification_url: str) -> bytes:
    """Render a crisp dark-navy QR code PNG linking to the public verification endpoint."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=3,
    )
    qr.add_data(verification_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0A192F", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_unique_passport_id() -> str:
    """Create a readable unique passport identifier."""
    year = timezone.now().year
    for _ in range(10):
        candidate = f"OT-PASS-{year}-{secrets.token_hex(3).upper()}"
        if not OfferPassport.objects.filter(passport_id=candidate).exists():
            return candidate
    return f"OT-PASS-{year}-{secrets.token_hex(5).upper()}"


def issue_offer_passport(
    offer: Offer,
    hr_profile: HRProfile,
    *,
    base_url: str = "",
    validity_days: int = 180,
) -> OfferPassport:
    """
    Generate or re-issue a signed Digital Offer Passport after authorized HR confirmation.
    Public receipt intentionally excludes private candidate details, salary, and raw PDF files.
    """
    if not hr_profile.is_authorized:
        raise PermissionError("Only an authorized HR representative of a verified company can issue an Offer Passport.")
    if offer.company_id != hr_profile.company_id:
        raise PermissionError("HR representative does not belong to the offer's issuing company.")

    primary_doc = offer.primary_document
    fingerprint = primary_doc.sha256_hash if primary_doc else ""
    now = timezone.now()
    expires_at = now + timedelta(days=validity_days)

    existing = getattr(offer, "passport", None)
    if existing and existing.issuer_confirmation_status == OfferPassport.ConfirmationStatus.CONFIRMED:
        return existing

    passport_id = existing.passport_id if existing else generate_unique_passport_id()
    verification_token = existing.verification_token if existing else secrets.token_urlsafe(24)

    receipt_payload = {
        "schema_version": "1.0",
        "passport_id": passport_id,
        "verification_token": verification_token,
        "issuing_company_name": hr_profile.company.name,
        "issuing_company_cin": hr_profile.company.cin_number or "Not Provided",
        "issuer_confirmation_status": OfferPassport.ConfirmationStatus.CONFIRMED,
        "hr_verifier_role": hr_profile.designation or "Authorized HR Representative",
        "document_fingerprint_sha256": fingerprint,
        "issued_at": now.replace(microsecond=0).isoformat(),
        "expires_at": expires_at.replace(microsecond=0).isoformat(),
    }
    signature_b64 = sign_receipt_payload(receipt_payload)

    effective_base = (base_url or settings.SITE_BASE_URL).rstrip("/")
    verify_path = reverse("verification:public_verify_token", kwargs={"token": verification_token})
    verification_url = f"{effective_base}{verify_path}"
    qr_bytes = _generate_qr_png_bytes(verification_url)

    defaults = {
        "passport_id": passport_id,
        "verification_token": verification_token,
        "issuing_company_name": hr_profile.company.name,
        "issuing_company_cin": hr_profile.company.cin_number,
        "hr_verifier_name": hr_profile.user.display_name,
        "hr_verifier_role": hr_profile.designation or "Authorized HR Representative",
        "issuer_confirmation_status": OfferPassport.ConfirmationStatus.CONFIRMED,
        "document_fingerprint": fingerprint,
        "receipt_payload_json": receipt_payload,
        "cryptographic_signature": signature_b64,
        "signature_algorithm": "Ed25519",
        "key_id": KEY_ID,
        "expires_at": expires_at,
        "revoked_at": None,
        "revocation_reason": "",
    }
    passport, _ = OfferPassport.objects.update_or_create(offer=offer, defaults=defaults)
    passport.qr_image.save(f"{passport_id}.png", ContentFile(qr_bytes), save=True)
    return passport


def revoke_offer_passport(
    passport: OfferPassport,
    *,
    actor,
    reason: str,
    request=None,
) -> OfferPassport:
    """Revoke an existing Digital Offer Passport and notify the candidate."""
    now = timezone.now()
    passport.issuer_confirmation_status = OfferPassport.ConfirmationStatus.REVOKED
    passport.revoked_at = now
    passport.revocation_reason = reason.strip() or "Revoked by authorized issuer/administrator."
    passport.save(update_fields=["issuer_confirmation_status", "revoked_at", "revocation_reason"])

    offer = passport.offer
    offer.verification_status = Offer.VerificationStatus.REVOKED
    offer.save(update_fields=["verification_status", "updated_at"])

    VerificationEvent.objects.create(
        offer=offer,
        actor=actor,
        actor_role=getattr(actor, "role", "SYSTEM"),
        event_type=VerificationEvent.EventType.PASSPORT_REVOKED,
        summary=f"Digital Offer Passport {passport.passport_id} revoked.",
        notes=passport.revocation_reason,
    )
    record_audit_event(
        action="PASSPORT_REVOKED",
        target_model="OfferPassport",
        target_id=passport.passport_id,
        summary=f"Revoked passport {passport.passport_id} for Offer #{offer.id}",
        actor=actor,
        request=request,
        metadata={"reason": passport.revocation_reason},
    )
    notify_user(
        offer.candidate,
        title=f"Offer Passport Revoked ({passport.passport_id})",
        message=f"Passport for {passport.issuing_company_name} was revoked: {passport.revocation_reason}",
        link_url=reverse("verification:offer_detail", kwargs={"offer_id": offer.id}),
        level=Notification.Level.DANGER,
    )
    return passport
