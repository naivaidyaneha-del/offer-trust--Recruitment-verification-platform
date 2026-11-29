"""Role-based access control decorators, helpers, and DRF permission classes."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission


def role_required(*allowed_roles):
    """Restrict a Django view to users with one of the specified roles."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if request.user.role not in allowed_roles and not request.user.is_superuser:
                raise PermissionDenied("Your account role does not have permission to access this resource.")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


class HasRolePermission(BasePermission):
    """DRF permission checking `view.allowed_roles`."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed = getattr(view, "allowed_roles", None)
        if not allowed:
            return True
        return request.user.role in allowed or request.user.is_superuser


def get_client_ip(request) -> str | None:
    """Extract client IP safely from request headers."""
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")
