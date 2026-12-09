import logging

from celery import shared_task
from django_tenants.utils import schema_context

log = logging.getLogger(__name__)


@shared_task
def run_reminder_ladder_all_schools():
    from core import entitlements
    from platform_core.models import School

    from .services import run_reminder_ladder

    with schema_context("public"):
        schools = list(School.objects.exclude(schema_name="public").filter(
            subscription__status__in=["TRIAL", "ACTIVE", "GRACE"]))
    schemas = [s.schema_name for s in schools if entitlements.has_feature(s, "fee_reminders")]
    results = {}
    for schema in schemas:
        try:
            with schema_context(schema):
                results[schema] = run_reminder_ladder()
        except Exception:
            log.exception("reminder ladder failed for %s", schema)
    return results
