"""Tests for Evidence-Based Fraud Reporting, Trust Registry privacy, Company Response, and Appeals."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from tests.base import OfferTrustTestCase
from trust_registry.models import Appeal, FraudCase
from trust_registry.services import (
    admin_decide_case,
    admin_review_appeal,
    create_fraud_case,
    submit_appeal,
    submit_company_response,
)


class FraudRegistryAndAppealsTests(OfferTrustTestCase):
    def test_allegations_not_auto_published_and_appeal_retraction_workflow(self):
        admin_user = self.create_admin()
        bundle = self.create_verified_company_bundle(admin_user=admin_user)
        candidate_user = self.create_candidate()
        other_candidate = self.create_candidate(email="other@test.local", full_name="Neha")
        company = bundle["company"]
        company_owner = bundle["owner"]

        evidence = SimpleUploadedFile("upi_notice.txt", b"Pay Rs 4500 via UPI", content_type="text/plain")
        case = create_fraud_case(
            reporter=candidate_user,
            suspected_company_name=company.name,
            suspected_domain_or_email="recruitment.veridian@gmail.com",
            category=FraudCase.Category.FEE_DEMAND,
            title="Fake Gmail recruiter demanding laptop deposit",
            description="Received fake offer asking for Rs. 4,500 deposit.",
            company=company,
            evidence_file=evidence,
            evidence_description="Text notice of UPI request",
        )

        registry_url = reverse("trust_registry:public_registry")
        self.assertNotIn("Fake Gmail recruiter", self.client.get(registry_url).content.decode("utf-8"))

        self.client.force_login(other_candidate)
        self.assertEqual(
            self.client.get(reverse("trust_registry:case_detail", kwargs={"case_id": case.id})).status_code,
            403,
        )
        ev_id = case.evidences.first().id
        self.assertEqual(
            self.client.get(reverse("trust_registry:download_evidence", kwargs={"evidence_id": ev_id})).status_code,
            403,
        )

        submit_company_response(
            case=case,
            responder=company_owner,
            response_text="Confirmed: recruitment.veridian@gmail.com is an unauthorized impersonator.",
        )
        case.refresh_from_db()
        self.assertIn("impersonator", case.company_response)

        admin_decide_case(
            case=case,
            admin_user=admin_user,
            new_status=FraudCase.Status.RESOLVED_VERIFIED_WARNING,
            decision_notes="Verified impersonation via unauthorized Gmail address.",
            publish_warning=True,
            public_warning_summary="Warning: recruitment.veridian@gmail.com is impersonating Veridian Tech Solutions.",
        )
        registry_html = self.client.get(registry_url).content.decode("utf-8")
        self.assertIn("recruitment.veridian@gmail.com", registry_html)
        self.assertNotIn(candidate_user.email, registry_html)

        appeal = submit_appeal(
            case=case,
            appellant=company_owner,
            reason="Impersonating domain taken down; request registry archival.",
        )
        admin_review_appeal(
            appeal=appeal,
            admin_user=admin_user,
            decision_status=Appeal.Status.ACCEPTED,
            review_decision="Domain confirmed suspended; warning archived.",
            retract_public_warning=True,
        )
        case.refresh_from_db()
        self.assertFalse(case.public_warning_published)
        self.assertNotIn("recruitment.veridian@gmail.com", self.client.get(registry_url).content.decode("utf-8"))
