from django.db import connection


def audit(actor, action, target="", **data):
    """Write to the school's audit log (every account created, removed or changed)."""
    from accounts.models import AuditLog

    if getattr(actor, "is_authenticated", False) is False:
        actor = None
    AuditLog.objects.create(actor=actor, action=action, target=str(target)[:100], data=_clean(data))


def platform_audit(actor, action, school=None, reason="", **data):
    from django_tenants.utils import schema_context

    from platform_core.models import PlatformAuditLog

    with schema_context("public"):
        PlatformAuditLog.objects.create(
            actor=actor if getattr(actor, "is_authenticated", False) else None,
            action=action, school=school, reason=reason, data=_clean(data),
        )


def _clean(data):
    return {k: (str(v) if not isinstance(v, (int, float, bool, type(None), list, dict)) else v) for k, v in data.items()}


def current_school():
    """The real School row for the active schema (None on the public schema).

    ``schema_context`` installs a FakeTenant without an id, so look it up when needed.
    """
    schema = connection.schema_name
    if schema == "public":
        return None
    tenant = getattr(connection, "tenant", None)
    if getattr(tenant, "pk", None) and tenant.schema_name == schema:
        return tenant
    from platform_core.models import School

    school = School.objects.get(schema_name=schema)
    return school
