"""TrustAdvisor AI Service: context-aware recruitment verification assistant and fraud check engine."""
import re
from typing import Dict, Any, List
from django.db.models import Q
from core.models import Company, User
from trust_registry.models import FraudCase
from verification.services.risk_engine import (
    FREE_WEBMAIL_DOMAINS,
    FEE_DEMAND_KEYWORDS,
    SUSPICIOUS_PHRASES,
)
from core.services.company_verification import validate_and_inspect_cin


def get_trust_advisor_response(message: str, user=None) -> Dict[str, Any]:
    """
    Process incoming user query and provide explainable verification advice,
    domain checks, company status lookups, and platform navigation guidance.
    """
    msg_clean = message.strip()
    msg_lower = msg_clean.lower()
    
    reply = ""
    suggested_actions: List[Dict[str, str]] = []
    signals: List[Dict[str, str]] = []
    quick_replies: List[str] = []

    # 1. Check for email address or domain check in query
    email_matches = re.findall(r"[\w\.-]+@[\w\.-]+\.\w+", msg_clean)
    domain_matches = re.findall(r"(?:https?:\/\/)?(?:www\.)?([a-zA-Z0-9-]+\.[a-zA-Z]{2,})", msg_clean)

    if email_matches:
        email = email_matches[0].lower()
        domain = email.split("@")[-1]
        is_webmail = domain in FREE_WEBMAIL_DOMAINS

        matched_company = Company.objects.filter(official_domain=domain).first()
        fraud_warnings = FraudCase.objects.filter(
            Q(suspected_domain_or_email__icontains=domain) | Q(suspected_domain_or_email__icontains=email),
            allegation_status=FraudCase.Status.RESOLVED_VERIFIED_WARNING,
            public_warning_published=True,
        )

        if is_webmail:
            reply = (
                f"⚠️ **High Risk Indicator Detected for `{email}`**\n\n"
                f"The recruiter is using a free public webmail service (`{domain}`). "
                f"Legitimate corporate recruiters almost exclusively communicate via official corporate email domains. "
                f"Fraudulent recruiters frequently pose as representatives of top companies using Gmail, Yahoo, or Outlook accounts."
            )
            signals.append({"type": "DANGER", "text": f"Free webmail domain: {domain}"})
            suggested_actions.append({"label": "Upload Offer for Full Scan", "url": "/offers/upload/"})
            suggested_actions.append({"label": "Search Trust Registry", "url": "/trust/registry/"})
            quick_replies = ["How to verify official HR?", "Is paying a fee normal?", "Check company CIN"]
            return {
                "reply": reply,
                "suggested_actions": suggested_actions,
                "signals": signals,
                "quick_replies": quick_replies,
            }

        elif matched_company:
            v_badge = "VERIFIED" if matched_company.is_verified else matched_company.get_verification_status_display()
            reply = (
                f"✅ **Domain Recognized: `{domain}`**\n\n"
                f"This domain matches **{matched_company.name}** in our registry.\n"
                f"- **Platform Verification Status:** `{v_badge}`\n"
                f"- **CIN:** `{matched_company.cin_number or 'Not registered'}`\n"
                f"- **Official Website:** `{matched_company.website or matched_company.official_domain}`\n\n"
                f"To confirm whether the offer was genuinely issued by an authorized HR representative, upload your offer letter PDF for an end-to-end cryptographic passport check."
            )
            signals.append({"type": "SUCCESS", "text": f"Matched company: {matched_company.name}"})
            suggested_actions.append({"label": "Upload Offer PDF", "url": "/offers/upload/"})
            quick_replies = ["How does HR confirmation work?", "What is an Offer Passport?", "Check company CIN"]
            return {
                "reply": reply,
                "suggested_actions": suggested_actions,
                "signals": signals,
                "quick_replies": quick_replies,
            }

        elif fraud_warnings.exists():
            warn = fraud_warnings.first()
            reply = (
                f"🚨 **Verified Fraud Warning on Record for `{domain}`!**\n\n"
                f"Our Trust Registry has published a verified fraud warning associated with this domain:\n"
                f"**Case:** {warn.case_number} — *{warn.title}*\n\n"
                f"**Summary:** {warn.public_warning_summary or warn.description}\n\n"
                f"**Caution:** Do not transfer any funds or share sensitive financial documents."
            )
            signals.append({"type": "DANGER", "text": "Known fraudulent domain in Trust Registry"})
            suggested_actions.append({"label": "View Warning in Registry", "url": f"/trust/cases/{warn.id}/"})
            suggested_actions.append({"label": "Report Suspicious Offer", "url": "/trust/report/"})
            quick_replies = ["Can I report a scam?", "What should I do next?"]
            return {
                "reply": reply,
                "suggested_actions": suggested_actions,
                "signals": signals,
                "quick_replies": quick_replies,
            }
        else:
            reply = (
                f"ℹ️ **Domain Analysis for `{domain}`:**\n\n"
                f"The domain `{domain}` is a private domain (not public webmail), but **{domain}** is not yet a verified employer on Offer Trust.\n\n"
                f"**Recommendations:**\n"
                f"1. Check if the company website resolves and has a matching careers page.\n"
                f"2. Upload your PDF offer letter to verify corporate headers, dates, and duplicate fingerprints."
            )
            suggested_actions.append({"label": "Analyze Offer Letter", "url": "/offers/upload/"})
            suggested_actions.append({"label": "Pre-Check Recruiter Risk", "url": "#quick-risk-analyzer"})
            quick_replies = ["Check company CIN", "Is asking for training fee legal?", "How does passport work?"]
            return {
                "reply": reply,
                "suggested_actions": suggested_actions,
                "signals": signals,
                "quick_replies": quick_replies,
            }

    # 2. Check for CIN query (e.g. U72200KA2020PTC134567)
    cin_matches = re.findall(r"\b([LUu][0-9]{5}[A-Za-z]{2}[0-9]{4}[A-Za-z]{3}[0-9]{6})\b", msg_clean)
    if cin_matches or "cin" in msg_lower and len(msg_clean.split()) <= 4:
        target_cin = cin_matches[0].upper() if cin_matches else msg_clean.strip().upper()
        cin_info = validate_and_inspect_cin(target_cin)
        if cin_info.get("is_valid_format"):
            reply = (
                f"🏢 **CIN Inspection Result for `{target_cin}`:**\n\n"
                f"- **Valid MCA Format:** Yes (21 alphanumeric characters)\n"
                f"- **Ownership Type:** {cin_info.get('company_category', 'N/A')}\n"
                f"- **State Jurisdiction:** {cin_info.get('state_code', 'N/A')}\n"
                f"- **Registration Year:** {cin_info.get('incorporation_year', 'N/A')}\n"
                f"- **Industry Code:** {cin_info.get('industry_code', 'N/A')}\n\n"
                f"Verified corporate identity is a cornerstone of Offer Trust. You can link this company during offer submission."
            )
            suggested_actions.append({"label": "Upload Offer PDF", "url": "/offers/upload/"})
            quick_replies = ["What is a Digital Passport?", "Check an email address", "Verify another CIN"]
            return {
                "reply": reply,
                "suggested_actions": suggested_actions,
                "signals": [{"type": "INFO", "text": f"Valid CIN {target_cin}"}],
                "quick_replies": quick_replies,
            }

    # 3. Questions about Fees / Security Deposits / Money Requests
    if any(k in msg_lower for k in ["fee", "money", "deposit", "pay", "charge", "upi", "laptop deposit", "training fee", "registration"]):
        reply = (
            "🛑 **CRITICAL RULE: Legitimate Employers Never Charge Candidates!**\n\n"
            "Under the Indian Emigration Act and international recruitment guidelines:\n"
            "- It is **illegal** for employers or recruitment agencies to demand security deposits, training charges, documentation fees, or interview fees.\n"
            "- Any offer requesting payments via UPI, Google Pay, or personal bank accounts for 'laptop delivery', 'gate pass', or 'medical checkup' is almost certainly a **fraudulent scam**.\n\n"
            "If an offer demands money, Offer Trust's Risk Engine flags it with an immediate `+25` high-risk signal."
        )
        signals.append({"type": "DANGER", "text": "Recruitment fee demands are a red flag"})
        suggested_actions.append({"label": "Report to Fraud Registry", "url": "/trust/report/"})
        suggested_actions.append({"label": "Scan Offer Document", "url": "/offers/upload/"})
        quick_replies = ["How to report scam?", "Check a recruiter email", "How does passport verification work?"]
        return {
            "reply": reply,
            "suggested_actions": suggested_actions,
            "signals": signals,
            "quick_replies": quick_replies,
        }

    # 4. Questions about Digital Offer Passport / QR Verification
    if any(k in msg_lower for k in ["passport", "qr", "qr code", "verify passport", "signature", "ed25519", "receipt"]):
        reply = (
            "📜 **Digital Offer Passport Explained:**\n\n"
            "The Digital Offer Passport is an immutable verification receipt issued **only** after an authorized company HR representative validates the offer.\n\n"
            "**Key Innovations:**\n"
            "1. **Cryptographic Ed25519 Signing:** Every passport contains a canonical cryptographic signature that cannot be forged or tampered with.\n"
            "2. **Zero-Knowledge QR Verification:** Anyone (employers, visa officers, banks) can scan the QR code to verify validity while exposing **zero salary numbers and zero candidate PII**.\n"
            "3. **Instant Revocation Support:** If an offer is retracted, the company HR can revoke the passport instantly."
        )
        suggested_actions.append({"label": "Public Passport Scanner", "url": "/verify/"})
        if user and user.is_authenticated:
            suggested_actions.append({"label": "My Candidate Dashboard", "url": "/dashboard/candidate/"})
        quick_replies = ["How does Salary Vault work?", "Check an email address", "Upload Offer PDF"]
        return {
            "reply": reply,
            "suggested_actions": suggested_actions,
            "signals": [{"type": "INFO", "text": "Ed25519 cryptographic signatures with zero PII disclosure"}],
            "quick_replies": quick_replies,
        }

    # 5. Questions about Salary Vault / Consent Grants / Privacy
    if any(k in msg_lower for k in ["vault", "salary", "consent", "grant", "privacy", "dpdp", "share ctc"]):
        reply = (
            "🔒 **Privacy-First Salary Vault:**\n\n"
            "Offer Trust's Salary Vault protects candidate compensation privacy in full compliance with the DPDP Act 2023.\n\n"
            "- **Candidate-Controlled:** Your verified salary is never public.\n"
            "- **Field-Scoped Grants:** Share only specific fields (e.g. CTC and Role, without sharing candidate dates or unverified figures).\n"
            "- **Recipient-Restricted:** Protected by token and restricted to the designated recipient's official email.\n"
            "- **Time-Limited & Revocable:** Set expiration (e.g. 24–72 hours) or revoke access in a single click."
        )
        if user and user.is_authenticated:
            suggested_actions.append({"label": "Open Salary Vault", "url": "/vault/"})
        else:
            suggested_actions.append({"label": "Sign In to Access Vault", "url": "/login/"})
        quick_replies = ["How does passport work?", "Check recruiter email", "Is asking for training fee legal?"]
        return {
            "reply": reply,
            "suggested_actions": suggested_actions,
            "signals": [{"type": "INFO", "text": "Granular, revocable, time-limited consent sharing"}],
            "quick_replies": quick_replies,
        }

    # 6. Questions about reporting fraud / Trust Registry
    if any(k in msg_lower for k in ["report", "scam", "fraud", "registry", "fake", "appeal"]):
        reply = (
            "🛡️ **Evidence-Based Trust Registry:**\n\n"
            "Offer Trust separates raw allegations from verified findings to protect both candidates and legitimate businesses:\n\n"
            "- **Candidate Reporting:** Candidates can report suspicious offers by attaching PDF evidence (hashed with private SHA-256 fingerprints).\n"
            "- **Right of Reply:** Companies receive notice and a dedicated opportunity to formally reply.\n"
            "- **Admin Oversight & Appeals:** Warnings are only published after administrator review, and companies can file formal appeals."
        )
        suggested_actions.append({"label": "Browse Public Trust Registry", "url": "/trust/registry/"})
        suggested_actions.append({"label": "Submit a Fraud Report", "url": "/trust/report/"})
        quick_replies = ["Check an email address", "Is paying fee normal?", "How does passport work?"]
        return {
            "reply": reply,
            "suggested_actions": suggested_actions,
            "signals": [{"type": "INFO", "text": "Fair, evidence-based reporting with right of reply"}],
            "quick_replies": quick_replies,
        }

    # 7. Greetings or generic help
    user_name = user.display_name if (user and user.is_authenticated) else "there"
    reply = (
        f"Hello {user_name}! 👋 I am **TrustAdvisor**, your AI recruitment verification assistant.\n\n"
        f"I can help you:\n"
        f"• **Check recruiter emails & domains** (e.g., test if an address like `recruiter@veridiantech.com` or `recruiter@gmail.com` is safe)\n"
        f"• **Spot recruitment fraud signals** (such as illegal fee demands, fake WhatsApp interviews)\n"
        f"• **Guide you through Digital Offer Passports** & QR verification\n"
        f"• **Manage your Privacy-First Salary Vault** & consent grants\n\n"
        f"What would you like to check today?"
    )
    suggested_actions.append({"label": "Upload Offer PDF", "url": "/offers/upload/"})
    suggested_actions.append({"label": "Verify Passport QR", "url": "/verify/"})
    quick_replies = [
        "Check an email: recruiter@gmail.com",
        "Is asking for security deposit legal?",
        "How does passport verification work?",
        "What is the Salary Vault?",
    ]

    return {
        "reply": reply,
        "suggested_actions": suggested_actions,
        "signals": signals,
        "quick_replies": quick_replies,
    }
