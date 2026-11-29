"""URL patterns for core landing, authentication, and dashboards."""
from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.landing_view, name="landing"),
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("logout/", views.logout_view, name="logout"),
    path("dashboard/", views.dashboard_redirect, name="dashboard_redirect"),
    path("dashboard/candidate/", views.candidate_dashboard, name="candidate_dashboard"),
    path("dashboard/hr/", views.hr_dashboard, name="hr_dashboard"),
    path("dashboard/company/", views.company_dashboard, name="company_dashboard"),
    path("dashboard/admin/", views.admin_dashboard, name="admin_dashboard"),
    path("company/hr/<int:hr_id>/action/", views.authorize_hr_member, name="authorize_hr_member"),
    path("admin-panel/companies/<int:company_id>/action/", views.admin_company_action, name="admin_company_action"),
    path("demo-samples/<str:sample_key>/", views.download_demo_sample, name="download_demo_sample"),
    path("notifications/mark-read/", views.mark_notifications_read, name="mark_notifications_read"),
    path("assistant/chat/", views.assistant_chat, name="assistant_chat"),
]
