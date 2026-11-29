"""URL routing for Offer Trust REST API v1."""
from django.urls import path

from . import views

app_name = "api"

urlpatterns = [
    path("health/", views.HealthAPIView.as_view(), name="health"),
    path("offers/", views.OfferListAPIView.as_view(), name="offer_list"),
    path("offers/upload/", views.OfferUploadAPIView.as_view(), name="offer_upload"),
    path("offers/<int:offer_id>/", views.OfferDetailAPIView.as_view(), name="offer_detail"),
    path("offers/<int:offer_id>/request-hr/", views.OfferRequestHRAPIView.as_view(), name="offer_request_hr"),
    path("offers/<int:offer_id>/hr-decision/", views.OfferHRDecisionAPIView.as_view(), name="offer_hr_decision"),
    path("passports/<str:token>/verify/", views.PublicPassportVerifyAPIView.as_view(), name="passport_verify"),
    path("vault/grants/", views.ConsentGrantListCreateAPIView.as_view(), name="vault_grants"),
    path("vault/grants/<int:grant_id>/revoke/", views.ConsentGrantRevokeAPIView.as_view(), name="vault_grant_revoke"),
    path("vault/share/<str:access_token>/", views.ConsentShareAPIView.as_view(), name="vault_share"),
    path("trust/registry/", views.PublicTrustRegistryAPIView.as_view(), name="trust_registry"),
    path("analytics/overview/", views.AdminAnalyticsAPIView.as_view(), name="analytics_overview"),
]
