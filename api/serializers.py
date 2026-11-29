"""DRF serializers for Offer Trust REST API."""
from rest_framework import serializers

from core.models import Company
from trust_registry.models import FraudCase
from vault.models import CompensationRecord, ConsentGrant
from verification.models import Offer, OfferPassport


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = (
            "id",
            "name",
            "legal_name",
            "cin_number",
            "official_domain",
            "verification_status",
            "mca_check_status",
            "verified_at",
        )


class OfferSerializer(serializers.ModelSerializer):
    company_name_resolved = serializers.SerializerMethodField()
    sha256_hash = serializers.SerializerMethodField()
    passport_id = serializers.SerializerMethodField()

    class Meta:
        model = Offer
        fields = (
            "id",
            "extracted_company_name",
            "company_name_resolved",
            "candidate_name",
            "job_designation",
            "annual_ctc_raw",
            "currency",
            "offer_date",
            "joining_date",
            "offer_reference_number",
            "recruiter_email",
            "verification_status",
            "risk_score",
            "risk_band",
            "risk_signals_json",
            "verification_checklist_json",
            "recommended_action",
            "duplicate_status",
            "duplicate_matches_json",
            "sha256_hash",
            "passport_id",
            "verified_at",
            "created_at",
        )

    def get_company_name_resolved(self, obj):
        return obj.company.name if obj.company else None

    def get_sha256_hash(self, obj):
        doc = obj.primary_document
        return doc.sha256_hash if doc else None

    def get_passport_id(self, obj):
        passport = getattr(obj, "passport", None)
        return passport.passport_id if passport else None


class OfferUploadSerializer(serializers.Serializer):
    offer_pdf = serializers.FileField()
    company_id = serializers.IntegerField(required=False)


class HRDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("confirm", "dispute"))
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class ConsentGrantSerializer(serializers.ModelSerializer):
    status_label = serializers.ReadOnlyField()

    class Meta:
        model = ConsentGrant
        fields = (
            "id",
            "recipient_email",
            "recipient_organization",
            "purpose",
            "shared_fields_json",
            "access_token",
            "expires_at",
            "is_revoked",
            "status_label",
            "access_count",
            "created_at",
        )


class ConsentGrantCreateSerializer(serializers.Serializer):
    compensation_record_id = serializers.IntegerField()
    recipient_email = serializers.EmailField()
    recipient_organization = serializers.CharField(max_length=200)
    purpose = serializers.CharField(max_length=255)
    shared_fields = serializers.ListField(child=serializers.CharField())
    expiry_hours = serializers.IntegerField(min_value=1, max_value=2160, default=72)


class PublicWarningSerializer(serializers.ModelSerializer):
    class Meta:
        model = FraudCase
        fields = (
            "case_number",
            "suspected_company_name",
            "suspected_domain_or_email",
            "category",
            "public_warning_summary",
            "warning_published_at",
            "next_review_due_at",
        )
