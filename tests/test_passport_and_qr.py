"""Tests for Digital Offer Passport, Ed25519 signatures, QR public privacy, and revocation."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from tests.base import OfferTrustTestCase
from verification.models import Offer, OfferPassport
from verification.services.offer_workflow import hr_confirm_offer, process_uploaded_offer
from verification.services.passport_service import revoke_offer_passport, verify_passport_signature


class PassportAndQRTests(OfferTrustTestCase):
    def test_passport_signature_qr_privacy_and_revocation(self):
        admin_user = self.create_admin()
        bundle = self.create_verified_company_bundle(admin_user=admin_user)
        candidate_user = self.create_candidate()

        offer = process_uploaded_offer(
            candidate_user=candidate_user,
            uploaded_file=self.make_legitimate_pdf(),
        )
        passport = hr_confirm_offer(offer, hr_profile=bundle["hr_profile"])

        info = verify_passport_signature(passport)
        self.assertTrue(info["signature_valid"])
        self.assertTrue(info["is_currently_valid"])
        self.assertTrue(passport.qr_image.name.endswith(".png"))

        public_url = reverse("verification:public_verify_token", kwargs={"token": passport.verification_token})
        resp = self.client.get(public_url)
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode("utf-8")
        self.assertIn(passport.passport_id, body)
        self.assertIn("Veridian Tech Solutions", body)
        self.assertNotIn("16,00,000", body)
        self.assertNotIn("Aarav Sharma", body)

        # Tampering check
        original_payload = dict(passport.receipt_payload_json)
        passport.receipt_payload_json["issuing_company_name"] = "Tampered Corp"
        tampered_info = verify_passport_signature(passport)
        self.assertFalse(tampered_info["signature_valid"])
        self.assertFalse(tampered_info["is_currently_valid"])
        passport.receipt_payload_json = original_payload

        # Revocation check
        revoke_offer_passport(
            passport,
            actor=bundle["hr_user"],
            reason="Candidate declined offer / rescinded.",
        )
        passport.refresh_from_db()
        offer.refresh_from_db()
        self.assertEqual(passport.effective_status, OfferPassport.ConfirmationStatus.REVOKED)
        self.assertEqual(offer.verification_status, Offer.VerificationStatus.REVOKED)

        resp_after = self.client.get(public_url)
        self.assertIn("REVOKED", resp_after.content.decode("utf-8"))

    def test_expired_passport_reports_expired(self):
        admin_user = self.create_admin()
        bundle = self.create_verified_company_bundle(admin_user=admin_user)
        candidate_user = self.create_candidate()

        offer = process_uploaded_offer(
            candidate_user=candidate_user,
            uploaded_file=self.make_legitimate_pdf(),
        )
        passport = hr_confirm_offer(offer, hr_profile=bundle["hr_profile"])
        passport.expires_at = timezone.now() - timedelta(minutes=5)
        passport.save(update_fields=["expires_at"])

        info = verify_passport_signature(passport)
        self.assertEqual(info["effective_status"], OfferPassport.ConfirmationStatus.EXPIRED)
        self.assertFalse(info["is_currently_valid"])
