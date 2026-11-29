"""Idempotent management command to populate clearly labelled synthetic Offer Trust demo data and PDFs."""
import io
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from core.models import CandidateProfile, Company, HRProfile, User
from core.services.company_verification import validate_and_inspect_cin
from trust_registry.models import FraudCase
from trust_registry.services import create_fraud_case
from vault.models import ConsentGrant
from vault.services import create_consent_grant
from verification.models import Offer
from verification.services.offer_workflow import (
    hr_confirm_offer,
    process_uploaded_offer,
    request_hr_verification,
)


def generate_offer_pdf_bytes(
    *,
    company_header: str,
    subtitle: str,
    offer_date: str,
    offer_ref: str,
    candidate_name: str,
    role: str,
    ctc: str,
    joining_date: str,
    hr_name: str,
    hr_email: str,
    body_paragraphs: list[str],
) -> bytes:
    """Render a clean, readable synthetic PDF offer letter using ReportLab."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Header bar
    pdf.setFillColorRGB(0.04, 0.10, 0.18)
    pdf.rect(0, height - 85, width, 85, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(48, height - 42, company_header)
    pdf.setFont("Helvetica", 10)
    pdf.drawString(48, height - 62, subtitle)

    y = height - 125
    pdf.setFillColorRGB(0.1, 0.1, 0.15)
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawString(48, y, "OFFER OF EMPLOYMENT (SYNTHETIC HACKATHON SAMPLE)")
    y -= 28

    pdf.setFont("Helvetica", 10.5)
    fields = [
        ("Company Name", company_header),
        ("Offer Reference Number", offer_ref),
        ("Offer Date", offer_date),
        ("Candidate Name", candidate_name),
        ("Job Designation", role),
        ("Annual CTC", ctc),
        ("Joining Date", joining_date),
        ("HR Contact", hr_name),
        ("HR Email", hr_email),
    ]
    for label, value in fields:
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(48, y, f"{label}:")
        pdf.setFont("Helvetica", 10)
        pdf.drawString(205, y, value)
        y -= 18

    y -= 14
    pdf.setFont("Helvetica", 10.5)
    for para in body_paragraphs:
        for line_start in range(0, len(para), 88):
            pdf.drawString(48, y, para[line_start : line_start + 88])
            y -= 15
        y -= 8

    pdf.setFont("Helvetica-Oblique", 8.5)
    pdf.setFillColorRGB(0.4, 0.45, 0.5)
    pdf.drawString(
        48,
        42,
        "Synthetic demonstration document generated for Offer Trust hackathon evaluation only.",
    )
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


class Command(BaseCommand):
    help = "Seed synthetic hackathon demo users, companies, sample PDFs (Demo A & Demo B), and sample records."

    def handle(self, *args, **options):
        self.stdout.write("Seeding Offer Trust synthetic demo dataset...")

        # 1. Users
        admin_user, created = User.objects.get_or_create(
            email="admin@offertrust.local",
            defaults={
                "username": "admin@offertrust.local",
                "full_name": "Offer Trust Moderator",
                "role": User.Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
                "is_demo_account": True,
            },
        )
        if created:
            admin_user.set_password("AdminPass@2026!")
            admin_user.save()

        candidate_user, created = User.objects.get_or_create(
            email="aarav.sharma@demo.offertrust.local",
            defaults={
                "username": "aarav.sharma@demo.offertrust.local",
                "full_name": "Aarav Sharma",
                "role": User.Role.CANDIDATE,
                "is_demo_account": True,
            },
        )
        if created:
            candidate_user.set_password("DemoPass@2026!")
            candidate_user.save()
        CandidateProfile.objects.get_or_create(
            user=candidate_user,
            defaults={
                "headline": "Backend & Cloud Software Engineer",
                "location": "Bengaluru, India",
                "institution_or_college": "National Institute of Technology",
            },
        )

        veridian_owner, created = User.objects.get_or_create(
            email="company.admin@veridiantech.demo",
            defaults={
                "username": "company.admin@veridiantech.demo",
                "full_name": "Meera Krishnan",
                "role": User.Role.COMPANY,
                "is_demo_account": True,
            },
        )
        if created:
            veridian_owner.set_password("DemoPass@2026!")
            veridian_owner.save()

        nexus_owner, created = User.objects.get_or_create(
            email="company.admin@nexusdigitallabs.demo",
            defaults={
                "username": "company.admin@nexusdigitallabs.demo",
                "full_name": "Kabir Malhotra",
                "role": User.Role.COMPANY,
                "is_demo_account": True,
            },
        )
        if created:
            nexus_owner.set_password("DemoPass@2026!")
            nexus_owner.save()

        # 2. Companies
        veridian_cin = "U72200KA2019PTC123456"
        veridian, _ = Company.objects.get_or_create(
            official_domain="veridiantech.demo",
            defaults={
                "name": "Veridian Tech Solutions Pvt Ltd",
                "legal_name": "VERIDIAN TECH SOLUTIONS PRIVATE LIMITED",
                "cin_number": veridian_cin,
                "website": "https://veridiantech.demo",
                "headquarters": "Bengaluru, Karnataka",
                "industry": "Enterprise Cloud & FinTech Software",
                "owner": veridian_owner,
                "verification_status": Company.VerificationStatus.VERIFIED,
                "mca_check_status": "SYNTHETIC_MATCH",
                "mca_details_json": validate_and_inspect_cin(veridian_cin),
                "verified_by": admin_user,
                "verified_at": timezone.now(),
                "verification_notes": "Synthetic demo employer pre-verified for hackathon showcase.",
                "is_demo_company": True,
            },
        )

        aether_cin = "U67190MH2020PLC234567"
        aetherfin, _ = Company.objects.get_or_create(
            official_domain="aetherfin.demo",
            defaults={
                "name": "AetherFin Analytics Ltd",
                "legal_name": "AETHERFIN ANALYTICS LIMITED",
                "cin_number": aether_cin,
                "website": "https://aetherfin.demo",
                "headquarters": "Mumbai, Maharashtra",
                "industry": "Financial Analytics",
                "verification_status": Company.VerificationStatus.VERIFIED,
                "mca_check_status": "SYNTHETIC_MATCH",
                "mca_details_json": validate_and_inspect_cin(aether_cin),
                "verified_by": admin_user,
                "verified_at": timezone.now(),
                "is_demo_company": True,
            },
        )

        nexus_cin = "U72900DL2022PTC345678"
        Company.objects.get_or_create(
            official_domain="nexusdigitallabs.demo",
            defaults={
                "name": "Nexus Digital Labs Pvt Ltd",
                "legal_name": "NEXUS DIGITAL LABS PRIVATE LIMITED",
                "cin_number": nexus_cin,
                "headquarters": "New Delhi, Delhi",
                "industry": "Digital Consulting",
                "owner": nexus_owner,
                "verification_status": Company.VerificationStatus.PENDING,
                "mca_check_status": "SYNTHETIC_MATCH",
                "mca_details_json": validate_and_inspect_cin(nexus_cin),
                "is_demo_company": True,
            },
        )

        # 3. HR Representatives
        hr_priya_user, created = User.objects.get_or_create(
            email="priya.nair@veridiantech.demo",
            defaults={
                "username": "priya.nair@veridiantech.demo",
                "full_name": "Priya Nair",
                "role": User.Role.HR,
                "is_demo_account": True,
            },
        )
        if created:
            hr_priya_user.set_password("DemoPass@2026!")
            hr_priya_user.save()

        hr_priya, _ = HRProfile.objects.get_or_create(
            user=hr_priya_user,
            defaults={
                "company": veridian,
                "employee_id": "VTS-HR-007",
                "official_email": "priya.nair@veridiantech.demo",
                "designation": "Head of Talent Acquisition",
                "authority_status": HRProfile.AuthorityStatus.AUTHORIZED,
                "authorized_by": veridian_owner,
                "authorized_at": timezone.now(),
            },
        )

        hr_rohan_user, created = User.objects.get_or_create(
            email="rohan.mehta@aetherfin.demo",
            defaults={
                "username": "rohan.mehta@aetherfin.demo",
                "full_name": "Rohan Mehta",
                "role": User.Role.HR,
                "is_demo_account": True,
            },
        )
        if created:
            hr_rohan_user.set_password("DemoPass@2026!")
            hr_rohan_user.save()

        HRProfile.objects.get_or_create(
            user=hr_rohan_user,
            defaults={
                "company": aetherfin,
                "employee_id": "AF-HR-104",
                "official_email": "rohan.mehta@aetherfin.demo",
                "designation": "Senior HR Business Partner",
                "authority_status": HRProfile.AuthorityStatus.AUTHORIZED,
                "authorized_by": admin_user,
                "authorized_at": timezone.now(),
            },
        )

        # 4. Generate Demo A & Demo B synthetic PDFs in demo_samples/
        samples_dir = Path(settings.DEMO_SAMPLES_ROOT)
        samples_dir.mkdir(parents=True, exist_ok=True)

        demo_a_bytes = generate_offer_pdf_bytes(
            company_header="Veridian Tech Solutions Pvt Ltd",
            subtitle="Synthetic Impersonation Test Letter (DEMO A)",
            offer_date="2026-11-24",
            offer_ref="VTS/HR/2026/9941",
            candidate_name="Aarav Sharma",
            role="Cloud Software Engineer",
            ctc="INR 14,50,000 per annum",
            joining_date="2026-12-15",
            hr_name="Vikram Rao",
            hr_email="recruitment.veridian@gmail.com",
            body_paragraphs=[
                "Dear Aarav Sharma, Congratulations on your selection for the position of Cloud Software Engineer.",
                "IMPORTANT ONBOARDING REQUIREMENT: To confirm your laptop dispatch and background verification slot, please pay a refundable security deposit of Rs. 4,500 via UPI before joining.",
                "Failure to complete the registration fee payment within 24 hours may result in offer cancellation.",
            ],
        )
        (samples_dir / "DEMO_A_Suspicious_Offer.pdf").write_bytes(demo_a_bytes)

        demo_b_bytes = generate_offer_pdf_bytes(
            company_header="Veridian Tech Solutions Pvt Ltd",
            subtitle="CIN: U72200KA2019PTC123456 | Bengaluru, India (DEMO B)",
            offer_date="2026-11-20",
            offer_ref="VTS-OFF-2026-0412",
            candidate_name="Aarav Sharma",
            role="Backend Systems Engineer",
            ctc="INR 16,00,000 per annum",
            joining_date="2027-01-05",
            hr_name="Priya Nair",
            hr_email="priya.nair@veridiantech.demo",
            body_paragraphs=[
                "Dear Aarav Sharma, We are pleased to offer you full-time employment with Veridian Tech Solutions Pvt Ltd in our Core Platform team.",
                "No fees, security deposits, or upfront payments of any kind are charged during recruitment or onboarding.",
                "Please verify this offer via Offer Trust to receive your signed Digital Offer Passport.",
            ],
        )
        (samples_dir / "DEMO_B_Legitimate_Offer.pdf").write_bytes(demo_b_bytes)

        # 5. Seed initial showcase Offer + Verified Passport + Consent Grant + Fraud Case (idempotent)
        if not Offer.objects.filter(is_demo_sample=True).exists():
            preverified_pdf = generate_offer_pdf_bytes(
                company_header="AetherFin Analytics Ltd",
                subtitle="CIN: U67190MH2020PLC234567 | Mumbai, India",
                offer_date="2026-11-10",
                offer_ref="AF-IND-2026-118",
                candidate_name="Aarav Sharma",
                role="Data Platform Engineer",
                ctc="INR 15,00,000 per annum",
                joining_date="2026-12-20",
                hr_name="Rohan Mehta",
                hr_email="rohan.mehta@aetherfin.demo",
                body_paragraphs=[
                    "Dear Aarav Sharma, Welcome to AetherFin Analytics Ltd. This synthetic sample illustrates an already-verified offer passport.",
                    "AetherFin never requests payment or deposits from candidates.",
                ],
            )
            upload_obj = SimpleUploadedFile(
                "AetherFin_PreVerified_Sample.pdf",
                preverified_pdf,
                content_type="application/pdf",
            )
            sample_offer = process_uploaded_offer(
                candidate_user=candidate_user,
                uploaded_file=upload_obj,
                selected_company=aetherfin,
                is_demo_sample=True,
            )
            request_hr_verification(sample_offer, actor=candidate_user, target_company=aetherfin)
            hr_rohan_profile = HRProfile.objects.get(user=hr_rohan_user)
            hr_confirm_offer(
                sample_offer,
                hr_profile=hr_rohan_profile,
                notes="Pre-seeded hackathon verification example.",
            )
            if not ConsentGrant.objects.filter(candidate=candidate_user).exists():
                create_consent_grant(
                    candidate=candidate_user,
                    compensation_record=sample_offer.compensation_record,
                    recipient_email="priya.nair@veridiantech.demo",
                    recipient_organization="Veridian Tech Solutions Pvt Ltd",
                    purpose="Demo lateral offer compensation verification",
                    shared_fields=["annual_ctc", "job_role", "employer_confirmation_status"],
                    expiry_hours=72,
                )

        if not FraudCase.objects.exists():
            create_fraud_case(
                reporter=candidate_user,
                suspected_company_name="Veridian Tech Solutions Pvt Ltd",
                suspected_domain_or_email="recruitment.veridian@gmail.com",
                category=FraudCase.Category.FEE_DEMAND,
                title="Synthetic Demo Allegation: Upfront Rs. 4,500 Laptop Deposit Demand",
                description=(
                    "Synthetic demonstration report: An impersonator using a free Gmail address demanded a "
                    "Rs. 4,500 security deposit via UPI prior to joining. Pending Admin & Company investigation."
                ),
                company=veridian,
            )

        self.stdout.write(self.style.SUCCESS("Offer Trust synthetic demo data and PDFs are ready!"))
