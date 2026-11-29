"""URL patterns for the Privacy-First Salary Vault."""
from django.urls import path

from . import views

app_name = "vault"

urlpatterns = [
    path("", views.salary_vault_view, name="salary_vault"),
    path("grants/<int:grant_id>/revoke/", views.revoke_consent_view, name="revoke_consent"),
    path("share/<str:access_token>/", views.consent_share_view, name="consent_share_view"),
]
