"""DRF v1 API endpoints sharing Offer Trust's core service layer."""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.chat_service import get_trust_advisor_response
from api.serializers import (
    ConsentGrantCreateSerializer,
    ConsentGrantSerializer,
    HRDecisionSerializer,
    OfferSerializer,
    OfferUploadSerializer,
    PublicWarningSerializer,
)
from core.models import Company, HRProfile, User
from core.permissions import HasRolePermission
from core.services.audit import record_audit_event
from trust_registry.models import FraudCase
from vault.models import CompensationRecord, ConsentGrant
from vault.services import create_consent_grant, evaluate_consent_access, revoke_consent_grant
from verification.models import Offer, OfferPassport
from verification.services.offer_workflow import (
    hr_confirm_offer,
    hr_dispute_offer,
    process_uploaded_offer,
    request_hr_verification,
)
from verification.services.passport_service import verify_passport_signature
from verification.services.risk_engine import FREE_WEBMAIL_DOMAINS
from verification.views import _user_can_access_offer


class HealthAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"service": "Offer Trust API", "status": "ok", "timestamp": timezone.now().isoformat()})


class OfferListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.role == User.Role.ADMIN or request.user.is_superuser:
            qs = Offer.objects.all()
        elif request.user.role == User.Role.HR:
            hr = getattr(request.user, "hr_profile", None)
            qs = Offer.objects.filter(company=hr.company) if hr else Offer.objects.none()
        elif request.user.role == User.Role.COMPANY:
            companies = Company.objects.filter(owner=request.user)
            qs = Offer.objects.filter(company__in=companies)
        else:
            qs = Offer.objects.filter(candidate=request.user)
        return Response(OfferSerializer(qs.select_related("company", "passport"), many=True).data)


class OfferUploadAPIView(APIView):
    permission_classes = [HasRolePermission]
    allowed_roles = (User.Role.CANDIDATE, User.Role.ADMIN)
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = OfferUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = None
        company_id = serializer.validated_data.get("company_id")
        if company_id:
            company = get_object_or_404(Company, id=company_id)
        try:
            offer = process_uploaded_offer(
                candidate_user=request.user,
                uploaded_file=serializer.validated_data["offer_pdf"],
                selected_company=company,
                request=request,
            )
            return Response(OfferSerializer(offer).data, status=status.HTTP_201_CREATED)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class OfferDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, offer_id: int):
        offer = get_object_or_404(Offer.objects.select_related("company", "passport"), id=offer_id)
        if not _user_can_access_offer(request.user, offer):
            return Response({"detail": "Forbidden"}, status=status.HTTP_403_FORBIDDEN)
        return Response(OfferSerializer(offer).data)


class OfferRequestHRAPIView(APIView):
    permission_classes = [HasRolePermission]
    allowed_roles = (User.Role.CANDIDATE, User.Role.ADMIN)

    def post(self, request, offer_id: int):
        offer = get_object_or_404(Offer, id=offer_id)
        if offer.candidate_id != request.user.id and request.user.role != User.Role.ADMIN:
            return Response({"detail": "Forbidden"}, status=status.HTTP_403_FORBIDDEN)
        company_id = request.data.get("company_id")
        target_company = get_object_or_404(Company, id=company_id) if company_id else None
        try:
            updated = request_hr_verification(
                offer,
                actor=request.user,
                target_company=target_company,
                notes=request.data.get("notes", ""),
                request=request,
            )
            return Response(OfferSerializer(updated).data)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class OfferHRDecisionAPIView(APIView):
    permission_classes = [HasRolePermission]
    allowed_roles = (User.Role.HR, User.Role.ADMIN)

    def post(self, request, offer_id: int):
        offer = get_object_or_404(Offer, id=offer_id)
        hr_profile = HRProfile.objects.select_related("company", "user").filter(user=request.user).first()
        if not hr_profile:
            return Response({"detail": "HR profile required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = HRDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        base_url = request.build_absolute_uri("/").rstrip("/")
        try:
            if serializer.validated_data["decision"] == "confirm":
                passport = hr_confirm_offer(
                    offer,
                    hr_profile=hr_profile,
                    notes=serializer.validated_data.get("notes", ""),
                    base_url=base_url,
                    request=request,
                )
                return Response({"status": "VERIFIED", "passport_id": passport.passport_id})
            hr_dispute_offer(
                offer,
                hr_profile=hr_profile,
                notes=serializer.validated_data.get("notes", ""),
                request=request,
            )
            return Response({"status": "DISPUTED", "offer_id": offer.id})
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)


class PublicPassportVerifyAPIView(APIView):
    """Public minimal verification payload for QR scanners and third-party checks."""

    permission_classes = [AllowAny]

    def get(self, request, token: str):
        passport = get_object_or_404(OfferPassport, verification_token=token)
        passport.verification_count += 1
        passport.last_verified_at = timezone.now()
        passport.save(update_fields=["verification_count", "last_verified_at"])
        info = verify_passport_signature(passport)
        record_audit_event(
            action="API_PUBLIC_PASSPORT_VERIFIED",
            target_model="OfferPassport",
            target_id=passport.passport_id,
            summary=f"API public verify checked {passport.passport_id}",
            actor=request.user if request.user.is_authenticated else None,
            request=request,
        )
        return Response(
            {
                "passport_id": info["passport_id"],
                "issuing_company_name": info["issuing_company_name"],
                "issuing_company_cin": info["issuing_company_cin"],
                "hr_verifier_role": info["hr_verifier_role"],
                "status": info["effective_status"],
                "is_valid": info["is_currently_valid"],
                "signature_valid": info["signature_valid"],
                "signature_algorithm": info["signature_algorithm"],
                "document_fingerprint_sha256": info["document_fingerprint"],
                "issued_at": info["issued_at"],
                "expires_at": info["expires_at"],
                "revocation_reason": info["revocation_reason"],
            }
        )


class ConsentGrantListCreateAPIView(APIView):
    permission_classes = [HasRolePermission]
    allowed_roles = (User.Role.CANDIDATE, User.Role.ADMIN)

    def get(self, request):
        grants = ConsentGrant.objects.filter(candidate=request.user)
        return Response(ConsentGrantSerializer(grants, many=True).data)

    def post(self, request):
        serializer = ConsentGrantCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record = get_object_or_404(
            CompensationRecord,
            id=serializer.validated_data["compensation_record_id"],
            candidate=request.user,
        )
        try:
            grant = create_consent_grant(
                candidate=request.user,
                compensation_record=record,
                recipient_email=serializer.validated_data["recipient_email"],
                recipient_organization=serializer.validated_data["recipient_organization"],
                purpose=serializer.validated_data["purpose"],
                shared_fields=serializer.validated_data["shared_fields"],
                expiry_hours=serializer.validated_data["expiry_hours"],
                request=request,
            )
            return Response(ConsentGrantSerializer(grant).data, status=status.HTTP_201_CREATED)
        except (PermissionError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class ConsentGrantRevokeAPIView(APIView):
    permission_classes = [HasRolePermission]
    allowed_roles = (User.Role.CANDIDATE, User.Role.ADMIN)

    def post(self, request, grant_id: int):
        grant = get_object_or_404(ConsentGrant, id=grant_id)
        try:
            revoke_consent_grant(grant, actor=request.user, request=request)
            return Response(ConsentGrantSerializer(grant).data)
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)


class ConsentShareAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, access_token: str):
        grant = get_object_or_404(ConsentGrant.objects.select_related("compensation_record"), access_token=access_token)
        allowed, code, msg, payload = evaluate_consent_access(grant, viewer_user=request.user, request=request)
        if not allowed:
            return Response({"detail": msg}, status=code)
        return Response({"status": "ACTIVE", "recipient": grant.recipient_email, "disclosed_fields": payload})


class PublicTrustRegistryAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        warnings = FraudCase.objects.filter(
            allegation_status=FraudCase.Status.RESOLVED_VERIFIED_WARNING,
            public_warning_published=True,
        )
        return Response(PublicWarningSerializer(warnings, many=True).data)


class AdminAnalyticsAPIView(APIView):
    permission_classes = [HasRolePermission]
    allowed_roles = (User.Role.ADMIN,)

    def get(self, request):
        return Response(
            {
                "total_offers": Offer.objects.count(),
                "issuer_verified": Offer.objects.filter(verification_status=Offer.VerificationStatus.VERIFIED).count(),
                "pending_review": Offer.objects.filter(
                    verification_status__in=[
                        Offer.VerificationStatus.ANALYZED,
                        Offer.VerificationStatus.PENDING_HR,
                        Offer.VerificationStatus.NEEDS_REVIEW,
                    ]
                ).count(),
                "duplicate_alerts": Offer.objects.exclude(duplicate_status=Offer.DuplicateStatus.NONE).count(),
                "active_passports": OfferPassport.objects.filter(
                    issuer_confirmation_status=OfferPassport.ConfirmationStatus.CONFIRMED
                ).count(),
                "verified_public_warnings": FraudCase.objects.filter(public_warning_published=True).count(),
            }
        )


class ChatAdvisorAPIView(APIView):
    """Interactive TrustAdvisor Chat AI endpoint for instant verification advice."""

    permission_classes = [AllowAny]

    def post(self, request):
        message = str(request.data.get("message", "")).strip()
        if not message:
            return Response(
                {"error": "Please provide a valid message."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        response_data = get_trust_advisor_response(
            message=message,
            user=request.user if request.user.is_authenticated else None,
        )
        return Response(response_data)


class QuickRiskPrecheckAPIView(APIView):
    """
    Lightweight, instant recruiter & offer risk pre-check before or without PDF upload.
    Evaluates domain, company name match, and fee demand flags in <5ms.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        from django.db.models import Q

        recruiter_email = str(request.data.get("recruiter_email", "")).strip().lower()
        company_name = str(request.data.get("company_name", "")).strip()
        demands_fee = bool(request.data.get("demands_fee", False))
        interview_mode = str(request.data.get("interview_mode", "")).strip().lower()

        risk_score = 0
        signals = []

        if demands_fee:
            risk_score += 40
            signals.append(
                {
                    "category": "FEE_DEMAND",
                    "points": 40,
                    "label": "Recruitment / Security Deposit Demanded",
                    "explanation": "Legitimate employers never demand money for equipment, training, or interview passes.",
                    "severity": "danger",
                }
            )

        if recruiter_email:
            domain = recruiter_email.split("@")[-1] if "@" in recruiter_email else recruiter_email
            if domain in FREE_WEBMAIL_DOMAINS:
                risk_score += 25
                signals.append(
                    {
                        "category": "WEBMAIL_DOMAIN",
                        "points": 25,
                        "label": f"Public Webmail Used ({domain})",
                        "explanation": "Corporate recruiters almost never use personal webmail addresses.",
                        "severity": "warning",
                    }
                )
            else:
                matched_company = Company.objects.filter(official_domain=domain).first()
                if matched_company and matched_company.is_verified:
                    signals.append(
                        {
                            "category": "VERIFIED_DOMAIN",
                            "points": 0,
                            "label": f"Verified Corporate Domain ({domain})",
                            "explanation": f"Matches verified employer: {matched_company.name}",
                            "severity": "success",
                        }
                    )

            warn_exists = FraudCase.objects.filter(
                Q(suspected_domain_or_email__icontains=domain)
                | (Q(suspected_company_name__icontains=company_name) if company_name else Q(pk__in=[])),
                allegation_status=FraudCase.Status.RESOLVED_VERIFIED_WARNING,
                public_warning_published=True,
            ).exists()
            if warn_exists:
                risk_score += 35
                signals.append(
                    {
                        "category": "KNOWN_WARNING",
                        "points": 35,
                        "label": "Verified Warning on Trust Registry",
                        "explanation": "This company or domain is associated with an active public fraud warning.",
                        "severity": "danger",
                    }
                )

        if interview_mode in ["telegram", "whatsapp", "chat_only"]:
            risk_score += 20
            signals.append(
                {
                    "category": "UNOFFICIAL_INTERVIEW",
                    "points": 20,
                    "label": "Informal / Chat-Only Interview",
                    "explanation": "Interviews conducted solely over chat apps carry a high impersonation risk.",
                    "severity": "warning",
                }
            )

        if company_name:
            c = Company.objects.filter(
                Q(name__icontains=company_name) | Q(legal_name__icontains=company_name)
            ).first()
            if not c:
                risk_score += 15
                signals.append(
                    {
                        "category": "UNREGISTERED_EMPLOYER",
                        "points": 15,
                        "label": "Company Not Yet Verified on Platform",
                        "explanation": "Employer identity has not been confirmed via MCA/CIN registry.",
                        "severity": "info",
                    }
                )

        risk_score = min(100, risk_score)
        if risk_score >= 60:
            band = "HIGH"
            band_label = "High Fraud Risk — Proceed with Extreme Caution"
            badge = "danger"
            recommendation = "Do not transfer money or share banking details. Upload your offer PDF for full document analysis."
        elif risk_score >= 25:
            band = "MODERATE"
            band_label = "Moderate Risk — Extra Verification Recommended"
            badge = "warning"
            recommendation = "Verify the recruiter's identity on LinkedIn and check official company career portals."
        else:
            band = "LOW"
            band_label = "Few Detected Risk Signals"
            badge = "success"
            recommendation = "Signals appear normal. Request official HR verification to issue a cryptographic Offer Passport."

        return Response(
            {
                "risk_score": risk_score,
                "risk_band": band,
                "risk_band_label": band_label,
                "badge": badge,
                "recommendation": recommendation,
                "signals": signals,
            }
        )
