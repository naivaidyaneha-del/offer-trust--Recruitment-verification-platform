"""Privacy-first Salary Vault management and authorized recipient consent views."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.models import AuditEvent, User
from core.permissions import role_required
from vault.forms import ConsentGrantForm
from vault.models import CompensationRecord, ConsentGrant
from vault.services import create_consent_grant, evaluate_consent_access, revoke_consent_grant


@role_required(User.Role.CANDIDATE, User.Role.ADMIN)
def salary_vault_view(request):
    """Candidate's Privacy-First Salary Vault to view verified records and manage consent grants."""
    records = CompensationRecord.objects.filter(
        candidate=request.user,
        employer_confirmed=True,
    ).select_related("offer")
    grants = ConsentGrant.objects.filter(candidate=request.user).select_related("compensation_record")
    vault_audits = AuditEvent.objects.filter(
        target_model="ConsentGrant",
        target_id__in=[str(g.id) for g in grants],
    )[:20]

    form = ConsentGrantForm(request.POST or None, candidate=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            grant = create_consent_grant(
                candidate=request.user,
                compensation_record=form.cleaned_data["compensation_record"],
                recipient_email=form.cleaned_data["recipient_email"],
                recipient_organization=form.cleaned_data["recipient_organization"],
                purpose=form.cleaned_data["purpose"],
                shared_fields=form.cleaned_data["shared_fields"],
                expiry_hours=int(form.cleaned_data["expiry_hours"]),
                request=request,
            )
            messages.success(
                request,
                f"Consent grant created for {grant.recipient_email}. Share link is ready below.",
            )
            return redirect("vault:salary_vault")
        except (PermissionError, ValueError) as exc:
            messages.error(request, str(exc))

    return render(
        request,
        "vault/salary_vault.html",
        {
            "records": records,
            "grants": grants,
            "vault_audits": vault_audits,
            "form": form,
        },
    )


@login_required
@require_POST
def revoke_consent_view(request, grant_id: int):
    """Immediately revoke a candidate's salary consent grant."""
    grant = get_object_or_404(ConsentGrant, id=grant_id)
    if grant.candidate_id != request.user.id and not request.user.is_superuser:
        raise PermissionDenied("Only the candidate owner may revoke this consent grant.")
    revoke_consent_grant(grant, actor=request.user, request=request)
    messages.warning(request, f"Revoked salary sharing consent for {grant.recipient_email}.")
    return redirect("vault:salary_vault")


@login_required
def consent_share_view(request, access_token: str):
    """Server-side RBAC-enforced view showing ONLY consented fields to the designated recipient."""
    grant = get_object_or_404(
        ConsentGrant.objects.select_related("compensation_record", "candidate"),
        access_token=access_token,
    )
    allowed, status_code, message, disclosed_payload = evaluate_consent_access(
        grant,
        viewer_user=request.user,
        request=request,
    )
    return render(
        request,
        "vault/consent_share_view.html",
        {
            "grant": grant,
            "allowed": allowed,
            "status_code": status_code,
            "reason_message": message,
            "disclosed_payload": disclosed_payload,
        },
        status=status_code,
    )
