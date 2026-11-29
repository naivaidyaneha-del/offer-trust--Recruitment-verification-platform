"""Tests for PDF upload validation, extraction, SHA-256 hashing, and RapidFuzz duplicate detection."""
from django.core.files.uploadedfile import SimpleUploadedFile

from core.management.commands.seed_demo import generate_offer_pdf_bytes
from tests.base import OfferTrustTestCase
from verification.models import Offer
from verification.services.offer_intelligence import extract_offer_intelligence, validate_pdf_upload
from verification.services.offer_workflow import process_uploaded_offer


class IntelligenceAndDuplicateTests(OfferTrustTestCase):
    def test_pdf_upload_rejects_non_pdf_and_spoofed_magic_bytes(self):
        fake_ext = SimpleUploadedFile("letter.txt", b"hello", content_type="text/plain")
        with self.assertRaises(ValueError):
            validate_pdf_upload(fake_ext)

        spoofed_pdf = SimpleUploadedFile("malicious.pdf", b"<html>not a pdf</html>", content_type="application/pdf")
        with self.assertRaises(ValueError):
            validate_pdf_upload(spoofed_pdf)

    def test_intelligence_does_not_invent_missing_fields_and_detects_date_conflict(self):
        sparse_pdf = generate_offer_pdf_bytes(
            company_header="Unknown Startup Inc",
            subtitle="Minimal Letter",
            offer_date="2026-12-20",
            offer_ref="",
            candidate_name="Aarav Sharma",
            role="",
            ctc="",
            joining_date="2026-11-01",
            hr_name="",
            hr_email="",
            body_paragraphs=["Offer letter missing several details and with inverted joining date."],
        )
        intel = extract_offer_intelligence(sparse_pdf, "sparse.pdf", candidate_name_hint="Aarav Sharma")
        self.assertEqual(intel["field_status"]["offer_reference_number"], "MISSING")
        self.assertEqual(intel["field_status"]["recruiter_email"], "MISSING")
        self.assertEqual(intel["fields"]["offer_reference_number"], "")
        conflict_codes = {c["code"] for c in intel["consistency_checks"]}
        self.assertIn("DATE_ORDER_CONFLICT", conflict_codes)
        self.assertIn("MISSING_CRITICAL_FIELDS", conflict_codes)

    def test_exact_sha256_and_rapidfuzz_similarity_without_inflating_risk_score(self):
        admin_user = self.create_admin()
        self.create_verified_company_bundle(admin_user=admin_user)
        candidate_user = self.create_candidate()
        other_candidate = self.create_candidate(email="other@test.local", full_name="Riya Kapoor")

        legitimate = self.make_legitimate_pdf()
        raw_bytes = legitimate.read()
        legitimate.seek(0)

        offer1 = process_uploaded_offer(candidate_user=candidate_user, uploaded_file=legitimate)
        self.assertEqual(offer1.duplicate_status, Offer.DuplicateStatus.NONE)
        base_risk_score = offer1.risk_score

        dup_file = SimpleUploadedFile("copy_b.pdf", raw_bytes, content_type="application/pdf")
        offer2 = process_uploaded_offer(candidate_user=candidate_user, uploaded_file=dup_file)
        self.assertEqual(offer2.duplicate_status, Offer.DuplicateStatus.EXACT_DUPLICATE)
        self.assertEqual(offer2.primary_document.sha256_hash, offer1.primary_document.sha256_hash)
        self.assertEqual(offer2.risk_score, base_risk_score)

        similar_file = self.make_legitimate_pdf(
            name="similar_b.pdf",
            candidate_name="Riya Kapoor",
            ref="VTS-OFF-2026-0499",
        )
        offer3 = process_uploaded_offer(candidate_user=other_candidate, uploaded_file=similar_file)
        self.assertEqual(offer3.duplicate_status, Offer.DuplicateStatus.SIMILAR_DOCUMENT)
        self.assertGreaterEqual(offer3.duplicate_matches_json[0]["similarity_percent"], 78.0)
        self.assertEqual(offer3.risk_score, base_risk_score)

        # Uploading an offer addressed to a different candidate triggers DOCUMENT_INFORMATION_CONFLICTS (+15)
        mismatched_file = SimpleUploadedFile("aarav_letter_for_riya.pdf", raw_bytes, content_type="application/pdf")
        offer4 = process_uploaded_offer(candidate_user=other_candidate, uploaded_file=mismatched_file)
        self.assertEqual(offer4.risk_score, base_risk_score + 15)
