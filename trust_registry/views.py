"""Views for Fraud Center, case investigation, evidence access, appeals, and Public Trust Registry."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render

from core.models import Company, User
from core.services.audit import record_audit_event
from trust_registry.forms import (
    AdminAppealReviewForm,
    AdminCaseDecisionForm,
    AppealForm,
    CompanyResponseForm,
    EvidenceUploadForm,
    FraudCaseForm,
)
from trust_registry.models import Appeal, Evidence, FraudCase
from trust_registry.services import (
    add_evidence_to_case,
    admin_decide_case,
    admin_review_appeal,
    create_fraud_case,
    submit_appeal,
    submit_company_response,
)


def _user_can_access_case(user, case: FraudCase) -> bool:
    if not user or not user.is_authenticated:
        return False
    if user.role == User.Role.ADMIN or user.is_superuser:
        return True
    if case.reporter_id == user.id:
        return True
    if case.company_id:
        if case.company.owner_id == user.id:
            return True
        hr_profile = getattr(user, "hr_profile", None)
        if hr_profile and hr_profile.company_id == case.company_id:
            return True
    return False


@login_required
def fraud_center_view(request):
    """Report suspicious recruitment activity and track investigation cases."""
    form = FraudCaseForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            case = create_fraud_case(
                reporter=request.user,
                suspected_company_name=form.cleaned_data["suspected_company_name"],
                suspected_domain_or_email=form.cleaned_data.get("suspected_domain_or_email", ""),
                category=form.cleaned_data["category"],
                title=form.cleaned_data["title"],
                description=form.cleaned_data["description"],
                offer=form.cleaned_data.get("offer"),
                evidence_file=form.cleaned_data.get("evidence_file"),
                evidence_description=form.cleaned_data.get("evidence_description") or "Initial supporting evidence",
                request=request,
            )
            messages.success(
                request,
                f"Report {case.case_number} recorded as an unverified allegation pending review.",
            )
            return redirect("trust_registry:case_detail", case_id=case.id)
        except ValueError as exc:
            form.add_error("evidence_file", str(exc))

    if request.user.role == User.Role.ADMIN or request.user.is_superuser:
        cases = FraudCase.objects.select_related("reporter", "company").all()
    elif request.user.role == User.Role.COMPANY:
        company = Company.objects.filter(owner=request.user).first()
        cases = (
            FraudCase.objects.filter(
                Q(reporter=request.user) | Q(company=company) | (Q(suspected_company_name__iexact=company.name) if company else Q(pk__in=[]))
            )
            if company
            else FraudCase.objects.filter(reporter=request.user)
        )
    elif request.user.role == User.Role.HR:
        hr_profile = getattr(request.user, "hr_profile", None)
        cases = (
            FraudCase.objects.filter(Q(reporter=request.user) | Q(company=hr_profile.company))
            if hr_profile
            else FraudCase.objects.filter(reporter=request.user)
        )
    else:
        cases = FraudCase.objects.filter(reporter=request.user)

    return render(
        request,
        "trust_registry/fraud_center.html",
        {"form": form, "cases": cases},
    )


@login_required
def case_detail_view(request, case_id: int):
    """Detailed case investigation view supporting evidence, company responses, admin rulings, and appeals."""
    case = get_object_or_404(FraudCase.objects.select_related("reporter", "company", "offer"), id=case_id)
    if not _user_can_access_case(request.user, case):
        raise PermissionDenied("You do not have permission to view this investigation case.")

    is_admin = request.user.role == User.Role.ADMIN or request.user.is_superuser
    is_company_actor = bool(
        case.company_id
        and (
            case.company.owner_id == request.user.id
            or (getattr(request.user, "hr_profile", None) and request.user.hr_profile.company_id == case.company_id)
        )
    )

    evidence_form = EvidenceUploadForm()
    company_response_form = CompanyResponseForm(initial={"response_text": case.company_response})
    admin_decision_form = AdminCaseDecisionForm(
        initial={
            "new_status": case.allegation_status,
            "decision_notes": case.investigation_decision,
            "publish_warning": case.public_warning_published,
            "public_warning_summary": case.public_warning_summary,
        }
    )
    appeal_form = AppealForm()
    appeal_review_form = AdminAppealReviewForm()

    if request.method == "POST":
        action_type = request.POST.get("action_type")
        if action_type == "upload_evidence":
            evidence_form = EvidenceUploadForm(request.POST, request.FILES)
            if evidence_form.is_valid():
                try:
                    add_evidence_to_case(
                        case=case,
                        uploader=request.user,
                        uploaded_file=evidence_form.cleaned_data["evidence_file"],
                        description=evidence_form.cleaned_data["description"],
                        request=request,
                    )
                    messages.success(request, "Evidence uploaded and SHA-256 fingerprinted.")
                    return redirect("trust_registry:case_detail", case_id=case.id)
                except ValueError as exc:
                    evidence_form.add_error("evidence_file", str(exc))

        elif action_type == "company_response":
            if not (is_company_actor or is_admin):
                raise PermissionDenied("Only the named company representative or Admin can submit a company response.")
            company_response_form = CompanyResponseForm(request.POST)
            if company_response_form.is_valid():
                submit_company_response(
                    case=case,
                    responder=request.user,
                    response_text=company_response_form.cleaned_data["response_text"],
                    request=request,
                )
                messages.success(request, "Company response recorded in case file.")
                return redirect("trust_registry:case_detail", case_id=case.id)

        elif action_type == "admin_decision":
            if not is_admin:
                raise PermissionDenied("Only administrators can issue case investigation decisions.")
            admin_decision_form = AdminCaseDecisionForm(request.POST)
            if admin_decision_form.is_valid():
                admin_decide_case(
                    case=case,
                    admin_user=request.user,
                    new_status=admin_decision_form.cleaned_data["new_status"],
                    decision_notes=admin_decision_form.cleaned_data["decision_notes"],
                    publish_warning=admin_decision_form.cleaned_data["publish_warning"],
                    public_warning_summary=admin_decision_form.cleaned_data.get("public_warning_summary", ""),
                    request=request,
                )
                messages.success(request, "Investigation decision updated.")
                return redirect("trust_registry:case_detail", case_id=case.id)

        elif action_type == "submit_appeal":
            appeal_form = AppealForm(request.POST, request.FILES)
            if appeal_form.is_valid():
                try:
                    submit_appeal(
                        case=case,
                        appellant=request.user,
                        reason=appeal_form.cleaned_data["reason"],
                        supporting_notes=appeal_form.cleaned_data.get("supporting_notes", ""),
                        supporting_document=appeal_form.cleaned_data.get("supporting_document"),
                        request=request,
                    )
                    messages.success(request, "Appeal submitted for independent Admin review.")
                    return redirect("trust_registry:case_detail", case_id=case.id)
                except ValueError as exc:
                    appeal_form.add_error("supporting_document", str(exc))

        elif action_type == "review_appeal":
            if not is_admin:
                raise PermissionDenied("Only administrators can review appeals.")
            appeal_id = request.POST.get("appeal_id")
            appeal = get_object_or_404(Appeal, id=appeal_id, fraud_case=case)
            appeal_review_form = AdminAppealReviewForm(request.POST)
            if appeal_review_form.is_valid():
                admin_review_appeal(
                    appeal=appeal,
                    admin_user=request.user,
                    decision_status=appeal_review_form.cleaned_data["decision_status"],
                    review_decision=appeal_review_form.cleaned_data["review_decision"],
                    retract_public_warning=appeal_review_form.cleaned_data["retract_public_warning"],
                    request=request,
                )
                messages.success(request, f"Appeal #{appeal.id} reviewed.")
                return redirect("trust_registry:case_detail", case_id=case.id)

    return render(
        request,
        "trust_registry/case_detail.html",
        {
            "case": case,
            "evidences": case.evidences.select_related("uploaded_by").all(),
            "appeals": case.appeals.select_related("appellant", "reviewed_by").all(),
            "is_admin": is_admin,
            "is_company_actor": is_company_actor,
            "evidence_form": evidence_form,
            "company_response_form": company_response_form,
            "admin_decision_form": admin_decision_form,
            "appeal_form": appeal_form,
            "appeal_review_form": appeal_review_form,
        },
    )


@login_required
def download_evidence_view(request, evidence_id: int):
    """Serve private case evidence only to authorized case participants or Admin."""
    evidence = get_object_or_404(Evidence.objects.select_related("fraud_case__company"), id=evidence_id)
    if not _user_can_access_case(request.user, evidence.fraud_case):
        raise PermissionDenied("Not authorized to download this case evidence.")
    if not evidence.evidence_file:
        raise Http404("Evidence file not found.")

    record_audit_event(
        action="CASE_EVIDENCE_DOWNLOADED",
        target_model="Evidence",
        target_id=evidence.id,
        summary=f"Downloaded evidence '{evidence.original_filename}' from {evidence.fraud_case.case_number}",
        actor=request.user,
        request=request,
    )
    return FileResponse(
        evidence.evidence_file.open("rb"),
        as_attachment=True,
        filename=evidence.original_filename,
    )


def public_registry_view(request):
    """
    Public Evidence-Based Trust Registry.
    Displays ONLY verified, reviewed findings (never unverified allegations or private candidate PII).
    """
    q = request.GET.get("q", "").strip()
    warnings_qs = FraudCase.objects.filter(
        allegation_status=FraudCase.Status.RESOLVED_VERIFIED_WARNING,
        public_warning_published=True,
    )
    if q:
        warnings_qs = warnings_qs.filter(
            Q(suspected_company_name__icontains=q)
            | Q(suspected_domain_or_email__icontains=q)
            | Q(public_warning_summary__icontains=q)
        )

    return render(
        request,
        "trust_registry/public_registry.html",
        {
            "verified_warnings": warnings_qs,
            "query": q,
            "pending_allegations_count": FraudCase.objects.filter(
                allegation_status__in=[
                    FraudCase.Status.REPORTED,
                    FraudCase.Status.UNDER_INVESTIGATION,
                    FraudCase.Status.AWAITING_COMPANY_RESPONSE,
                ]
            ).count(),
        },
    )
