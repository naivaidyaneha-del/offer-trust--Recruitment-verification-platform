"""Shared base TestCase with isolated temporary storage and synthetic demo fixtures."""
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from core.management.commands.seed_demo import generate_offer_pdf_bytes
from core.models import CandidateProfile, Company, HRProfile, User
from core.services.company_verification import validate_and_inspect_cin


class OfferTrustTestCase(TestCase):
    """Base TestCase isolating private_media, private_keys, and demo_samples per test."""

    def setUp(self):
        super().setUp()
        self._tmp_dir = tempfile.TemporaryDirectory()
        base = Path(self._tmp_dir.name)
        media_dir = base / "private_media"
        keys_dir = base / "private_keys"
        samples_dir = base / "demo_samples"
        media_dir.mkdir(parents=True, exist_ok=True)
        keys_dir.mkdir(parents=True, exist_ok=True)
        samples_dir.mkdir(parents=True, exist_ok=True)
        self._settings_override = override_settings(
            PRIVATE_MEDIA_ROOT=media_dir,
            PRIVATE_KEYS_ROOT=keys_dir,
            DEMO_SAMPLES_ROOT=samples_dir,
        )
        self._settings_override.enable()
        self.addCleanup(self._cleanup_temp)

    def _cleanup_temp(self):
        import gc
        gc.collect()
        self._settings_override.disable()
        try:
            self._tmp_dir.cleanup()
        except Exception:
            pass

    def create_candidate(self, email="candidate@test.local", full_name="Aarav Sharma"):
        user = User.objects.create_user(
            username=email,
            email=email,
            password="StrongPassword@123",
            full_name=full_name,
            role=User.Role.CANDIDATE,
        )
        CandidateProfile.objects.create(user=user)
        return user

    def create_admin(self, email="admin@test.local"):
        return User.objects.create_user(
            username=email,
            email=email,
            password="AdminPassword@123",
            full_name="System Admin",
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )

    def create_verified_company_bundle(
        self,
        *,
        admin_user,
        name="Veridian Tech Solutions Pvt Ltd",
        domain="veridiantech.demo",
        cin="U72200KA2019PTC123456",
        hr_email="priya.nair@veridiantech.demo",
        hr_name="Priya Nair",
        owner_email="owner@veridiantech.demo",
    ):
        owner = User.objects.create_user(
            username=owner_email,
            email=owner_email,
            password="StrongPassword@123",
            full_name="Company Owner",
            role=User.Role.COMPANY,
        )
        company = Company.objects.create(
            name=name,
            legal_name=name.upper(),
            cin_number=cin,
            official_domain=domain,
            owner=owner,
            verification_status=Company.VerificationStatus.VERIFIED,
            mca_check_status="SYNTHETIC_MATCH",
            mca_details_json=validate_and_inspect_cin(cin),
            verified_by=admin_user,
            verified_at=timezone.now(),
        )
        hr_user = User.objects.create_user(
            username=hr_email,
            email=hr_email,
            password="StrongPassword@123",
            full_name=hr_name,
            role=User.Role.HR,
        )
        hr_profile = HRProfile.objects.create(
            user=hr_user,
            company=company,
            employee_id="EMP-HR-01",
            official_email=hr_email,
            designation="Talent Acquisition Lead",
            authority_status=HRProfile.AuthorityStatus.AUTHORIZED,
            authorized_by=owner,
            authorized_at=timezone.now(),
        )
        return {"owner": owner, "company": company, "hr_user": hr_user, "hr_profile": hr_profile}

    def make_suspicious_pdf(self, name="demo_a.pdf"):
        pdf_bytes = generate_offer_pdf_bytes(
            company_header="Veridian Tech Solutions Pvt Ltd",
            subtitle="Suspicious Test Letter",
            offer_date="2026-11-24",
            offer_ref="VTS/HR/2026/9941",
            candidate_name="Aarav Sharma",
            role="Cloud Software Engineer",
            ctc="INR 14,50,000 per annum",
            joining_date="2026-12-15",
            hr_name="Vikram Rao",
            hr_email="recruitment.veridian@gmail.com",
            body_paragraphs=[
                "Dear Aarav Sharma, Congratulations on your offer.",
                "Please pay a refundable security deposit of Rs. 4,500 via UPI before joining.",
            ],
        )
        return SimpleUploadedFile(name, pdf_bytes, content_type="application/pdf")

    def make_legitimate_pdf(self, name="demo_b.pdf", candidate_name="Aarav Sharma", ref="VTS-OFF-2026-0412"):
        pdf_bytes = generate_offer_pdf_bytes(
            company_header="Veridian Tech Solutions Pvt Ltd",
            subtitle="Verified Employer Offer",
            offer_date="2026-11-20",
            offer_ref=ref,
            candidate_name=candidate_name,
            role="Backend Systems Engineer",
            ctc="INR 16,00,000 per annum",
            joining_date="2027-01-05",
            hr_name="Priya Nair",
            hr_email="priya.nair@veridiantech.demo",
            body_paragraphs=[
                f"Dear {candidate_name}, We are pleased to welcome you to Veridian Tech Solutions Pvt Ltd.",
                "No recruitment fees or deposits are requested at any stage.",
            ],
        )
        return SimpleUploadedFile(name, pdf_bytes, content_type="application/pdf")
