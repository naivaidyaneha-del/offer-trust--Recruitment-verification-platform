"""Forms for offer upload and HR verification actions."""
from django import forms

from core.models import Company


class OfferUploadForm(forms.Form):
    """Upload a recruitment offer PDF with optional company selection."""

    offer_pdf = forms.FileField(
        label="Offer Letter PDF",
        widget=forms.ClearableFileInput(
            attrs={"class": "form-control", "accept": "application/pdf,.pdf"}
        ),
    )
    company = forms.ModelChoiceField(
        queryset=Company.objects.all().order_by("name"),
        required=False,
        empty_label="Auto-detect company from offer letter",
        widget=forms.Select(attrs={"class": "form-select"}),
    )


class RequestHRVerificationForm(forms.Form):
    """Select target company and optional note when requesting HR confirmation."""

    company = forms.ModelChoiceField(
        queryset=Company.objects.filter(verification_status=Company.VerificationStatus.VERIFIED).order_by("name"),
        required=True,
        empty_label="Select verified employer...",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    notes = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 2, "placeholder": "Optional message for authorized HR..."}
        ),
    )
