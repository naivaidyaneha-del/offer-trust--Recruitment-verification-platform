"""Tests for DRF v1 REST API endpoints and authorization enforcement."""
from django.urls import reverse
from rest_framework.test import APIClient

from tests.base import OfferTrustTestCase
from verification.models import Offer


class APIEndpointsTests(OfferTrustTestCase):
    def test_api_end_to_end_verification_and_vault_flow(self):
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

        api = APIClient()

        health = api.get(reverse("api:health"))
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")

        api.force_authenticate(user=candidate_user)
        upload = api.post(
            reverse("api:offer_upload"),
            {"offer_pdf": self.make_legitimate_pdf()},
            format="multipart",
        )
        self.assertEqual(upload.status_code, 201)
        offer_id = upload.json()["id"]

        req_hr = api.post(
            reverse("api:offer_request_hr", kwargs={"offer_id": offer_id}),
            {"company_id": bundle1["company"].id},
            format="json",
        )
        self.assertEqual(req_hr.status_code, 200)
        self.assertEqual(req_hr.json()["verification_status"], "PENDING_HR")

        api.force_authenticate(user=other_candidate)
        self.assertEqual(
            api.get(reverse("api:offer_detail", kwargs={"offer_id": offer_id})).status_code,
            403,
        )

        api.force_authenticate(user=bundle1["hr_user"])
        decision = api.post(
            reverse("api:offer_hr_decision", kwargs={"offer_id": offer_id}),
            {"decision": "confirm", "notes": "Confirmed via API"},
            format="json",
        )
        self.assertEqual(decision.status_code, 200)
        self.assertEqual(decision.json()["status"], "VERIFIED")

        api.force_authenticate(user=None)
        offer = Offer.objects.get(id=offer_id)
        pub_verify = api.get(
            reverse("api:passport_verify", kwargs={"token": offer.passport.verification_token})
        )
        self.assertEqual(pub_verify.status_code, 200)
        pub_json = pub_verify.json()
        self.assertTrue(pub_json["is_valid"])
        self.assertTrue(pub_json["signature_valid"])
        self.assertNotIn("annual_ctc", pub_json)

        api.force_authenticate(user=candidate_user)
        grant_resp = api.post(
            reverse("api:vault_grants"),
            {
                "compensation_record_id": offer.compensation_record.id,
                "recipient_email": bundle2["hr_user"].email,
                "recipient_organization": bundle2["company"].name,
                "purpose": "API salary verify",
                "shared_fields": ["annual_ctc", "job_role"],
                "expiry_hours": 24,
            },
            format="json",
        )
        self.assertEqual(grant_resp.status_code, 201)
        token = grant_resp.json()["access_token"]
        grant_id = grant_resp.json()["id"]

        api.force_authenticate(user=bundle2["hr_user"])
        share_resp = api.get(reverse("api:vault_share", kwargs={"access_token": token}))
        self.assertEqual(share_resp.status_code, 200)
        self.assertIn("Verified Annual CTC", share_resp.json()["disclosed_fields"])

        self.assertEqual(api.get(reverse("api:analytics_overview")).status_code, 403)
        api.force_authenticate(user=admin_user)
        analytics = api.get(reverse("api:analytics_overview"))
        self.assertEqual(analytics.status_code, 200)
        self.assertGreaterEqual(analytics.json()["issuer_verified"], 1)

        api.force_authenticate(user=candidate_user)
        rev = api.post(reverse("api:vault_grant_revoke", kwargs={"grant_id": grant_id}))
        self.assertEqual(rev.status_code, 200)
        self.assertTrue(rev.json()["is_revoked"])
