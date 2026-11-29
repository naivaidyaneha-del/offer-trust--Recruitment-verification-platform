"""Evidence-based fraud reporting, investigation, company response, and appeal workflows."""
import datetime
import secrets
from datetime import timedelta

from django.core.files.base import ContentFile
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from core.models import Company, Notification, User
from core.services.audit import build_safe_filename, compute_sha256_bytes, notify_user, record_audit_event
from trust_registry.models import Appeal, Evidence, FraudCase

ALLOWED_EVIDENCE_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".txt"}
MAX_EVIDENCE_BYTES = 10 * 1024 * 1024


def validate_evidence_upload(uploaded_file) -> tuple[bytes, str]:
    """Validate uploaded evidence file extension, size, and magic header."""
    if uploaded_file is None:
        raise ValueError("No evidence file provided.")
    filename = getattr(uploaded_file, "name", "") or ""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EVIDENCE_EXTENSIONS:
        raise ValueError("Evidence files must be PDF, PNG, JPG/JPEG, or TXT.")
    if uploaded_file.size == 0:
        raise ValueError("Evidence file is empty.")
    if uploaded_file.size > MAX_EVIDENCE_BYTES:
        raise ValueError("Evidence file exceeds 10 MB limit.")

    uploaded_file.seek(0)
    data = uploaded_file.read()
    uploaded_file.seek(0)

    if ext == ".pdf" and not data.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF signature in evidence file.")
    if ext == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG signature in evidence file.")
    if ext in {".jpg", ".jpeg"} and not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("Invalid JPEG signature in evidence file.")

    mime_map = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".txt": "text/plain",
    }
    return data, mime_map[ext]


def _generate_case_number() -> str:
    year = timezone.now().year
    for _ in range(10):
        candidate = f"OT-CASE-{year}-{secrets.token_hex(2).upper()}"
        if not FraudCase.objects.filter(case_number=candidate).exists():
            return candidate
    return f"OT-CASE-{year}-{secrets.token_hex(4).upper()}"


@transaction.atomic
def create_fraud_case(
    *,
    reporter,
    suspected_company_name: str,
    suspected_domain_or_email: str,
    category: str,
    title: str,
    description: str,
    offer=None,
    company: Company | None = None,
    evidence_file=None,
    evidence_description: str = "Initial supporting evidence",
    request=None,
) -> FraudCase:
    """Create an investigation-tracked allegation (never auto-published as a warning)."""
    if company is None and offer is not None and offer.company is not None:
        company = offer.company
    if company is None:
        company = Company.objects.filter(name__iexact=suspected_company_name.strip()).first()

    case = FraudCase.objects.create(
        case_number=_generate_case_number(),
        reporter=reporter,
        company=company,
        suspected_company_name=suspected_company_name.strip(),
        suspected_domain_or_email=suspected_domain_or_email.strip(),
        offer=offer,
        category=category,
        title=title.strip(),
        description=description.strip(),
        allegation_status=FraudCase.Status.REPORTED,
        public_warning_published=False,
    )

    if evidence_file is not None:
        add_evidence_to_case(
            case=case,
            uploader=reporter,
            uploaded_file=evidence_file,
            description=evidence_description,
            request=request,
        )

    admins = User.objects.filter(role=User.Role.ADMIN, is_active=True)
    for admin_user in admins:
        notify_user(
            admin_user,
            title=f"New Fraud Allegation ({case.case_number})",
            message=f"Reported against {case.suspected_company_name}: {case.title}",
            link_url=reverse("trust_registry:case_detail", kwargs={"case_id": case.id}),
            level=Notification.Level.WARNING,
        )

    record_audit_event(
        action="FRAUD_CASE_REPORTED",
        target_model="FraudCase",
        target_id=case.case_number,
        summary=f"Submitted allegation {case.case_number} regarding {case.suspected_company_name}",
        actor=reporter,
        request=request,
    )
    return case


@transaction.atomic
def add_evidence_to_case(
    *,
    case: FraudCase,
    uploader,
    uploaded_file,
    description: str,
    request=None,
) -> Evidence:
    """Attach privately stored, SHA-256 fingerprinted evidence to a fraud case."""
    data, mime_type = validate_evidence_upload(uploaded_file)
    sha256_hash = compute_sha256_bytes(data)
    safe_name = build_safe_filename(uploaded_file.name)

    evidence = Evidence(
        fraud_case=case,
        uploaded_by=uploader,
        original_filename=uploaded_file.name[:255],
        safe_filename=safe_name[:255],
        file_size=len(data),
        mime_type=mime_type,
        sha256_hash=sha256_hash,
        description=(description or "Supporting evidence").strip()[:255],
    )
    evidence.evidence_file.save(safe_name, ContentFile(data), save=True)

    record_audit_event(
        action="EVIDENCE_UPLOADED",
        target_model="Evidence",
        target_id=evidence.id,
        summary=f"Uploaded evidence '{evidence.original_filename}' (SHA-256: {sha256_hash[:12]}...) to {case.case_number}",
        actor=uploader,
        request=request,
    )
    return evidence


@transaction.atomic
def submit_company_response(
    *,
    case: FraudCase,
    responder,
    response_text: str,
    request=None,
) -> FraudCase:
    """Allow an affected company to submit an official explanation/response."""
    case.company_response = response_text.strip()
    case.company_responded_by = responder
    case.company_responded_at = timezone.now()
    if case.allegation_status == FraudCase.Status.AWAITING_COMPANY_RESPONSE:
        case.allegation_status = FraudCase.Status.UNDER_INVESTIGATION
    case.save()

    record_audit_event(
        action="COMPANY_RESPONDED_TO_CASE",
        target_model="FraudCase",
        target_id=case.case_number,
        summary=f"Company representative {responder.email} responded to {case.case_number}",
        actor=responder,
        request=request,
    )
    return case


@transaction.atomic
def admin_decide_case(
    *,
    case: FraudCase,
    admin_user,
    new_status: str,
    decision_notes: str,
    publish_warning: bool = False,
    public_warning_summary: str = "",
    review_days: int = 90,
    request=None,
) -> FraudCase:
    """Record an administrator's investigation decision and optionally publish a reviewed warning."""
    if admin_user.role != User.Role.ADMIN and not admin_user.is_superuser:
        raise PermissionError("Only administrators can issue investigation decisions.")

    case.assigned_admin = admin_user
    case.allegation_status = new_status
    case.investigation_decision = decision_notes.strip()

    if new_status == FraudCase.Status.RESOLVED_VERIFIED_WARNING and publish_warning:
        case.public_warning_published = True
        case.public_warning_summary = public_warning_summary.strip() or decision_notes.strip()
        case.warning_published_at = timezone.now()
        case.next_review_due_at = (timezone.now() + timedelta(days=review_days)).date()
    else:
        case.public_warning_published = False

    case.save()

    if new_status == FraudCase.Status.AWAITING_COMPANY_RESPONSE and case.company and case.company.owner:
        notify_user(
            case.company.owner,
            title=f"Company Explanation Requested ({case.case_number})",
            message=f"Admin requested your company's response regarding {case.title}.",
            link_url=reverse("trust_registry:case_detail", kwargs={"case_id": case.id}),
            level=Notification.Level.WARNING,
        )

    notify_user(
        case.reporter,
        title=f"Case Update ({case.case_number})",
        message=f"Investigation status updated to {case.get_allegation_status_display()}.",
        link_url=reverse("trust_registry:case_detail", kwargs={"case_id": case.id}),
        level=Notification.Level.INFO,
    )

    record_audit_event(
        action="ADMIN_CASE_DECISION",
        target_model="FraudCase",
        target_id=case.case_number,
        summary=f"Admin {admin_user.email} set {case.case_number} -> {new_status} (public_warning={case.public_warning_published})",
        actor=admin_user,
        request=request,
    )
    return case


@transaction.atomic
def submit_appeal(
    *,
    case: FraudCase,
    appellant,
    reason: str,
    supporting_notes: str = "",
    supporting_document=None,
    request=None,
) -> Appeal:
    """Allow an affected company or reporter to file an appeal for correction/re-review."""
    appeal = Appeal(
        fraud_case=case,
        appellant=appellant,
        reason=reason.strip(),
        supporting_notes=supporting_notes.strip(),
        status=Appeal.Status.SUBMITTED,
    )
    if supporting_document is not None:
        data, _ = validate_evidence_upload(supporting_document)
        appeal.supporting_doc_sha256 = compute_sha256_bytes(data)
        safe_name = build_safe_filename(supporting_document.name)
        appeal.supporting_document.save(safe_name, ContentFile(data), save=False)

    appeal.save()
    case.allegation_status = FraudCase.Status.APPEALED
    case.save(update_fields=["allegation_status", "updated_at"])

    record_audit_event(
        action="APPEAL_SUBMITTED",
        target_model="Appeal",
        target_id=appeal.id,
        summary=f"Appeal #{appeal.id} submitted for {case.case_number} by {appellant.email}",
        actor=appellant,
        request=request,
    )
    return appeal


@transaction.atomic
def admin_review_appeal(
    *,
    appeal: Appeal,
    admin_user,
    decision_status: str,
    review_decision: str,
    retract_public_warning: bool = False,
    request=None,
) -> Appeal:
    """Review an appeal and optionally retract/correct a published warning."""
    if admin_user.role != User.Role.ADMIN and not admin_user.is_superuser:
        raise PermissionError("Only administrators can review appeals.")

    appeal.status = decision_status
    appeal.reviewed_by = admin_user
    appeal.review_decision = review_decision.strip()
    appeal.reviewed_at = timezone.now()
    appeal.save()

    case = appeal.fraud_case
    if decision_status == Appeal.Status.ACCEPTED:
        if retract_public_warning:
            case.public_warning_published = False
        case.allegation_status = FraudCase.Status.CLOSED
        case.investigation_decision = (
            f"{case.investigation_decision}\n[Appeal #{appeal.id} Accepted]: {appeal.review_decision}".strip()
        )
    elif decision_status == Appeal.Status.REJECTED:
        case.allegation_status = (
            FraudCase.Status.RESOLVED_VERIFIED_WARNING
            if case.public_warning_published
            else FraudCase.Status.RESOLVED_UNSUBSTANTIATED
        )
    case.save()

    notify_user(
        appeal.appellant,
        title=f"Appeal #{appeal.id} {appeal.get_status_display()}",
        message=f"Decision on {case.case_number}: {appeal.review_decision}",
        link_url=reverse("trust_registry:case_detail", kwargs={"case_id": case.id}),
        level=Notification.Level.INFO,
    )
    record_audit_event(
        action="APPEAL_REVIEWED",
        target_model="Appeal",
        target_id=appeal.id,
        summary=f"Admin {admin_user.email} marked Appeal #{appeal.id} as {decision_status}",
        actor=admin_user,
        request=request,
        metadata={"retract_public_warning": retract_public_warning},
    )
    return appeal
