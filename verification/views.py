"""Offer upload, verification result, private PDF download, HR decisions, and QR passport views."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Company, HRProfile, User
from core.permissions import role_required
from core.services.audit import record_audit_event
from verification.forms import OfferUploadForm, RequestHRVerificationForm
from verification.models import Offer, OfferDocument, OfferPassport
from verification.services.offer_workflow import (
    hr_confirm_offer,
    hr_dispute_offer,
    process_uploaded_offer,
    request_hr_verification,
)
from verification.services.passport_service import (
    revoke_offer_passport,
    verify_passport_signature,
)
from verification.services.risk_engine import RISK_DISCLAIMER


def _user_can_access_offer(user, offer: Offer) -> bool:
    """Enforce strict access control for private offer details and PDFs."""
    if not user or not user.is_authenticated:
        return False
    if user.role == User.Role.ADMIN or user.is_superuser:
        return True
    if offer.candidate_id == user.id:
        return True
    if offer.company_id:
        if offer.company.owner_id == user.id:
            return True
        hr_profile = getattr(user, "hr_profile", None)
        if hr_profile and hr_profile.company_id == offer.company_id:
            return True
    return False


@role_required(User.Role.CANDIDATE, User.Role.ADMIN)
def upload_offer_view(request):
    """Upload an offer PDF and run document intelligence, duplicate detection, and risk analysis."""
    form = OfferUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            offer = process_uploaded_offer(
                candidate_user=request.user,
                uploaded_file=form.cleaned_data["offer_pdf"],
                selected_company=form.cleaned_data.get("company"),
                request=request,
            )
            messages.success(
                request,
                f"Offer #{offer.id} analyzed cleanly. Review extracted fields, duplicate status, and risk indicators below.",
            )
            return redirect("verification:offer_detail", offer_id=offer.id)
        except ValueError as exc:
            form.add_error("offer_pdf", str(exc))

    return render(request, "verification/upload_offer.html", {"form": form})


@login_required
def offer_detail_view(request, offer_id: int):
    """Explainable Verification Result page showing extraction, duplicates, risk breakdown, and HR actions."""
    offer = get_object_or_404(
        Offer.objects.select_related("candidate", "company", "assigned_hr__user", "passport"),
        id=offer_id,
    )
    if not _user_can_access_offer(request.user, offer):
        raise PermissionDenied("You are not authorized to inspect this offer record.")

    primary_doc = offer.primary_document
    extracted_meta = (primary_doc.extracted_fields_json or {}) if primary_doc else {}
    field_status = extracted_meta.get("field_status", {})
    fee_indicators = extracted_meta.get("fee_indicators", [])
    consistency_checks = primary_doc.consistency_checks_json if primary_doc else []
    events = offer.verification_events.select_related("actor").all()

    request_hr_form = RequestHRVerificationForm(
        initial={"company": offer.company_id if offer.company and offer.company.is_verified else None}
    )

    hr_profile = getattr(request.user, "hr_profile", None)
    can_hr_decide = bool(
        hr_profile
        and hr_profile.is_authorized
        and offer.company_id == hr_profile.company_id
        and offer.verification_status != Offer.VerificationStatus.VERIFIED
    )

    passport = getattr(offer, "passport", None)
    passport_verification = verify_passport_signature(passport) if passport else None

    return render(
        request,
        "verification/offer_detail.html",
        {
            "offer": offer,
            "primary_doc": primary_doc,
            "field_status": field_status,
            "fee_indicators": fee_indicators,
            "consistency_checks": consistency_checks,
            "events": events,
            "request_hr_form": request_hr_form,
            "can_hr_decide": can_hr_decide,
            "risk_disclaimer": RISK_DISCLAIMER,
            "passport": passport,
            "passport_verification": passport_verification,
        },
    )


@login_required
@require_POST
def request_hr_verification_view(request, offer_id: int):
    """Allow candidate to route their offer to a verified company's authorized HR queue."""
    offer = get_object_or_404(Offer, id=offer_id)
    if offer.candidate_id != request.user.id and request.user.role != User.Role.ADMIN:
        raise PermissionDenied("Only the candidate owner can request HR verification.")

    form = RequestHRVerificationForm(request.POST)
    if form.is_valid():
        try:
            request_hr_verification(
                offer,
                actor=request.user,
                target_company=form.cleaned_data["company"],
                notes=form.cleaned_data.get("notes", ""),
                request=request,
            )
            messages.success(
                request,
                f"Verification request sent to {form.cleaned_data['company'].name}'s authorized HR team.",
            )
        except ValueError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Please select a valid verified company.")
    return redirect("verification:offer_detail", offer_id=offer.id)


@role_required(User.Role.HR, User.Role.ADMIN)
@require_POST
def hr_decide_offer_view(request, offer_id: int):
    """Authorized HR confirms or disputes an offer, issuing a Digital Offer Passport on confirmation."""
    offer = get_object_or_404(Offer.objects.select_related("company", "candidate"), id=offer_id)
    hr_profile = HRProfile.objects.select_related("company", "user").filter(user=request.user).first()
    if hr_profile is None:
        raise PermissionDenied("An authorized HR profile is required to perform issuer verification.")

    decision = request.POST.get("decision")
    notes = request.POST.get("notes", "").strip()
    base_url = request.build_absolute_uri("/").rstrip("/")

    try:
        if decision == "confirm":
            passport = hr_confirm_offer(
                offer,
                hr_profile=hr_profile,
                notes=notes,
                base_url=base_url,
                request=request,
            )
            messages.success(
                request,
                f"Offer confirmed! Digital Offer Passport {passport.passport_id} has been issued and signed.",
            )
            return redirect("verification:passport_detail", passport_id=passport.passport_id)
        if decision == "dispute":
            hr_dispute_offer(offer, hr_profile=hr_profile, notes=notes, request=request)
            messages.warning(request, f"Offer #{offer.id} marked as DISPUTED by issuer.")
        else:
            messages.error(request, "Unknown HR decision action.")
    except PermissionError as exc:
        raise PermissionDenied(str(exc)) from exc

    return redirect("verification:offer_detail", offer_id=offer.id)


@login_required
def download_offer_document_view(request, doc_id: int):
    """Serve private offer PDF only to authorized owner/HR/Admin and record audit event."""
    doc = get_object_or_404(OfferDocument.objects.select_related("offer__company"), id=doc_id)
    if not _user_can_access_offer(request.user, doc.offer):
        raise PermissionDenied("You do not have permission to download this private offer document.")

    if not doc.private_file:
        raise Http404("Document file not available.")

    record_audit_event(
        action="OFFER_DOCUMENT_DOWNLOADED",
        target_model="OfferDocument",
        target_id=doc.id,
        summary=f"Downloaded private offer document '{doc.original_filename}' for Offer #{doc.offer_id}",
        actor=request.user,
        request=request,
    )
    return FileResponse(doc.private_file.open("rb"), as_attachment=True, filename=doc.original_filename)


@login_required
def passport_detail_view(request, passport_id: str):
    """Full Digital Offer Passport card with QR, cryptographic receipt, and revocation controls."""
    passport = get_object_or_404(
        OfferPassport.objects.select_related("offer__candidate", "offer__company"),
        passport_id=passport_id,
    )
    if not _user_can_access_offer(request.user, passport.offer):
        raise PermissionDenied("You are not authorized to view this private passport management page.")

    verification_info = verify_passport_signature(passport)
    public_verify_url = request.build_absolute_uri(
        f"/verify/{passport.verification_token}/"
    )

    hr_profile = getattr(request.user, "hr_profile", None)
    can_revoke = passport.effective_status == OfferPassport.ConfirmationStatus.CONFIRMED and (
        request.user.role == User.Role.ADMIN
        or request.user.is_superuser
        or (hr_profile and hr_profile.is_authorized and passport.offer.company_id == hr_profile.company_id)
    )

    return render(
        request,
        "verification/passport_detail.html",
        {
            "passport": passport,
            "verification_info": verification_info,
            "public_verify_url": public_verify_url,
            "can_revoke": can_revoke,
        },
    )


def passport_qr_image_view(request, passport_id: str):
    """Serve QR code PNG image (contains only public verification URL, zero private offer data)."""
    passport = get_object_or_404(OfferPassport, passport_id=passport_id)
    if not passport.qr_image:
        raise Http404("QR code not generated.")
    return FileResponse(passport.qr_image.open("rb"), content_type="image/png")


@login_required
@require_POST
def revoke_passport_view(request, passport_id: str):
    """Allow authorized company HR or Admin to revoke a Digital Offer Passport."""
    passport = get_object_or_404(OfferPassport.objects.select_related("offer__company"), passport_id=passport_id)
    hr_profile = getattr(request.user, "hr_profile", None)
    is_company_hr = bool(
        hr_profile and hr_profile.is_authorized and passport.offer.company_id == hr_profile.company_id
    )
    is_admin = request.user.role == User.Role.ADMIN or request.user.is_superuser
    if not (is_company_hr or is_admin):
        raise PermissionDenied("Only authorized HR for the issuing company or Admin can revoke this passport.")

    reason = request.POST.get("reason", "").strip() or "Revoked by authorized issuer."
    revoke_offer_passport(passport, actor=request.user, reason=reason, request=request)
    messages.warning(request, f"Passport {passport.passport_id} has been REVOKED.")
    return redirect("verification:passport_detail", passport_id=passport.passport_id)


def public_verify_landing_view(request):
    """Public passport lookup page by Passport ID or verification token."""
    query = request.GET.get("q", "").strip()
    if query:
        passport = OfferPassport.objects.filter(passport_id__iexact=query).first()
        if passport is None:
            passport = OfferPassport.objects.filter(verification_token=query).first()
        if passport is not None:
            return redirect("verification:public_verify_token", token=passport.verification_token)
        messages.error(request, f"No Digital Offer Passport matched '{query}'.")

    sample_passports = OfferPassport.objects.filter(
        issuer_confirmation_status=OfferPassport.ConfirmationStatus.CONFIRMED
    )[:3]
    return render(
        request,
        "verification/public_verify.html",
        {"passport": None, "verification_info": None, "query": query, "sample_passports": sample_passports},
    )


def public_verify_token_view(request, token: str):
    """
    Public QR verification endpoint displaying ONLY minimal non-sensitive issuer confirmation metadata.
    Never exposes candidate private details, salary, or raw offer documents.
    """
    passport = OfferPassport.objects.select_related("offer__company").filter(verification_token=token).first()
    if passport is None:
        return render(
            request,
            "verification/public_verify.html",
            {"passport": None, "verification_info": None, "not_found_token": token},
            status=404,
        )

    passport.verification_count += 1
    passport.last_verified_at = timezone.now()
    passport.save(update_fields=["verification_count", "last_verified_at"])

    verification_info = verify_passport_signature(passport)
    record_audit_event(
        action="PUBLIC_PASSPORT_VERIFIED",
        target_model="OfferPassport",
        target_id=passport.passport_id,
        summary=f"Public QR verification checked for {passport.passport_id} (valid={verification_info['is_currently_valid']})",
        actor=request.user if request.user.is_authenticated else None,
        request=request,
    )
    return render(
        request,
        "verification/public_verify.html",
        {"passport": passport, "verification_info": verification_info},
    )
