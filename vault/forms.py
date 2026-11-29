"""Forms for candidate-controlled compensation consent grants."""
from django import forms

from vault.models import CompensationRecord, ConsentGrant


class ConsentGrantForm(forms.Form):
    """Create a recipient-specific, field-scoped, time-limited salary sharing consent grant."""

    EXPIRY_CHOICES = (
        ("24", "24 Hours"),
        ("72", "3 Days (72 Hours)"),
        ("168", "7 Days"),
        ("720", "30 Days"),
    )

    compensation_record = forms.ModelChoiceField(
        queryset=CompensationRecord.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    recipient_email = forms.EmailField(
        label="Authorized Recipient Email",
        widget=forms.EmailInput(
            attrs={"class": "form-control", "placeholder": "e.g., rohan.mehta@aetherfin.demo"}
        ),
    )
    recipient_organization = forms.CharField(
        max_length=200,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g., AetherFin Analytics Ltd"}
        ),
    )
    purpose = forms.CharField(
        max_length=255,
        initial="Pre-employment verified compensation check",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    shared_fields = forms.MultipleChoiceField(
        choices=ConsentGrant.ALLOWED_FIELDS,
        initial=["annual_ctc", "job_role", "employer_confirmation_status"],
        widget=forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"}),
    )
    expiry_hours = forms.ChoiceField(
        choices=EXPIRY_CHOICES,
        initial="72",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, candidate=None, **kwargs):
        super().__init__(*args, **kwargs)
        if candidate is not None:
            self.fields["compensation_record"].queryset = CompensationRecord.objects.filter(
                candidate=candidate,
                employer_confirmed=True,
            )
