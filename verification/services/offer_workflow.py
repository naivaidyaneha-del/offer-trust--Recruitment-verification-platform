"""End-to-end offer analysis, HR confirmation, and passport/vault orchestration."""
import datetime
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from rapidfuzz import fuzz

from core.models import Company, HRProfile, Notification
from core.services.audit import build_safe_filename, notify_user, record_audit_event
from vault.models import CompensationRecord
from verification.models import Offer, OfferDocument, VerificationEvent
from verification.services.duplicate_detector import analyze_duplicates
from verification.services.offer_intelligence import extract_offer_intelligence, validate_pdf_upload
from verification.services.passport_service import issue_offer_passport, revoke_offer_passport
from verification.services.risk_engine import evaluate_offer_risk


def match_company_for_offer(company_name: str, recruiter_email: str) -> Company | None:
    """Match an extracted offer to a registered Company by corporate domain or strong name match."""
    email = (recruiter_email or "").strip().lower()
    if "@" in email:
        domain = email.split("@")[-1]
        by_domain = Company.objects.filter(official_domain__iexact=domain).first()
        if by_domain:
            return by_domain

    cleaned_name = (company_name or "").strip().lower()
    if not cleaned_name:
        return None

    best_company = None
    best_score = 0.0
    for company in Company.objects.all():
        score = max(
            fuzz.token_sort_ratio(cleaned_name, company.name.lower()),
            fuzz.token_sort_ratio(cleaned_name, (company.legal_name or "").lower()),
        )
        if score >= 85.0 and score > best_score:
            best_score = score
            best_company = company
    return best_company


@transaction.atomic
def process_uploaded_offer(
    *,
    candidate_user,
    uploaded_file,
    selected_company: Company | None = None,
    is_demo_sample: bool = False,
    request=None,
) -> Offer:
    """Validate, privately store, extract intelligence, detect duplicates, and score offer risk."""
    pdf_bytes = validate_pdf_upload(uploaded_file)
    intelligence = extract_offer_intelligence(
        pdf_bytes,
        original_filename=uploaded_file.name,
        candidate_name_hint=candidate_user.display_name,
    )
    fields = intelligence["fields"]

    matched_company = selected_company or match_company_for_offer(
        fields.get("company_name", ""),
        fields.get("recruiter_email", ""),
    )

    ctc_numeric = None
    if fields.get("annual_ctc_numeric"):
        ctc_numeric = Decimal(fields["annual_ctc_numeric"])

    offer_date = (
        datetime.date.fromisoformat(fields["offer_date"]) if fields.get("offer_date") else None
    )
    joining_date = (
        datetime.date.fromisoformat(fields["joining_date"]) if fields.get("joining_date") else None
    )

    offer = Offer.objects.create(
        candidate=candidate_user,
        company=matched_company,
        extracted_company_name=fields.get("company_name") or (matched_company.name if matched_company else ""),
        candidate_name=fields.get("candidate_name") or "",
        job_designation=fields.get("job_designation") or "",
        annual_ctc_raw=fields.get("annual_ctc_raw") or "",
        annual_ctc_numeric=ctc_numeric,
        currency=fields.get("currency") or "INR",
        offer_date=offer_date,
        joining_date=joining_date,
        offer_reference_number=fields.get("offer_reference_number") or "",
        recruiter_name=fields.get("recruiter_name") or "",
        recruiter_email=fields.get("recruiter_email") or "",
        is_demo_sample=is_demo_sample,
    )

    safe_name = build_safe_filename(uploaded_file.name)
    offer_doc = OfferDocument(
        offer=offer,
        original_filename=uploaded_file.name[:255],
        safe_filename=safe_name[:255],
        file_size=len(pdf_bytes),
        mime_type="application/pdf",
        sha256_hash=intelligence["sha256_hash"],
        page_count=intelligence["page_count"],
        extraction_method=intelligence["extraction_method"],
        extraction_confidence=intelligence["extraction_confidence"],
        extracted_text=intelligence["extracted_text"],
        normalized_text=intelligence["normalized_text"],
        extracted_fields_json={
            "fields": fields,
            "field_status": intelligence["field_status"],
            "fee_indicators": intelligence["fee_indicators"],
            "ocr_note": intelligence["ocr_note"],
        },
        consistency_checks_json=intelligence["consistency_checks"],
        pdf_metadata_json=intelligence["pdf_metadata"],
    )
    offer_doc.private_file.save(safe_name, ContentFile(pdf_bytes), save=True)

    duplicate_report = analyze_duplicates(offer, intelligence["sha256_hash"], intelligence["normalized_text"])
    risk_report = evaluate_offer_risk(offer, intelligence, duplicate_report)

    offer.duplicate_status = duplicate_report["duplicate_status"]
    offer.duplicate_matches_json = duplicate_report["matches"]
    offer.risk_score = risk_report["risk_score"]
    offer.risk_band = risk_report["risk_band"]
    offer.risk_signals_json = risk_report["signals"]
    offer.verification_checklist_json = risk_report["checklist"]
    offer.recommended_action = risk_report["recommended_action"]
    offer.verification_status = (
        Offer.VerificationStatus.NEEDS_REVIEW
        if risk_report["risk_score"] >= 30
        else Offer.VerificationStatus.ANALYZED
    )
    offer.save()

    VerificationEvent.objects.create(
        offer=offer,
        actor=candidate_user,
        actor_role=candidate_user.role,
        event_type=VerificationEvent.EventType.DOCUMENT_ANALYZED,
        summary=(
            f"Automated analysis completed: Risk {risk_report['risk_score']}/100 ({risk_report['risk_band']}), "
            f"SHA-256 {intelligence['sha256_hash'][:12]}..."
        ),
        details_json={"extraction_confidence": intelligence["extraction_confidence"]},
    )

    if duplicate_report["total_alerts"] > 0:
        VerificationEvent.objects.create(
            offer=offer,
            actor=candidate_user,
            actor_role="SYSTEM",
            event_type=VerificationEvent.EventType.DUPLICATE_FLAGGED,
            summary=f"Separate duplicate check flagged {duplicate_report['total_alerts']} matching record(s).",
            details_json={"duplicate_status": duplicate_report["duplicate_status"]},
        )

    record_audit_event(
        action="OFFER_UPLOADED_ANALYZED",
        target_model="Offer",
        target_id=offer.id,
        summary=f"Uploaded and analyzed '{uploaded_file.name}' (SHA-256: {intelligence['sha256_hash'][:12]}...)",
        actor=candidate_user,
        request=request,
        metadata={"risk_score": risk_report["risk_score"], "duplicate_status": duplicate_report["duplicate_status"]},
    )
    return offer


@transaction.atomic
def request_hr_verification(
    offer: Offer,
    *,
    actor,
    target_company: Company | None = None,
    notes: str = "",
    request=None,
) -> Offer:
    """Route an offer to a verified company's authorized HR queue for confirmation."""
    if target_company is not None:
        offer.company = target_company

    if offer.company is None:
        raise ValueError("Please select a registered company before requesting HR confirmation.")

    offer.verification_status = Offer.VerificationStatus.PENDING_HR
    offer.save(update_fields=["company", "verification_status", "updated_at"])

    VerificationEvent.objects.create(
        offer=offer,
        actor=actor,
        actor_role=getattr(actor, "role", "CANDIDATE"),
        event_type=VerificationEvent.EventType.HR_REQUESTED,
        summary=f"Verification request sent to {offer.company.name} authorized HR.",
        notes=notes,
    )

    authorized_hrs = HRProfile.objects.select_related("user").filter(
        company=offer.company,
        authority_status=HRProfile.AuthorityStatus.AUTHORIZED,
    )
    for hr in authorized_hrs:
        notify_user(
            hr.user,
            title=f"New Offer Verification Request (#{offer.id})",
            message=f"{offer.candidate_name or offer.candidate.display_name} requested HR confirmation for {offer.job_designation or 'role'}.",
            link_url=reverse("verification:offer_detail", kwargs={"offer_id": offer.id}),
            level=Notification.Level.INFO,
        )

    record_audit_event(
        action="HR_VERIFICATION_REQUESTED",
        target_model="Offer",
        target_id=offer.id,
        summary=f"Requested HR verification from {offer.company.name} for Offer #{offer.id}",
        actor=actor,
        request=request,
    )
    return offer


@transaction.atomic
def hr_confirm_offer(
    offer: Offer,
    *,
    hr_profile: HRProfile,
    notes: str = "",
    base_url: str = "",
    request=None,
):
    """Confirm an offer as an authorized HR representative, issue passport, and sync Salary Vault."""
    if not hr_profile.is_authorized:
        raise PermissionError("Your HR authority is not currently authorized or your company is unverified.")
    if offer.company_id != hr_profile.company_id:
        raise PermissionError("You can only verify offers belonging to your own company.")

    now = timezone.now()
    offer.assigned_hr = hr_profile
    offer.verification_status = Offer.VerificationStatus.VERIFIED
    offer.hr_decision_notes = notes.strip()
    offer.verified_at = now

    primary_doc = offer.primary_document
    intelligence = {
        "fee_indicators": (primary_doc.extracted_fields_json or {}).get("fee_indicators", []) if primary_doc else [],
        "consistency_checks": primary_doc.consistency_checks_json if primary_doc else [],
    }
    duplicate_report = {"total_alerts": len(offer.duplicate_matches_json or [])}
    risk_report = evaluate_offer_risk(offer, intelligence, duplicate_report)

    offer.risk_score = risk_report["risk_score"]
    offer.risk_band = risk_report["risk_band"]
    offer.risk_signals_json = risk_report["signals"]
    offer.verification_checklist_json = risk_report["checklist"]
    offer.recommended_action = risk_report["recommended_action"]
    offer.save()

    passport = issue_offer_passport(offer, hr_profile, base_url=base_url)

    CompensationRecord.objects.update_or_create(
        offer=offer,
        defaults={
            "candidate": offer.candidate,
            "company_name": hr_profile.company.name,
            "job_role": offer.job_designation or "Specified Role",
            "annual_ctc_display": offer.annual_ctc_raw or "Confirmed by Issuer",
            "annual_ctc_numeric": offer.annual_ctc_numeric,
            "currency": offer.currency,
            "joining_date": offer.joining_date,
            "employer_confirmed": True,
            "confirmed_at": now,
        },
    )

    VerificationEvent.objects.create(
        offer=offer,
        actor=hr_profile.user,
        actor_role=hr_profile.user.role,
        event_type=VerificationEvent.EventType.HR_CONFIRMED,
        summary=f"Confirmed by authorized HR {hr_profile.user.display_name} ({hr_profile.company.name}).",
        notes=notes,
    )
    VerificationEvent.objects.create(
        offer=offer,
        actor=hr_profile.user,
        actor_role=hr_profile.user.role,
        event_type=VerificationEvent.EventType.PASSPORT_ISSUED,
        summary=f"Generated signed Digital Offer Passport {passport.passport_id}.",
        details_json={"passport_id": passport.passport_id, "key_id": passport.key_id},
    )

    record_audit_event(
        action="OFFER_CONFIRMED_PASSPORT_ISSUED",
        target_model="OfferPassport",
        target_id=passport.passport_id,
        summary=f"HR {hr_profile.user.email} confirmed Offer #{offer.id} and issued {passport.passport_id}",
        actor=hr_profile.user,
        request=request,
    )
    notify_user(
        offer.candidate,
        title=f"Offer Verified! Passport {passport.passport_id} Ready",
        message=f"{hr_profile.company.name} confirmed your offer and generated your QR Digital Offer Passport.",
        link_url=reverse("verification:passport_detail", kwargs={"passport_id": passport.passport_id}),
        level=Notification.Level.SUCCESS,
    )
    return passport


@transaction.atomic
def hr_dispute_offer(
    offer: Offer,
    *,
    hr_profile: HRProfile,
    notes: str,
    request=None,
) -> Offer:
    """Dispute or reject an offer that the authorized HR states was not issued by their company."""
    if not hr_profile.is_authorized:
        raise PermissionError("Only authorized HR representatives may dispute offers for their company.")
    if offer.company_id != hr_profile.company_id:
        raise PermissionError("You can only act on offers referencing your company.")

    offer.assigned_hr = hr_profile
    offer.verification_status = Offer.VerificationStatus.DISPUTED
    offer.hr_decision_notes = notes.strip() or "Disputed by authorized HR representative."
    offer.save(update_fields=["assigned_hr", "verification_status", "hr_decision_notes", "updated_at"])

    existing_passport = getattr(offer, "passport", None)
    if existing_passport and existing_passport.is_currently_valid:
        revoke_offer_passport(
            existing_passport,
            actor=hr_profile.user,
            reason=f"Underlying offer disputed by HR: {offer.hr_decision_notes}",
            request=request,
        )

    VerificationEvent.objects.create(
        offer=offer,
        actor=hr_profile.user,
        actor_role=hr_profile.user.role,
        event_type=VerificationEvent.EventType.HR_DISPUTED,
        summary=f"Disputed by authorized HR {hr_profile.user.display_name} ({hr_profile.company.name}).",
        notes=offer.hr_decision_notes,
    )
    record_audit_event(
        action="OFFER_DISPUTED_BY_HR",
        target_model="Offer",
        target_id=offer.id,
        summary=f"HR {hr_profile.user.email} disputed Offer #{offer.id}",
        actor=hr_profile.user,
        request=request,
        metadata={"notes": offer.hr_decision_notes},
    )
    notify_user(
        offer.candidate,
        title=f"Offer Disputed by {hr_profile.company.name}",
        message=f"Authorized HR reported this offer could not be confirmed: {offer.hr_decision_notes}",
        link_url=reverse("verification:offer_detail", kwargs={"offer_id": offer.id}),
        level=Notification.Level.DANGER,
    )
    return offer
