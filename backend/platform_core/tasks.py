import logging
from datetime import timedelta

from celery import shared_task
from django.db import connection
from django.utils import timezone
from django_tenants.utils import schema_context

from core.storage import storage_bytes_by_kind

log = logging.getLogger(__name__)


@shared_task
def sweep_subscription_statuses():
    from .services import schools_due_for_purge, sweep_all

    with schema_context("public"):
        changed = sweep_all()
        due = list(schools_due_for_purge().values_list("schema_name", flat=True))
    if due:
        # Deletion is never automatic: it is a console action after the export.
        log.warning("Cancelled schools past retention, ready for export and deletion: %s", due)
    return changed


def _schema_bytes(schema_name):
    with connection.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(SUM(pg_total_relation_size(quote_ident(schemaname) || '.' || quote_ident(tablename))), 0) "
            "FROM pg_tables WHERE schemaname = %s",
            [schema_name],
        )
        return int(cur.fetchone()[0])


def snapshot_school(school):
    from accounts.models import User
    from academics.models import Student
    from notifications.services import whatsapp_used_this_month

    from .models import UsageSnapshot

    now = timezone.now()
    with schema_context(school.schema_name):
        counts = {r.lower() + "s": User.objects.filter(role=r, is_active=True).count()
                  for r in ("OWNER", "ADMIN", "TEACHER", "PARENT")}
        counts["students"] = Student.objects.filter(status="ACTIVE").count()
        active = User.objects.filter(last_login__gte=now - timedelta(days=1)).count()
        wa = whatsapp_used_this_month()
        last_login = User.objects.exclude(last_login=None).order_by("-last_login").values_list(
            "last_login", flat=True).first()
    with schema_context("public"):
        snap = UsageSnapshot.objects.create(
            school=school, taken_at=now, counts=counts, db_bytes=_schema_bytes(school.schema_name),
            storage_bytes=storage_bytes_by_kind(school.schema_name), whatsapp_sent=wa,
            active_users=active,
        )
        if last_login:
            type(school).objects.filter(pk=school.pk).update(last_activity_at=last_login)
    return snap


@shared_task
def snapshot_usage_all_schools():
    from .models import School

    with schema_context("public"):
        schools = list(School.objects.exclude(schema_name="public"))
    for school in schools:
        try:
            snapshot_school(school)
        except Exception:  # one broken school must not stop the others
            log.exception("usage snapshot failed for %s", school.schema_name)
    return len(schools)
