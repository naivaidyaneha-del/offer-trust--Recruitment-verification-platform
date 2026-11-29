"""Forms for authentication, registration, company management, and admin actions."""
from django import forms
from django.contrib.auth.forms import UserCreationForm

from core.models import CandidateProfile, Company, HRProfile, User


class RegistrationForm(UserCreationForm):
    """Multi-role registration form supporting Candidate, Company, and HR accounts."""

    ROLE_CHOICES = (
        (User.Role.CANDIDATE, "Candidate (Verify Offers & Manage Salary Vault)"),
        (User.Role.COMPANY, "Company Representative (Register Identity & Authorize HR)"),
        (User.Role.HR, "HR Representative (Verify & Issue Offer Passports)"),
    )

    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., Aarav Sharma"}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "name@example.com"}),
    )
    role = forms.ChoiceField(
        choices=ROLE_CHOICES,
        widget=forms.Select(attrs={"class": "form-select", "id": "id_role_select"}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional phone"}),
    )

    # Company registration fields
    company_name = forms.CharField(
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Registered Company Name"}),
    )
    official_domain = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "company.com"}),
    )
    cin_number = forms.CharField(
        max_length=21,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., U72200KA2019PTC123456"}),
    )

    # HR registration fields
    hr_company = forms.ModelChoiceField(
        queryset=Company.objects.all(),
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    hr_designation = forms.CharField(
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Talent Acquisition Lead"}),
    )
    hr_employee_id = forms.CharField(
        max_length=60,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "EMP-1042"}),
    )

    class Meta:
        model = User
        fields = ("full_name", "email", "role", "phone", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].widget.attrs.update({"class": "form-control"})
        self.fields["password2"].widget.attrs.update({"class": "form-control"})

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        email = cleaned.get("email", "")

        if role == User.Role.COMPANY:
            if not cleaned.get("company_name"):
                self.add_error("company_name", "Company name is required for Company Representative accounts.")
            if not cleaned.get("official_domain"):
                self.add_error("official_domain", "Official corporate domain is required.")
        elif role == User.Role.HR:
            hr_company = cleaned.get("hr_company")
            if not hr_company:
                self.add_error("hr_company", "Select the company you represent.")
            elif "@" in email:
                domain = email.split("@")[-1].lower()
                if hr_company.official_domain and domain != hr_company.official_domain.lower():
                    self.add_error(
                        "email",
                        f"HR email domain ({domain}) must match {hr_company.name}'s official domain ({hr_company.official_domain}).",
                    )
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.username = self.cleaned_data["email"]
        user.full_name = self.cleaned_data["full_name"]
        user.role = self.cleaned_data["role"]
        user.phone = self.cleaned_data.get("phone", "")
        if commit:
            user.save()
            if user.role == User.Role.CANDIDATE:
                CandidateProfile.objects.create(user=user)
            elif user.role == User.Role.COMPANY:
                from core.services.company_verification import validate_and_inspect_cin

                cin_info = validate_and_inspect_cin(self.cleaned_data.get("cin_number", ""))
                Company.objects.create(
                    name=self.cleaned_data["company_name"].strip(),
                    legal_name=self.cleaned_data["company_name"].strip(),
                    cin_number=(self.cleaned_data.get("cin_number") or "").strip().upper(),
                    official_domain=self.cleaned_data["official_domain"].strip().lower(),
                    owner=user,
                    verification_status=Company.VerificationStatus.PENDING,
                    mca_check_status=cin_info["status"],
                    mca_details_json=cin_info,
                )
            elif user.role == User.Role.HR:
                HRProfile.objects.create(
                    user=user,
                    company=self.cleaned_data["hr_company"],
                    official_email=user.email,
                    designation=self.cleaned_data.get("hr_designation") or "HR Representative",
                    employee_id=self.cleaned_data.get("hr_employee_id") or "",
                    authority_status=HRProfile.AuthorityStatus.PENDING,
                )
        return user


class LoginForm(forms.Form):
    """Email and password authentication form."""

    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "name@example.com"}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Enter password"}),
    )


class CompanyProfileForm(forms.ModelForm):
    """Form for registering or updating a company's official identity and CIN."""

    class Meta:
        model = Company
        fields = ("name", "legal_name", "cin_number", "official_domain", "website", "headquarters", "industry")
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "legal_name": forms.TextInput(attrs={"class": "form-control"}),
            "cin_number": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., U72200KA2019PTC123456"}),
            "official_domain": forms.TextInput(attrs={"class": "form-control", "placeholder": "company.com"}),
            "website": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://company.com"}),
            "headquarters": forms.TextInput(attrs={"class": "form-control"}),
            "industry": forms.TextInput(attrs={"class": "form-control"}),
        }
