import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("school_erp")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

app.conf.beat_schedule = {
    # Trial -> Read-only, Active -> Grace -> Read-only -> Suspended, Cancelled -> purge
    "subscription-status-sweep": {
        "task": "platform_core.tasks.sweep_subscription_statuses",
        "schedule": crontab(minute=15, hour="*/1"),
    },
    "usage-snapshot-hourly": {
        "task": "platform_core.tasks.snapshot_usage_all_schools",
        "schedule": crontab(minute=0),
    },
    # Biometric method: mark students with no punch absent once the cut-off time passes.
    "close-biometric-days": {
        "task": "attendance.tasks.close_biometric_days_all_schools",
        "schedule": crontab(minute="*/15"),
    },
    "teaching-history-snapshot": {
        "task": "attendance.tasks.snapshot_teaching_days_all_schools",
        "schedule": crontab(minute=5, hour="6,12"),
    },
    "fee-reminder-ladder-daily": {
        "task": "fees.tasks.run_reminder_ladder_all_schools",
        "schedule": crontab(minute=0, hour=9),
    },
}
