import logging

from celery import shared_task
from django_tenants.utils import schema_context

log = logging.getLogger(__name__)


@shared_task
def close_biometric_days_all_schools():
    """Every 15 minutes: agencies on the biometric method mark no-punch students absent after the cut-off."""
    from platform_core.models import School

    from .services import close_biometric_day

    with schema_context("public"):
        schemas = list(School.objects.exclude(schema_name="public").filter(
            subscription__status__in=["TRIAL", "ACTIVE", "GRACE"]).values_list("schema_name", flat=True))
    marked = {}
    for schema in schemas:
        try:
            with schema_context(schema):
                n = close_biometric_day()
                if n:
                    marked[schema] = n
        except Exception:
            log.exception("closing biometric day failed for %s", schema)
    return marked


@shared_task
def snapshot_teaching_days_all_schools():
    """Save today's timetable as each teacher's teaching record (history survives timetable edits)."""
    from django.utils import timezone

    from academics.timetable import snapshot_day
    from platform_core.models import School

    with schema_context("public"):
        schemas = list(School.objects.exclude(schema_name="public").values_list("schema_name", flat=True))
    for schema in schemas:
        try:
            with schema_context(schema):
                snapshot_day(timezone.localdate())
        except Exception:
            log.exception("teaching snapshot failed for %s", schema)
