"""Transparent, explainable rule-based offer risk analysis engine."""
from core.models import Company, HRProfile
from verification.models import Offer

PUBLIC_WEBMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "yahoo.co.in",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "aol.com",
    "proton.me",
    "protonmail.com",
    "icloud.com",
    "rediffmail.com",
    "zoho.com",
}

# Compatibility exports used by the REST and Trust Advisor chat services.
FREE_WEBMAIL_DOMAINS = PUBLIC_WEBMAIL_DOMAINS
FEE_DEMAND_KEYWORDS = {
    "fee",
    "deposit",
    "payment",
    "upi",
    "registration",
    "training charge",
    "laptop fee",
}
SUSPICIOUS_PHRASES = {
    "pay before joining",
    "refundable deposit",
    "processing fee",
    "security deposit",
    "urgent",
    "send otp",
}

RISK_DISCLAIMER = (
    "Illustrative rule-based risk indicator — NOT a statistically calibrated fraud probability. "
    "Offer Trust never classifies an offer as fake solely from its risk score, and a low score "
    "never guarantees authenticity without authorized issuer HR confirmation."
)


def evaluate_offer_risk(
    offer: Offer,
    intelligence: dict,
    duplicate_report: dict,
) -> dict:
    """
    Evaluate explainable rule-based risk signals (0-100 cap).

    Rules & illustrative prototype weights:
    - Company not independently verified: +20
    - Recruiter email domain mismatch / public webmail / missing: +20
    - Request for recruitment payment: +25
    - HR representative not authorized / unconfirmed: +25
    - Important document information conflicts: +15
    """
    signals = []
    checklist = []
    score = 0

    company = offer.company
    is_company_verified = bool(company and company.is_verified)

    # 1. Company verification check (+20)
    if not is_company_verified:
        score += 20
        reason = (
            f"Company '{offer.extracted_company_name or 'Unspecified'}' is not yet verified in Offer Trust's company directory."
            if company is None
            else f"Company '{company.name}' currently has status '{company.get_verification_status_display()}'."
        )
        signals.append(
            {
                "code": "COMPANY_NOT_VERIFIED",
                "title": "Company not independently verified",
                "points": 20,
                "severity": "warning",
                "explanation": reason,
            }
        )
        checklist.append({"item": "Verified Issuing Company Identity", "status": "PENDING", "detail": reason})
    else:
        checklist.append(
            {
                "item": "Verified Issuing Company Identity",
                "status": "PASS",
                "detail": f"Matched verified company '{company.name}' (Domain: {company.official_domain}).",
            }
        )

    # 2. Recruiter email domain consistency (+20)
    recruiter_email = (offer.recruiter_email or "").strip().lower()
    email_domain = recruiter_email.split("@")[-1] if "@" in recruiter_email else ""
    domain_issue = None
    if not email_domain:
        domain_issue = "No official recruiter or HR email address was detected in the document."
    elif email_domain in PUBLIC_WEBMAIL_DOMAINS:
        domain_issue = (
            f"Recruiter email '{recruiter_email}' uses a public webmail provider ({email_domain}) "
            "instead of a verified corporate domain."
        )
    elif company and company.official_domain and email_domain != company.official_domain:
        domain_issue = (
            f"Email domain '{email_domain}' does not match registered company domain '{company.official_domain}'."
        )

    if domain_issue:
        score += 20
        signals.append(
            {
                "code": "RECRUITER_DOMAIN_MISMATCH",
                "title": "Recruiter email domain mismatch or missing",
                "points": 20,
                "severity": "danger" if email_domain in PUBLIC_WEBMAIL_DOMAINS or company else "warning",
                "explanation": domain_issue,
            }
        )
        checklist.append({"item": "Corporate Email Domain Consistency", "status": "WARN", "detail": domain_issue})
    else:
        checklist.append(
            {
                "item": "Corporate Email Domain Consistency",
                "status": "PASS",
                "detail": f"Recruiter email domain '{email_domain}' matches company domain.",
            }
        )

    # 3. Recruitment payment / fee demand (+25)
    fee_indicators = intelligence.get("fee_indicators") or []
    if fee_indicators:
        score += 25
        snippets = "; ".join(f"'{item['matched_phrase']}'" for item in fee_indicators[:3])
        fee_detail = (
            f"Document contains recruitment payment/deposit language ({snippets}). "
            "Legitimate employers do not demand security deposits or processing fees from candidates."
        )
        signals.append(
            {
                "code": "RECRUITMENT_PAYMENT_DEMAND",
                "title": "Document contains a recruitment fee request",
                "points": 25,
                "severity": "danger",
                "explanation": fee_detail,
            }
        )
        checklist.append({"item": "Zero Recruitment Fee Demand Check", "status": "FAIL", "detail": fee_detail})
    else:
        checklist.append(
            {
                "item": "Zero Recruitment Fee Demand Check",
                "status": "PASS",
                "detail": "No recruitment fee, security deposit, or upfront payment phrases detected.",
            }
        )

    # 4. HR representative authorization & confirmation (+25)
    has_authorized_hr_confirmation = (
        offer.verification_status == Offer.VerificationStatus.VERIFIED
        and offer.assigned_hr is not None
        and offer.assigned_hr.is_authorized
    )
    has_matching_authorized_hr = False
    if company and company.is_verified:
        has_matching_authorized_hr = HRProfile.objects.filter(
            company=company,
            authority_status=HRProfile.AuthorityStatus.AUTHORIZED,
        ).exists()

    if not has_authorized_hr_confirmation:
        score += 25
        if has_matching_authorized_hr:
            hr_detail = (
                f"Company '{company.name}' has authorized HR representative(s) on Offer Trust, "
                "but this specific offer has not yet been confirmed by an authorized HR."
            )
        else:
            hr_detail = (
                "No authorized HR representative has confirmed this offer at the source."
            )
        signals.append(
            {
                "code": "HR_NOT_AUTHORIZED_OR_CONFIRMED",
                "title": "HR confirmation missing or representative unauthorized",
                "points": 25,
                "severity": "warning",
                "explanation": hr_detail,
            }
        )
        checklist.append({"item": "Authorized HR Source Confirmation", "status": "PENDING", "detail": hr_detail})
    else:
        checklist.append(
            {
                "item": "Authorized HR Source Confirmation",
                "status": "PASS",
                "detail": f"Confirmed by authorized HR ({offer.assigned_hr.user.display_name}).",
            }
        )

    # 5. Important document information conflicts (+15)
    consistency_checks = intelligence.get("consistency_checks") or []
    conflicts = [
        c for c in consistency_checks
        if c.get("code") in {"DATE_ORDER_CONFLICT", "MISSING_CRITICAL_FIELDS", "CANDIDATE_NAME_DIFFERS", "LOW_TEXT"}
    ]
    if conflicts:
        score += 15
        conflict_msgs = " ".join(c["message"] for c in conflicts)
        signals.append(
            {
                "code": "DOCUMENT_INFORMATION_CONFLICTS",
                "title": "Important document information conflicts or missing fields",
                "points": 15,
                "severity": "warning",
                "explanation": conflict_msgs,
            }
        )
        checklist.append({"item": "Document Metadata Consistency", "status": "WARN", "detail": conflict_msgs})
    else:
        checklist.append(
            {
                "item": "Document Metadata Consistency",
                "status": "PASS",
                "detail": "PDF file structure is readable and extracted key dates/fields are consistent.",
            }
        )

    capped_score = min(score, 100)
    if capped_score <= 29:
        band = Offer.RiskBand.LOW
        indicator = "Few detected risk signals"
    elif capped_score <= 59:
        band = Offer.RiskBand.MODERATE
        indicator = "Needs review — additional verification recommended"
    else:
        band = Offer.RiskBand.HIGH
        indicator = "High-priority manual review required"

    if has_authorized_hr_confirmation:
        recommended_action = "Offer is issuer-verified. View or share the Digital Offer Passport QR."
    elif fee_indicators or capped_score >= 60:
        recommended_action = (
            "Do NOT pay any recruitment fees. Request official issuer verification and consider reporting "
            "the case with evidence in the Fraud Center."
        )
    elif company and company.is_verified:
        recommended_action = (
            f"Submit an HR verification request to {company.name}'s authorized HR team before accepting."
        )
    else:
        recommended_action = (
            "Ask the prospective employer to register and verify their official identity on Offer Trust "
            "or verify via an independent official corporate contact."
        )

    # Duplicate check is surfaced in checklist as informational (0 risk score impact)
    if duplicate_report.get("total_alerts", 0) > 0:
        checklist.append(
            {
                "item": "Duplicate / Template Similarity Check",
                "status": "WARN",
                "detail": (
                    f"{duplicate_report['total_alerts']} duplicate/similarity alert(s) found. "
                    "Displayed separately; does not automatically alter the fraud score."
                ),
            }
        )
    else:
        checklist.append(
            {
                "item": "Duplicate / Template Similarity Check",
                "status": "PASS",
                "detail": "No exact duplicate or high-similarity template matched in the registry.",
            }
        )

    return {
        "risk_score": capped_score,
        "risk_band": band,
        "risk_indicator": indicator,
        "signals": signals,
        "checklist": checklist,
        "recommended_action": recommended_action,
        "disclaimer": RISK_DISCLAIMER,
    }
