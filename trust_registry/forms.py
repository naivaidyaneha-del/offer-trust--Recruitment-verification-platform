"""Forms for evidence-based fraud reporting, company responses, investigations, and appeals."""
from django import forms

from trust_registry.models import Appeal, FraudCase
from verification.models import Offer


class FraudCaseForm(forms.ModelForm):
    """Report suspicious recruitment activity with optional supporting evidence."""

    evidence_file = forms.FileField(
        required=False,
        label="Supporting Evidence (PDF/Image/TXT)",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    evidence_description = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g., Screenshot of UPI fee request email"}
        ),
    )

    class Meta:
        model = FraudCase
        fields = (
            "suspected_company_name",
            "suspected_domain_or_email",
            "offer",
            "category",
            "title",
            "description",
        )
        widgets = {
            "suspected_company_name": forms.TextInput(attrs={"class": "form-control"}),
            "suspected_domain_or_email": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g., recruitment.veridian@gmail.com"}
            ),
            "offer": forms.Select(attrs={"class": "form-select"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["offer"].queryset = Offer.objects.filter(candidate=user)
        self.fields["offer"].required = False


class EvidenceUploadForm(forms.Form):
    """Attach additional supporting evidence to a fraud case."""

    evidence_file = forms.FileField(widget=forms.ClearableFileInput(attrs={"class": "form-control"}))
    description = forms.CharField(
        max_length=255,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Describe this evidence"}),
    )


class CompanyResponseForm(forms.Form):
    """Official explanation submitted by a company named in a fraud allegation."""

    response_text = forms.CharField(
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3, "placeholder": "Provide official company clarification..."}
        )
    )


class AdminCaseDecisionForm(forms.Form):
    """Admin investigation status, decision notes, and optional verified warning publication."""

    new_status = forms.ChoiceField(
        choices=FraudCase.Status.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    decision_notes = forms.CharField(
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3})
    )
    publish_warning = forms.BooleanField(
        required=False,
        label="Publish verified public warning on Trust Registry (only for Verified Findings)",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    public_warning_summary = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "placeholder": "Public non-sensitive warning summary (never expose candidate personal data)",
            }
        ),
    )


class AppealForm(forms.Form):
    """Formal appeal / correction request for a fraud case decision or published warning."""

    reason = forms.CharField(
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3, "placeholder": "Explain what needs correction or re-evaluation..."}
        )
    )
    supporting_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )
    supporting_document = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )


class AdminAppealReviewForm(forms.Form):
    """Admin review decision for an appeal."""

    decision_status = forms.ChoiceField(
        choices=(
            (Appeal.Status.ACCEPTED, "Accept Appeal & Correct Record"),
            (Appeal.Status.REJECTED, "Reject Appeal"),
        ),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    review_decision = forms.CharField(
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2})
    )
    retract_public_warning = forms.BooleanField(
        required=False,
        label="Retract published public warning if appeal is accepted",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
