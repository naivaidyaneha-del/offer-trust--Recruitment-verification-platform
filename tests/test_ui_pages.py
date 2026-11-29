"""End-to-end template rendering checks across all public and role-based UI pages."""
from django.urls import reverse

from tests.base import OfferTrustTestCase
from trust_registry.models import FraudCase
from trust_registry.services import create_fraud_case
from vault.services import create_consent_grant
from verification.services.offer_workflow import hr_confirm_offer, process_uploaded_offer


class UIPageRenderTests(OfferTrustTestCase):
    def test_salary_vault_field_options_use_separate_rows(self):
        admin_user = self.create_admin()
        bundle = self.create_verified_company_bundle(admin_user=admin_user)
        candidate = self.create_candidate()
        offer = process_uploaded_offer(candidate_user=candidate, uploaded_file=self.make_legitimate_pdf())
        hr_confirm_offer(offer, hr_profile=bundle["hr_profile"])
        self.client.force_login(candidate)

        response = self.client.get(reverse("vault:salary_vault"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="ot-vault-field-options')
        self.assertContains(response, 'class="ot-vault-option"', count=3)
        self.assertContains(response, 'type="checkbox"', count=3)

    def test_public_passport_page_has_scanner_and_manual_lookup(self):
        response = self.client.get(reverse("verification:public_verify_landing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="startPassportScanner"')
        self.assertContains(response, 'id="passportScannerVideo"')
        self.assertContains(response, 'id="passportQuery"')
        self.assertContains(response, 'id="passportQrImage"')
        self.assertContains(response, 'id="chatMic"')
        self.assertContains(response, 'id="chatVoiceToggle"')
        self.assertContains(response, 'aria-label="Conversation messages"')

    def test_all_public_and_authenticated_pages_render_cleanly(self):
        admin_user = self.create_admin()
        bundle1 = self.create_verified_company_bundle(admin_user=admin_user)
        bundle2 = self.create_verified_company_bundle(
            admin_user=admin_user,
            name="AetherFin Analytics Ltd",
            domain="aetherfin.demo",
            cin="U67190MH2020PLC234567",
            hr_email="rohan.mehta@aetherfin.demo",
            hr_name="Rohan Mehta",
            owner_email="owner@aetherfin.demo",
        )
        candidate = self.create_candidate()

        offer = process_uploaded_offer(candidate_user=candidate, uploaded_file=self.make_legitimate_pdf())
        passport = hr_confirm_offer(offer, hr_profile=bundle1["hr_profile"])
        grant = create_consent_grant(
            candidate=candidate,
            compensation_record=offer.compensation_record,
            recipient_email=bundle2["hr_user"].email,
            recipient_organization=bundle2["company"].name,
            purpose="UI verify",
            shared_fields=["annual_ctc", "job_role"],
            expiry_hours=24,
        )
        case = create_fraud_case(
            reporter=candidate,
            suspected_company_name=bundle1["company"].name,
            suspected_domain_or_email="scam@gmail.com",
            category=FraudCase.Category.FEE_DEMAND,
            title="UI Case Check",
            description="Test case",
            company=bundle1["company"],
        )

        # Public pages
        for url in (
            reverse("core:landing"),
            reverse("core:login"),
            reverse("core:register"),
            reverse("verification:public_verify_landing"),
            reverse("verification:public_verify_token", kwargs={"token": passport.verification_token}),
            reverse("verification:passport_qr", kwargs={"passport_id": passport.passport_id}),
            reverse("trust_registry:public_registry"),
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Failed GET {url}")

        # Candidate pages (including landing when authenticated!)
        self.client.force_login(candidate)
        for url in (
            reverse("core:landing"),
            reverse("core:candidate_dashboard"),
            reverse("verification:upload_offer"),
            reverse("verification:offer_detail", kwargs={"offer_id": offer.id}),
            reverse("verification:passport_detail", kwargs={"passport_id": passport.passport_id}),
            reverse("vault:salary_vault"),
            reverse("trust_registry:fraud_center"),
            reverse("trust_registry:case_detail", kwargs={"case_id": case.id}),
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Failed candidate GET {url}")

        # HR pages
        self.client.force_login(bundle2["hr_user"])
        self.assertEqual(self.client.get(reverse("core:hr_dashboard")).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("vault:consent_share_view", kwargs={"access_token": grant.access_token})).status_code,
            200,
        )

        # Company pages
        self.client.force_login(bundle1["owner"])
        self.assertEqual(self.client.get(reverse("core:company_dashboard")).status_code, 200)

        # Admin pages
        self.client.force_login(admin_user)
        self.assertEqual(self.client.get(reverse("core:admin_dashboard")).status_code, 200)
