"""What an agency may use: plan features + active per-agency deal + add-ons.

Cached in Redis per agency, so a console change applies within seconds
(blueprint 5, 10). Call ``invalidate(school_id)`` after any change.

FEATURE_CATALOG is the single list of limits and on/off features. The console
plans editor, the Owner's plan cards and the server-side checks
(core.permissions.RequiresFeature, require_feature) all read it.
"""
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django_tenants.utils import schema_context

# kind: "limit" (number, None = unlimited) or "feature" (on/off).
# status: "live" (built and enforced) or "soon" (shown on cards as coming soon).
FEATURE_CATALOG = [
    {"key": "max_students", "kind": "limit", "label": "Active students", "default": 150},
    {"key": "max_admins", "kind": "limit", "label": "Admins", "default": 1},
    {"key": "max_teachers", "kind": "limit", "label": "Teachers", "default": 15},
    {"key": "max_campuses", "kind": "limit", "label": "Campuses", "default": 1},
    {"key": "storage_gb", "kind": "limit", "label": "Storage (GB)", "default": 2},
    {"key": "whatsapp_month", "kind": "limit", "label": "WhatsApp messages / month", "default": 500},
    {"key": "biometric_devices", "kind": "limit", "label": "Biometric devices", "default": 0, "status": "soon"},

    {"key": "whatsapp_alerts", "kind": "feature", "label": "WhatsApp alerts to parents",
     "help": "Absence alerts, fee receipts and reminders on WhatsApp. Without it, alerts go by email."},
    {"key": "csv_import", "kind": "feature", "label": "Bulk student import (CSV)"},
    {"key": "fee_reminders", "kind": "feature", "label": "Automatic fee reminders & late fees"},
    {"key": "online_fees", "kind": "feature", "label": "Online fee payment by parents",
     "help": "Parents pay by Raast / JazzCash / Easypaisa / bank and upload the receipt."},
    {"key": "analytics_full", "kind": "feature", "label": "Analytics dashboard"},
    {"key": "audit_log", "kind": "feature", "label": "Activity log"},
    {"key": "data_export", "kind": "feature", "label": "Excel / CSV export"},
    {"key": "custom_branding", "kind": "feature", "label": "Custom agency URL"},
    {"key": "priority_support", "kind": "feature", "label": "Priority support"},
    {"key": "paper_vault", "kind": "feature", "label": "Exam papers & composition (Past Papers Vault)",
     "help": "Teachers send papers as photos, files or written in the app; the Admin composes and prints them."},
    {"key": "payroll", "kind": "feature", "label": "Payroll", "status": "soon"},
    {"key": "export_api", "kind": "feature", "label": "Export API", "status": "soon"},
]
for _f in FEATURE_CATALOG:
    _f.setdefault("status", "live")
    _f.setdefault("default", False if _f["kind"] == "feature" else None)

CATALOG = {f["key"]: f for f in FEATURE_CATALOG}
FEATURE_DEFAULTS = {f["key"]: f["default"] for f in FEATURE_CATALOG}
LIMIT_FOR_ROLE = {"ADMIN": "max_admins", "TEACHER": "max_teachers"}


class LimitReached(Exception):
    def __init__(self, key, limit):
        self.key, self.limit = key, limit
        label = CATALOG.get(key, {}).get("label", key).lower()
        super().__init__(f"Your plan allows {limit} {label}. Ask the Owner to upgrade.")


def _key(school_id):
    return f"entitlements:{school_id}"


def _numeric_merge(base, extra):
    """Add-on grants add to numeric limits; booleans switch on."""
    out = dict(base)
    for k, v in extra.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not isinstance(out.get(k), (int, float)):
            out[k] = v
        elif out.get(k) is None:  # unlimited stays unlimited
            continue
        else:
            out[k] = out[k] + v
    return out


def compute(school):
    from platform_core.models import SchoolAddOn, SchoolOverride, Subscription

    today = timezone.localdate()
    data = dict(FEATURE_DEFAULTS)
    with schema_context("public"):
        sub = Subscription.objects.select_related("plan").filter(school_id=school.id).first()
        if sub:
            data.update(sub.plan.feature_map())
        for o in SchoolOverride.objects.filter(school_id=school.id):
            if o.ends_on is None or o.ends_on >= today:
                data.update(o.extra_features or {})  # deal values replace plan values
        for sa in SchoolAddOn.objects.select_related("addon").filter(school_id=school.id):
            if sa.starts_on <= today and (sa.ends_on is None or sa.ends_on >= today):
                data = _numeric_merge(data, sa.addon.grants or {})
    return data


def get(school):
    data = cache.get(_key(school.id))
    if data is None:
        data = compute(school)
        cache.set(_key(school.id), data, 600)
    return data


def invalidate(school_id):
    cache.delete(_key(school_id))


def invalidate_all():
    from platform_core.models import School

    with schema_context("public"):
        cache.delete_many([_key(pk) for pk in School.objects.values_list("id", flat=True)])


def has_feature(school, key):
    if school is None:
        return True
    return bool(get(school).get(key))


def cheapest_plan_with(key):
    """Name of the lowest public plan that includes ``key`` (for upgrade messages)."""
    from platform_core.models import SubscriptionPlan

    with schema_context("public"):
        for plan in SubscriptionPlan.objects.filter(is_public=True, is_retired=False).prefetch_related("features"):
            if plan.feature_map().get(key):
                return plan.name
    return None


def upgrade_message(key):
    label = CATALOG.get(key, {}).get("label", key)
    plan = cheapest_plan_with(key)
    return f"{label} is not included in your plan." + (f" Upgrade to {plan} or higher to use it." if plan else "")


def require_feature(school, key):
    """Raise PermissionDenied (Django) when the agency's plan lacks ``key``."""
    if not has_feature(school, key):
        raise PermissionDenied(upgrade_message(key))


def check_limit(school, key, current_count, adding=1):
    """None means unlimited."""
    limit = get(school).get(key)
    if limit is None:
        return
    if current_count + adding > int(limit):
        raise LimitReached(key, limit)
