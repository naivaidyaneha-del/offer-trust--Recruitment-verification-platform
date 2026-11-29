"""Tests for Privacy-First Salary Vault consent RBAC, field scoping, expiry, and revocation."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent
from tests.base import OfferTrustTestCase
from vault.models import CompensationRecord
from vault.services import create_consent_grant, revoke_consent_grant
from verification.services.offer_workflow import hr_confirm_offer, process_uploaded_offer


class SalaryVaultPrivacyTests(OfferTrustTestCase):
    def test_salary_vault_rejects_unconfirmed_record_and_cross_user_revocation(self):
        candidate = self.create_candidate()
        other_candidate = self.create_candidate(email="other.vault@test.local", full_name="Other Candidate")
        record = CompensationRecord.objects.create(
            candidate=candidate,
            company_name="Veridian Tech",
            job_role="Engineer",
            annual_ctc_display="INR 12,00,000",
            employer_confirmed=False,
        )

        with self.assertRaises(PermissionError):
            create_consent_grant(
                candidate=candidate,
                compensation_record=record,
                recipient_email="hr@example.com",
                recipient_organization="Example Corp",
                purpose="Verification",
                shared_fields=["annual_ctc"],
                expiry_hours=24,
            )

        record.employer_confirmed = True
        record.save(update_fields=["employer_confirmed"])
        grant = create_consent_grant(
            candidate=candidate,
            compensation_record=record,
            recipient_email="hr@example.com",
            recipient_organization="Example Corp",
            purpose="Verification",
            shared_fields=["annual_ctc"],
            expiry_hours=24,
        )

        revoke_url = reverse("vault:revoke_consent", kwargs={"grant_id": grant.id})
        self.client.force_login(other_candidate)
        self.assertEqual(self.client.post(revoke_url).status_code, 403)
        grant.refresh_from_db()
        self.assertFalse(grant.is_revoked)

    def test_salary_vault_consent_rbac_field_subset_expiry_and_revocation(self):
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
        hr_confirm_offer(offer, hr_profile=bundle1["hr_profile"])
        comp_record = offer.compensation_record
        self.assertTrue(comp_record.employer_confirmed)

        recipient_hr = bundle2["hr_user"]
        grant = create_consent_grant(
            candidate=candidate_user,
            compensation_record=comp_record,
            recipient_email=recipient_hr.email,
            recipient_organization=bundle2["company"].name,
            purpose="Offer parity check",
            shared_fields=["annual_ctc", "employer_confirmation_status"],
            expiry_hours=24,
        )
        share_url = reverse("vault:consent_share_view", kwargs={"access_token": grant.access_token})

        self.assertEqual(self.client.get(share_url).status_code, 302)

        self.client.force_login(other_candidate)
        self.assertEqual(self.client.get(share_url).status_code, 403)
        self.assertTrue(AuditEvent.objects.filter(action="CONSENT_ACCESS_DENIED_UNAUTHORIZED").exists())

        self.client.force_login(recipient_hr)
        resp = self.client.get(share_url)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("16,00,000", html)
        self.assertIn("Employer Confirmed", html)
        self.assertNotIn("Backend Systems Engineer", html)
        grant.refresh_from_db()
        self.assertEqual(grant.access_count, 1)

        revoke_consent_grant(grant, actor=candidate_user)
        self.assertEqual(self.client.get(share_url).status_code, 403)

        expiring_grant = create_consent_grant(
            candidate=candidate_user,
            compensation_record=comp_record,
            recipient_email=recipient_hr.email,
            recipient_organization=bundle2["company"].name,
            purpose="Expiry check",
            shared_fields=["annual_ctc"],
            expiry_hours=24,
        )
        expiring_grant.expires_at = timezone.now() - timedelta(minutes=1)
        expiring_grant.save(update_fields=["expires_at"])
        exp_url = reverse("vault:consent_share_view", kwargs={"access_token": expiring_grant.access_token})
        self.assertEqual(self.client.get(exp_url).status_code, 410)
