"""Core views: landing page, authentication, role dashboards, company/HR/admin workflows."""
import json
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.forms import CompanyProfileForm, LoginForm, RegistrationForm
from core.models import AuditEvent, Company, HRProfile, Notification, User
from core.permissions import role_required
from core.services.audit import notify_user, record_audit_event
from core.services.company_verification import validate_and_inspect_cin
from trust_registry.models import Appeal, FraudCase
from vault.models import CompensationRecord, ConsentGrant
from verification.models import Offer, OfferPassport


def landing_view(request):
    """Public landing page highlighting product value, workflow, and live platform stats."""
    cache_key = "ot_landing_stats"
    stats = cache.get(cache_key)
    if stats is None:
        stats = {
            "verified_companies_count": Company.objects.filter(
                verification_status=Company.VerificationStatus.VERIFIED
            ).count(),
            "issued_passports_count": OfferPassport.objects.filter(
                issuer_confirmation_status=OfferPassport.ConfirmationStatus.CONFIRMED
            ).count(),
            "analyzed_offers_count": Offer.objects.count(),
            "fraud_warnings_count": FraudCase.objects.filter(
                allegation_status=FraudCase.Status.RESOLVED_VERIFIED_WARNING
            ).count(),
            "sample_passport": (
                OfferPassport.objects.filter(
                    issuer_confirmation_status=OfferPassport.ConfirmationStatus.CONFIRMED
                )
                .select_related("offer")
                .first()
            ),
        }
        cache.set(cache_key, stats, 60)

    return render(
        request,
        "core/landing.html",
        {
            "hide_sidebar": True,
            **stats,
        },
    )


@require_POST
def assistant_chat(request):
    """Return focused, safe guidance for common Offer Trust workflows."""
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        payload = {}

    message = str(payload.get("message", "")).strip().lower()
    if not message:
        return JsonResponse({"reply": "Type a question and I’ll guide you to the right tool.", "actions": []})

    actions = []
    if any(word in message for word in ("passport", "verify", "qr", "scan")):
        reply = (
            "Use a Digital Offer Passport ID or verification token to check issuer confirmation, "
            "signature validity, expiry, and revocation status."
        )
        actions.append({"label": "Open Passport Verification", "url": "/verify/"})
    elif any(word in message for word in ("upload", "offer letter", "analyze", "pdf")):
        url = "/dashboard/candidate/" if request.user.is_authenticated else "/register/"
        reply = (
            "Upload a PDF offer to run private document intelligence, explainable risk rules, "
            "SHA-256 duplicate checks, and issuer verification."
        )
        actions.append({"label": "Upload an Offer", "url": url})
    elif any(word in message for word in ("fee", "deposit", "scam", "fraud", "fake")):
        reply = (
            "Treat payment demands, urgent secrecy, lookalike domains, and unverified contacts as high-risk. "
            "Do not send money or documents. Report the case through the Fraud Center."
        )
        actions.append({"label": "Open Fraud Center", "url": "/trust/fraud-center/"})
    elif any(word in message for word in ("salary", "vault", "compensation", "share")):
        url = "/vault/" if request.user.is_authenticated else "/login/"
        reply = (
            "The Salary Vault lets candidates share selected compensation fields only with an authorized "
            "recipient, for a limited time, and revoke access at any time."
        )
        actions.append({"label": "Open Salary Vault", "url": url})
    elif any(word in message for word in ("dashboard", "my offers", "status")):
        url = "/dashboard/" if request.user.is_authenticated else "/login/"
        reply = "Open your role dashboard to review offers, passport status, grants, requests, and recent activity."
        actions.append({"label": "Open Dashboard", "url": url})
    elif any(word in message for word in ("privacy", "data", "salary exposure", "pdf")):
        reply = (
            "Offer Trust keeps PDFs private and publishes only minimal passport proof. Public verification "
            "does not expose your original PDF, candidate contact details, or salary figures."
        )
        actions.append({"label": "Privacy Overview", "url": "/"})
    elif any(word in message for word in ("hello", "hi", "help", "thanks")):
        reply = (
            "Hi! I can guide you through offer uploads, QR passport checks, fraud reports, salary privacy, "
            "and role dashboards."
        )
    else:
        reply = (
            "I can help with passport verification, offer analysis, fraud warnings, salary sharing, "
            "and finding the right dashboard. Try asking about any of those."
        )
        actions.append({"label": "Verify a Passport", "url": "/verify/"})

    return JsonResponse({"reply": reply, "actions": actions})


def login_view(request):
    """Authenticate user by email/password or via demo account switcher in demo mode."""
    if request.user.is_authenticated:
        return redirect("core:dashboard_redirect")

    demo_accounts = []
    if settings.OFFER_TRUST_DEMO_MODE:
        demo_accounts = list(User.objects.filter(is_demo_account=True).order_by("role", "email"))

    form = LoginForm(request.POST or None)
    if request.method == "POST":
        demo_email = request.POST.get("demo_email", "").strip().lower()
        if settings.OFFER_TRUST_DEMO_MODE and demo_email:
            demo_user = User.objects.filter(email__iexact=demo_email, is_demo_account=True, is_active=True).first()
            if demo_user:
                login(request, demo_user)
                record_audit_event(
                    action="DEMO_LOGIN",
                    target_model="User",
                    target_id=demo_user.id,
                    summary=f"Demo login as {demo_user.email} ({demo_user.role})",
                    actor=demo_user,
                    request=request,
                )
                return redirect(request.POST.get("next") or "core:dashboard_redirect")
            messages.error(request, "Selected demo account was not found.")
        elif demo_email:
            messages.error(request, "Demo sign-in is disabled. Sign in with your email and password.")
        elif form.is_valid():
            email = form.cleaned_data["email"].strip().lower()
            password = form.cleaned_data["password"]
            user = authenticate(request, username=email, password=password)
            if user is not None and user.is_demo_account and not settings.OFFER_TRUST_DEMO_MODE:
                user = None
            if user is not None:
                login(request, user)
                record_audit_event(
                    action="USER_LOGIN",
                    target_model="User",
                    target_id=user.id,
                    summary=f"User {user.email} logged in ({user.role})",
                    actor=user,
                    request=request,
                )
                next_url = request.POST.get("next") or request.GET.get("next")
                return redirect(next_url or "core:dashboard_redirect")
            messages.error(request, "Invalid email or password.")

    return render(
        request,
        "core/login.html",
        {
            "form": form,
            "demo_accounts": demo_accounts,
            "next": request.GET.get("next", ""),
        },
    )


def register_view(request):
    """Create a new Candidate, Company, or HR account."""
    if request.user.is_authenticated:
        return redirect("core:dashboard_redirect")

    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        record_audit_event(
            action="USER_REGISTERED",
            target_model="User",
            target_id=user.id,
            summary=f"New {user.role} account registered: {user.email}",
            actor=user,
            request=request,
        )
        messages.success(request, f"Welcome to Offer Trust, {user.display_name}!")
        return redirect("core:dashboard_redirect")

    return render(request, "core/register.html", {"form": form})


@require_POST
def logout_view(request):
    """Log out the current user safely via POST."""
    if request.user.is_authenticated:
        record_audit_event(
            action="USER_LOGOUT",
            target_model="User",
            target_id=request.user.id,
            summary=f"User {request.user.email} logged out",
            actor=request.user,
            request=request,
        )
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("core:landing")


@login_required
def dashboard_redirect(request):
    """Route authenticated users to their role-specific dashboard."""
    role_map = {
        User.Role.CANDIDATE: "core:candidate_dashboard",
        User.Role.HR: "core:hr_dashboard",
        User.Role.COMPANY: "core:company_dashboard",
        User.Role.ADMIN: "core:admin_dashboard",
    }
    target = role_map.get(request.user.role, "core:candidate_dashboard")
    return redirect(target)


@role_required(User.Role.CANDIDATE, User.Role.ADMIN)
def candidate_dashboard(request):
    """Candidate command center: uploaded offers, passports, salary vault, and demo samples."""
    offers_list = list(Offer.objects.filter(candidate=request.user).select_related("company", "passport"))
    passports = OfferPassport.objects.filter(offer__candidate=request.user).select_related("offer")
    comp_count = CompensationRecord.objects.filter(candidate=request.user).count()
    active_grants = ConsentGrant.objects.filter(
        candidate=request.user, is_revoked=False, expires_at__gt=timezone.now()
    ).count()
    fraud_cases = FraudCase.objects.filter(reporter=request.user)[:5]

    total_offers = len(offers_list)
    verified_offers = sum(1 for o in offers_list if o.verification_status == Offer.VerificationStatus.VERIFIED)
    needs_review = sum(1 for o in offers_list if o.verification_status == Offer.VerificationStatus.NEEDS_REVIEW)
    duplicate_alerts = sum(1 for o in offers_list if o.duplicate_status != Offer.DuplicateStatus.NONE)

    demo_samples = []
    if settings.OFFER_TRUST_DEMO_MODE:
        samples_dir = Path(settings.DEMO_SAMPLES_ROOT)
        for key, label, filename, badge in (
            ("demo_a", "Demo A: Suspicious Offer (Fee Demand + Domain Mismatch)", "DEMO_A_Suspicious_Offer.pdf", "danger"),
            ("demo_b", "Demo B: Legitimate Offer (Veridian Tech Solutions)", "DEMO_B_Legitimate_Offer.pdf", "success"),
        ):
            if (samples_dir / filename).exists():
                demo_samples.append({"key": key, "label": label, "filename": filename, "badge": badge})

    return render(
        request,
        "core/candidate_dashboard.html",
        {
            "offers": offers_list,
            "passports": passports,
            "comp_count": comp_count,
            "active_grants": active_grants,
            "fraud_cases": fraud_cases,
            "demo_samples": demo_samples,
            "stats": {
                "total_offers": total_offers,
                "verified_offers": verified_offers,
                "needs_review": needs_review,
                "duplicate_alerts": duplicate_alerts,
            },
        },
    )


@login_required
def download_demo_sample(request, sample_key: str):
    """Serve synthetic Demo A or Demo B offer letter PDFs when demo mode is active."""
    if not settings.OFFER_TRUST_DEMO_MODE:
        raise Http404("Demo sample files are disabled.")
    mapping = {
        "demo_a": "DEMO_A_Suspicious_Offer.pdf",
        "demo_b": "DEMO_B_Legitimate_Offer.pdf",
    }
    filename = mapping.get(sample_key)
    if not filename:
        raise Http404("Sample not found.")
    file_path = Path(settings.DEMO_SAMPLES_ROOT) / filename
    if not file_path.exists():
        raise Http404("Sample PDF has not been generated yet. Run `python manage.py seed_demo`.")
    return FileResponse(open(file_path, "rb"), as_attachment=True, filename=filename)


@role_required(User.Role.HR, User.Role.ADMIN)
def hr_dashboard(request):
    """HR verification queue, affiliation status, history, and shared candidate salary grants."""
    hr_profile = HRProfile.objects.select_related("company").filter(user=request.user).first()
    pending_offers = Offer.objects.none()
    history_offers = Offer.objects.none()

    if hr_profile:
        company_offers = Offer.objects.filter(company=hr_profile.company).select_related(
            "candidate", "company", "passport"
        )
        pending_offers = company_offers.filter(
            verification_status__in=[
                Offer.VerificationStatus.PENDING_HR,
                Offer.VerificationStatus.ANALYZED,
                Offer.VerificationStatus.NEEDS_REVIEW,
            ]
        )
        history_offers = company_offers.filter(
            verification_status__in=[
                Offer.VerificationStatus.VERIFIED,
                Offer.VerificationStatus.DISPUTED,
                Offer.VerificationStatus.REVOKED,
            ]
        )

    shared_grants = ConsentGrant.objects.filter(
        recipient_email__iexact=request.user.email
    ).select_related("compensation_record", "candidate")

    return render(
        request,
        "core/hr_dashboard.html",
        {
            "hr_profile": hr_profile,
            "pending_offers": pending_offers,
            "history_offers": history_offers,
            "shared_grants": shared_grants,
        },
    )


@role_required(User.Role.COMPANY, User.Role.ADMIN)
def company_dashboard(request):
    """Company identity, CIN verification panel, HR authority management, and fraud case responses."""
    company = Company.objects.filter(owner=request.user).first()
    form = CompanyProfileForm(request.POST or None, instance=company)

    if request.method == "POST":
        if form.is_valid():
            saved_company = form.save(commit=False)
            if saved_company.owner is None:
                saved_company.owner = request.user
            cin_info = validate_and_inspect_cin(saved_company.cin_number)
            saved_company.mca_check_status = cin_info["status"]
            saved_company.mca_details_json = cin_info
            saved_company.save()
            record_audit_event(
                action="COMPANY_PROFILE_UPDATED",
                target_model="Company",
                target_id=saved_company.id,
                summary=f"Updated company identity for {saved_company.name} (CIN check: {cin_info['status']})",
                actor=request.user,
                request=request,
            )
            messages.success(request, "Company identity and CIN verification metadata saved.")
            return redirect("core:company_dashboard")

    hr_members = HRProfile.objects.filter(company=company).select_related("user") if company else []
    company_offers = Offer.objects.filter(company=company).select_related("candidate", "passport") if company else []
    fraud_cases = (
        FraudCase.objects.filter(Q(company=company) | Q(suspected_company_name__iexact=company.name))
        if company
        else []
    )
    cin_report = (
        company.mca_details_json
        if company and company.mca_details_json
        else validate_and_inspect_cin(company.cin_number if company else "")
    )

    return render(
        request,
        "core/company_dashboard.html",
        {
            "company": company,
            "form": form,
            "hr_members": hr_members,
            "company_offers": company_offers,
            "fraud_cases": fraud_cases,
            "cin_report": cin_report,
        },
    )


@login_required
@require_POST
def authorize_hr_member(request, hr_id: int):
    """Allow a verified company's owner (or Admin) to authorize or revoke an HR member."""
    hr_profile = get_object_or_404(HRProfile.objects.select_related("company", "user"), id=hr_id)
    is_company_owner = hr_profile.company.owner_id == request.user.id
    is_admin = request.user.role == User.Role.ADMIN or request.user.is_superuser
    if not (is_company_owner or is_admin):
        raise PermissionDenied("Only the company owner or an administrator can manage HR authority.")

    action = request.POST.get("action")
    if action == "authorize":
        if hr_profile.email_domain != hr_profile.company.official_domain:
            messages.error(
                request,
                f"Cannot authorize HR: email domain '{hr_profile.email_domain}' does not match '{hr_profile.company.official_domain}'.",
            )
            return redirect("core:company_dashboard")
        hr_profile.authority_status = HRProfile.AuthorityStatus.AUTHORIZED
        hr_profile.authorized_by = request.user
        hr_profile.authorized_at = timezone.now()
        hr_profile.revocation_reason = ""
        hr_profile.save()
        notify_user(
            hr_profile.user,
            title="HR Authority Approved",
            message=f"You are now an authorized HR representative for {hr_profile.company.name}.",
            link_url="/dashboard/hr/",
            level=Notification.Level.SUCCESS,
        )
        record_audit_event(
            action="HR_AUTHORIZED",
            target_model="HRProfile",
            target_id=hr_profile.id,
            summary=f"Authorized HR {hr_profile.official_email} for {hr_profile.company.name}",
            actor=request.user,
            request=request,
        )
        messages.success(request, f"Authorized {hr_profile.user.display_name} as HR issuer.")
    elif action == "revoke":
        reason = request.POST.get("reason", "Authority revoked by company representative.").strip()
        hr_profile.authority_status = HRProfile.AuthorityStatus.REVOKED
        hr_profile.revocation_reason = reason
        hr_profile.save()
        record_audit_event(
            action="HR_REVOKED",
            target_model="HRProfile",
            target_id=hr_profile.id,
            summary=f"Revoked HR {hr_profile.official_email} for {hr_profile.company.name}",
            actor=request.user,
            request=request,
            metadata={"reason": reason},
        )
        messages.warning(request, f"Revoked HR authority for {hr_profile.user.display_name}.")

    return redirect("core:admin_dashboard" if is_admin and not is_company_owner else "core:company_dashboard")


@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    """Administrator oversight, company/HR verification approvals, cases, appeals, analytics, and audit logs."""
    companies = Company.objects.all().order_by("verification_status", "name")
    hr_profiles = HRProfile.objects.select_related("user", "company").all()
    offers = Offer.objects.select_related("candidate", "company", "passport").all()[:15]
    fraud_cases = FraudCase.objects.select_related("reporter", "company").all()
    appeals = Appeal.objects.select_related("fraud_case", "appellant").all()
    audit_events = AuditEvent.objects.select_related("actor").all()[:25]

    all_offers = Offer.objects.all()

    status_counts = list(
        all_offers.values("verification_status").annotate(total=Count("id")).order_by("verification_status")
    )
    risk_counts = list(
        all_offers.values("risk_band").annotate(total=Count("id")).order_by("risk_band")
    )
    case_category_counts = list(
        fraud_cases.values("category").annotate(total=Count("id")).order_by("category")
    )

    status_dict = {item["verification_status"]: item["total"] for item in status_counts}
    total_offers = sum(status_dict.values())
    verified_offers = status_dict.get(Offer.VerificationStatus.VERIFIED, 0)
    pending_review = sum(
        status_dict.get(s, 0)
        for s in (
            Offer.VerificationStatus.ANALYZED,
            Offer.VerificationStatus.PENDING_HR,
            Offer.VerificationStatus.NEEDS_REVIEW,
        )
    )

    metrics = {
        "total_offers": total_offers,
        "verified_offers": verified_offers,
        "pending_review": pending_review,
        "duplicate_alerts": all_offers.exclude(duplicate_status=Offer.DuplicateStatus.NONE).count(),
        "active_passports": OfferPassport.objects.filter(
            issuer_confirmation_status=OfferPassport.ConfirmationStatus.CONFIRMED
        ).count(),
        "open_cases": fraud_cases.exclude(
            allegation_status__in=[FraudCase.Status.CLOSED, FraudCase.Status.RESOLVED_UNSUBSTANTIATED]
        ).count(),
        "pending_appeals": appeals.filter(status__in=[Appeal.Status.SUBMITTED, Appeal.Status.UNDER_REVIEW]).count(),
    }

    chart_payload = {
        "status_labels": [row["verification_status"] for row in status_counts],
        "status_values": [row["total"] for row in status_counts],
        "risk_labels": [row["risk_band"] for row in risk_counts],
        "risk_values": [row["total"] for row in risk_counts],
        "case_labels": [row["category"] for row in case_category_counts],
        "case_values": [row["total"] for row in case_category_counts],
    }

    return render(
        request,
        "core/admin_dashboard.html",
        {
            "metrics": metrics,
            "companies": companies,
            "hr_profiles": hr_profiles,
            "offers": offers,
            "fraud_cases": fraud_cases,
            "appeals": appeals,
            "audit_events": audit_events,
            "chart_payload": chart_payload,
        },
    )


@role_required(User.Role.ADMIN)
@require_POST
def admin_company_action(request, company_id: int):
    """Approve, mark disputed, or suspend a company's verification status."""
    company = get_object_or_404(Company, id=company_id)
    action = request.POST.get("action")
    notes = request.POST.get("notes", "").strip()

    cin_info = validate_and_inspect_cin(company.cin_number)
    company.mca_details_json = cin_info
    if action == "verify":
        company.verification_status = Company.VerificationStatus.VERIFIED
        company.verified_by = request.user
        company.verified_at = timezone.now()
        company.mca_check_status = "ADMIN_VERIFIED"
        company.verification_notes = notes or "Verified by Offer Trust Administrator."
        messages.success(request, f"Company '{company.name}' is now VERIFIED.")
    elif action == "dispute":
        company.verification_status = Company.VerificationStatus.DISPUTED
        company.verification_notes = notes or "Marked disputed by Administrator."
        messages.warning(request, f"Company '{company.name}' marked DISPUTED.")
    elif action == "suspend":
        company.verification_status = Company.VerificationStatus.SUSPENDED
        company.verification_notes = notes or "Suspended by Administrator."
        messages.warning(request, f"Company '{company.name}' suspended.")
    else:
        messages.error(request, "Invalid company action.")
        return redirect("core:admin_dashboard")

    company.save()
    if company.owner:
        notify_user(
            company.owner,
            title=f"Company Verification Updated ({company.get_verification_status_display()})",
            message=company.verification_notes,
            link_url="/dashboard/company/",
            level=Notification.Level.SUCCESS if company.is_verified else Notification.Level.WARNING,
        )
    record_audit_event(
        action="ADMIN_COMPANY_STATUS_CHANGED",
        target_model="Company",
        target_id=company.id,
        summary=f"Admin set {company.name} status -> {company.verification_status}",
        actor=request.user,
        request=request,
        metadata={"notes": company.verification_notes},
    )
    return redirect("core:admin_dashboard")


@login_required
@require_POST
def mark_notifications_read(request):
    """Mark all unread notifications for the current user as read."""
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return redirect(request.META.get("HTTP_REFERER") or "core:dashboard_redirect")
