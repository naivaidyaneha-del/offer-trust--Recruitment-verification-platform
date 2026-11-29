"""URL patterns for offer analysis, HR verification, and Digital Offer Passports."""
from django.urls import path

from . import views

app_name = "verification"

urlpatterns = [
    path("offers/upload/", views.upload_offer_view, name="upload_offer"),
    path("offers/<int:offer_id>/", views.offer_detail_view, name="offer_detail"),
    path("offers/<int:offer_id>/request-hr/", views.request_hr_verification_view, name="request_hr"),
    path("offers/<int:offer_id>/hr-decision/", views.hr_decide_offer_view, name="hr_decide_offer"),
    path("offers/documents/<int:doc_id>/download/", views.download_offer_document_view, name="download_document"),
    path("passports/<str:passport_id>/", views.passport_detail_view, name="passport_detail"),
    path("passports/<str:passport_id>/qr.png", views.passport_qr_image_view, name="passport_qr"),
    path("passports/<str:passport_id>/revoke/", views.revoke_passport_view, name="revoke_passport"),
    path("verify/", views.public_verify_landing_view, name="public_verify_landing"),
    path("verify/<str:token>/", views.public_verify_token_view, name="public_verify_token"),
]
