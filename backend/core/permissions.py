"""Access checks run on every request (blueprint 4.2 and matrix 3.2).

1. The user is active and still a member of this school  -> core.auth
2. The school's Owner account is active                   -> SubscriptionAllows
3. The subscription is in Trial, Active or Grace          -> SubscriptionAllows
4. The user's role allows this action                     -> HasRole / IsPlatformStaff
"""
from django.db import connection
from rest_framework.permissions import SAFE_METHODS, BasePermission

FULL_ACCESS = {"TRIAL", "ACTIVE", "GRACE"}


def school_subscription(request):
    tenant = getattr(request, "tenant", None)
    if tenant is None or connection.schema_name == "public":
        return None
    from platform_core.models import Subscription

    return Subscription.objects.filter(school_id=tenant.id).first()


class SubscriptionAllows(BasePermission):
    """Views can opt in to extra access:

    - ``allow_in_read_only = True``: writes allowed in Read-only (parents paying fees).
    - ``allow_when_suspended = True``: the Owner may use it while Suspended / Invited
      (the renew page).
    """

    message = "Your school's subscription does not allow this. Ask the Owner to renew."

    def has_permission(self, request, view):
        if connection.schema_name == "public":
            return True  # console and public endpoints have their own checks
        sub = school_subscription(request)
        if sub is None:
            return False
        status = sub.status
        user = request.user
        is_owner = getattr(user, "role", None) == "OWNER"
        if status in FULL_ACCESS:
            return True
        if status == "READ_ONLY":
            if request.method in SAFE_METHODS or getattr(view, "allow_in_read_only", False):
                return True
            self.message = "Your school is in read-only mode. Ask the Owner to renew."
            return False
        if status in ("SUSPENDED", "INVITED"):
            if is_owner and getattr(view, "allow_when_suspended", False):
                return True
            self.message = "Your school's access is suspended. Only the Owner can log in, to renew."
            return False
        self.message = "This school has been cancelled."
        return False


def HasRole(*roles):
    """Usage: permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("ADMIN")]."""

    class _HasRole(BasePermission):
        message = "Your role cannot do this."

        def has_permission(self, request, view):
            return bool(request.user and request.user.is_authenticated and request.user.role in roles)

    _HasRole.__name__ = f"HasRole_{'_'.join(roles)}"
    return _HasRole


class ReadOnlyFor(BasePermission):
    """Per view: ``write_roles`` may write, ``read_roles`` may only read (matrix "View")."""

    message = "Your role cannot do this."

    def has_permission(self, request, view):
        role = getattr(request.user, "role", None)
        if role in getattr(view, "write_roles", ()):
            return True
        return request.method in SAFE_METHODS and role in getattr(view, "read_roles", ())


class IsPlatformStaff(BasePermission):
    """Console access (blueprint 5.6 team roles).

    Any platform staff member may read. Writes need a role listed on the view:
    ``platform_action_roles = {"grant_trial": ("SALES",)}`` per action, or
    ``platform_write_roles`` for the rest. SUPER_ADMIN may do everything.
    """

    message = "Your console role cannot do this."

    def has_permission(self, request, view):
        if connection.schema_name != "public":
            return False
        u = request.user
        if not (u and u.is_authenticated and u.platform_role):
            return False
        if u.platform_role == "SUPER_ADMIN":
            return True
        action = getattr(view, "action", None)
        action_roles = getattr(view, "platform_action_roles", {})
        if action in action_roles:
            return u.platform_role in action_roles[action]
        if request.method in SAFE_METHODS:
            return True
        return u.platform_role in getattr(view, "platform_write_roles", ())


def RequiresFeature(key):
    """The agency's plan must include ``key`` (core.entitlements.FEATURE_CATALOG)."""

    class _RequiresFeature(BasePermission):
        message = "This feature is not included in your plan."

        def has_permission(self, request, view):
            if connection.schema_name == "public":
                return True
            from core import entitlements
            from core.audit import current_school

            if entitlements.has_feature(current_school(), key):
                return True
            self.message = entitlements.upgrade_message(key)
            return False

    _RequiresFeature.__name__ = f"RequiresFeature_{key}"
    return _RequiresFeature
