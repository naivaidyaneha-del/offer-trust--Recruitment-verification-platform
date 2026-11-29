"""Root URL configuration for Offer Trust."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("core.urls")),
    path("", include("verification.urls")),
    path("vault/", include("vault.urls")),
    path("trust/", include("trust_registry.urls")),
    path("api/v1/", include("api.urls")),
]
