"""Tests for explainable fraud risk engine, CIN checks, and HR verification boundaries."""
from django.urls import reverse

from core.services.company_verification import validate_and_inspect_cin
from tests.base import OfferTrustTestCase
from verification.models import Offer
from verification.services.offer_workflow import (
    hr_confirm_offer,
    hr_dispute_offer,
    process_uploaded_offer,
    request_hr_verification,
)


class RiskEngineAndVerificationTests(OfferTrustTestCase):
    def test_cin_structural_validation_and_synthetic_match(self):
        matched = validate_and_inspect_cin("U72200KA2019PTC123456")
        self.assertTrue(matched["valid_format"])
        self.assertEqual(matched["status"], "SYNTHETIC_MATCH")
        self.assertEqual(matched["decoded"]["state_name"], "Karnataka")

        invalid = validate_and_inspect_cin("INVALID-CIN")
        self.assertFalse(invalid["valid_format"])
        self.assertEqual(invalid["status"], "CIN_INVALID")

    def test_risk_engine_flags_fee_demand_and_domain_mismatch(self):
        admin_user = self.create_admin()
        self.create_verified_company_bundle(admin_user=admin_user)
        candidate_user = self.create_candidate()

        offer = process_uploaded_offer(
            candidate_user=candidate_user,
            uploaded_file=self.make_suspicious_pdf(),
        )
        codes = {s["code"] for s in offer.risk_signals_json}
        self.assertIn("RECRUITER_DOMAIN_MISMATCH", codes)
        self.assertIn("RECRUITMENT_PAYMENT_DEMAND", codes)
        self.assertIn("HR_NOT_AUTHORIZED_OR_CONFIRMED", codes)
        self.assertEqual(offer.risk_score, 70)
        self.assertEqual(offer.risk_band, Offer.RiskBand.HIGH)
        self.assertEqual(offer.verification_status, Offer.VerificationStatus.NEEDS_REVIEW)

    def test_hr_confirmation_and_cross_company_isolation(self):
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
        candidate_user = self.create_candidate()
        other_candidate = self.create_candidate(email="other@test.local", full_name="Neha")

        offer = process_uploaded_offer(
            candidate_user=candidate_user,
            uploaded_file=self.make_legitimate_pdf(),
        )
        self.assertEqual(offer.company, bundle1["company"])

        request_hr_verification(offer, actor=candidate_user, target_company=bundle1["company"])
        self.assertEqual(offer.verification_status, Offer.VerificationStatus.PENDING_HR)

        with self.assertRaises(PermissionError):
            hr_confirm_offer(offer, hr_profile=bundle2["hr_profile"])

        self.client.force_login(other_candidate)
        self.assertEqual(
            self.client.get(reverse("verification:offer_detail", kwargs={"offer_id": offer.id})).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("verification:download_document", kwargs={"doc_id": offer.primary_document.id})
            ).status_code,
            403,
        )

        passport = hr_confirm_offer(offer, hr_profile=bundle1["hr_profile"], notes="Verified in HRIS")
        offer.refresh_from_db()
        self.assertEqual(offer.verification_status, Offer.VerificationStatus.VERIFIED)
        self.assertEqual(offer.risk_score, 0)
        self.assertEqual(passport.issuing_company_name, bundle1["company"].name)

    def test_hr_dispute_workflow(self):
        admin_user = self.create_admin()
        bundle = self.create_verified_company_bundle(admin_user=admin_user)
        candidate_user = self.create_candidate()

        offer = process_uploaded_offer(
            candidate_user=candidate_user,
            uploaded_file=self.make_suspicious_pdf(),
            selected_company=bundle["company"],
        )
        hr_dispute_offer(
            offer,
            hr_profile=bundle["hr_profile"],
            notes="Offer reference VTS/HR/2026/9941 does not exist in our HRIS.",
        )
        offer.refresh_from_db()
        self.assertEqual(offer.verification_status, Offer.VerificationStatus.DISPUTED)
