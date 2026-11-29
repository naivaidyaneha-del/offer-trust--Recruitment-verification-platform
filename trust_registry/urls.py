"""URL patterns for Fraud Reporting and Evidence-Based Trust Registry."""
from django.urls import path

from . import views

app_name = "trust_registry"

urlpatterns = [
    path("fraud-center/", views.fraud_center_view, name="fraud_center"),
    path("cases/<int:case_id>/", views.case_detail_view, name="case_detail"),
    path("evidence/<int:evidence_id>/download/", views.download_evidence_view, name="download_evidence"),
    path("registry/", views.public_registry_view, name="public_registry"),
]
