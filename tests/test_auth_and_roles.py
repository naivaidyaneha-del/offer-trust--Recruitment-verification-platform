"""Tests for authentication, password hashing, registration, and RBAC across all four roles."""
from django.urls import reverse
from django.test import override_settings

from core.models import Company, HRProfile, User
from tests.base import OfferTrustTestCase


class AuthAndRolesTests(OfferTrustTestCase):
    @override_settings(OFFER_TRUST_DEMO_MODE=False, DEBUG=False)
    def test_demo_account_switch_is_disabled_when_demo_mode_is_off(self):
        demo_user = User.objects.create_user(
            username="demo@example.test",
            email="demo@example.test",
            password="ComplexPass@2026",
            full_name="Demo Account",
            role=User.Role.ADMIN,
            is_demo_account=True,
        )

        response = self.client.post(
            reverse("core:login"),
            {"demo_email": demo_user.email},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        password_response = self.client.post(
            reverse("core:login"),
            {"email": demo_user.email, "password": "ComplexPass@2026"},
        )
        self.assertEqual(password_response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_registration_and_password_hashing(self):
        resp = self.client.post(
            reverse("core:register"),
            data={
                "full_name": "Test Candidate",
                "email": "NewCandidate@Example.com",
                "role": User.Role.CANDIDATE,
                "password1": "ComplexPass@2026",
                "password2": "ComplexPass@2026",
            },
        )
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(email="newcandidate@example.com")
        self.assertEqual(user.role, User.Role.CANDIDATE)
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))
        self.assertTrue(user.check_password("ComplexPass@2026"))

    def test_hr_registration_rejects_mismatched_company_domain(self):
        admin_user = self.create_admin()
        bundle = self.create_verified_company_bundle(admin_user=admin_user)
        resp = self.client.post(
            reverse("core:register"),
            data={
                "full_name": "Impersonator HR",
                "email": "fakehr@gmail.com",
                "role": User.Role.HR,
                "hr_company": bundle["company"].id,
                "hr_designation": "Recruiter",
                "password1": "ComplexPass@2026",
                "password2": "ComplexPass@2026",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(email="fakehr@gmail.com").exists())

    def test_role_based_dashboard_permissions(self):
        candidate_user = self.create_candidate()
        admin_user = self.create_admin()
        bundle = self.create_verified_company_bundle(admin_user=admin_user)

        self.client.force_login(candidate_user)
        self.assertEqual(self.client.get(reverse("core:candidate_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("core:hr_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("core:company_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("core:admin_dashboard")).status_code, 403)

        self.client.force_login(bundle["hr_user"])
        self.assertEqual(self.client.get(reverse("core:hr_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("core:admin_dashboard")).status_code, 403)

        self.client.force_login(bundle["owner"])
        self.assertEqual(self.client.get(reverse("core:company_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("core:admin_dashboard")).status_code, 403)

        self.client.force_login(admin_user)
        self.assertEqual(self.client.get(reverse("core:admin_dashboard")).status_code, 200)

    def test_company_and_admin_verification_workflow(self):
        admin_user = self.create_admin()
        owner = User.objects.create_user(
            username="owner@newfirm.demo",
            email="owner@newfirm.demo",
            password="StrongPassword@123",
            full_name="Founder",
            role=User.Role.COMPANY,
        )
        company = Company.objects.create(
            name="NewFirm Systems",
            cin_number="U72900DL2022PTC345678",
            official_domain="newfirm.demo",
            owner=owner,
        )
        hr_user = User.objects.create_user(
            username="hr@newfirm.demo",
            email="hr@newfirm.demo",
            password="StrongPassword@123",
            full_name="HR Lead",
            role=User.Role.HR,
        )
        hr_profile = HRProfile.objects.create(
            user=hr_user,
            company=company,
            official_email="hr@newfirm.demo",
        )
        self.assertFalse(hr_profile.is_authorized)

        self.client.force_login(owner)
        self.client.post(
            reverse("core:authorize_hr_member", kwargs={"hr_id": hr_profile.id}),
            {"action": "authorize"},
        )
        hr_profile.refresh_from_db()
        self.assertEqual(hr_profile.authority_status, HRProfile.AuthorityStatus.AUTHORIZED)
        self.assertFalse(hr_profile.is_authorized)

        self.client.force_login(admin_user)
        self.client.post(
            reverse("core:admin_company_action", kwargs={"company_id": company.id}),
            {"action": "verify"},
        )
        hr_profile.refresh_from_db()
        self.assertTrue(hr_profile.is_authorized)
