"""Template context processors for Offer Trust."""
from django.conf import settings

from core.models import Notification


def offer_trust_globals(request):
    """Expose demo flag, unread notification count, and platform branding to templates."""
    unread_count = 0
    recent_notifications = []
    if request.user.is_authenticated:
        if not hasattr(request, "_ot_notifications_cache"):
            qs = Notification.objects.filter(user=request.user)
            req_unread = qs.filter(is_read=False).count()
            req_recent = list(qs[:5])
            request._ot_notifications_cache = (req_unread, req_recent)
        unread_count, recent_notifications = request._ot_notifications_cache

    return {
        "OFFER_TRUST_DEMO_MODE": settings.OFFER_TRUST_DEMO_MODE,
        "unread_notification_count": unread_count,
        "recent_notifications": recent_notifications,
    }
