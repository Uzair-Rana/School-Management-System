"""Live updates across devices.

Each agency keeps a version counter per topic (LiveVersion). Saving or deleting a watched model bumps
its topic once per transaction. Every open dashboard polls ``GET /api/live`` (a few bytes) and reloads
only the data whose topic changed - so a teacher marking attendance in class shows up on the Admin's
register, the Owner's dashboard and parents' phones within seconds.

Swap the polling for WebSockets (Django Channels + Redis) later without touching the producers.
"""
from django.db import connection, transaction
from django.db.models import F
from django.db.models.signals import post_delete, post_save
from django_tenants.utils import schema_context

TOPICS = ("attendance", "timetable", "settings", "notices", "fees", "papers", "leave")


def _apply(topic):
    from academics.models import LiveVersion

    updated = LiveVersion.objects.filter(topic=topic).update(version=F("version") + 1)
    if not updated:
        LiveVersion.objects.get_or_create(topic=topic, defaults={"version": 1})


def bump(topic):
    """Bump ``topic`` once when the current transaction commits (immediately outside one)."""
    schema = connection.schema_name
    if schema == "public":
        return
    pending = getattr(connection, "_live_pending", None)
    if pending is None:
        pending = connection._live_pending = set()
    key = (schema, topic)
    if key in pending:
        return
    pending.add(key)

    def run():
        pending.discard(key)
        with schema_context(schema):
            _apply(topic)

    transaction.on_commit(run)


def versions():
    from academics.models import LiveVersion

    data = dict.fromkeys(TOPICS, 0)
    data.update(dict(LiveVersion.objects.values_list("topic", "version")))
    return data


def connect():
    """Wire model changes to topics. Called from AcademicsConfig.ready()."""
    from academics.models import ClassLevel, Holiday, Notice, Period, Section, TeacherAssignment, TimetableEntry
    from attendance.models import (AttendanceCorrection, AttendanceLog, AttendanceSettings, LeaveRequest,
                                   PeriodAttendance, RegisterSubmission, StaffAbsence, Substitution)
    from fees.models import FeePayment, FeeSettings, FeeVoucher
    from notifications.models import AlertPreference, ChannelPolicy
    from papers.models import Paper, PaperPage

    watched = {
        "attendance": [AttendanceLog, PeriodAttendance, AttendanceCorrection, RegisterSubmission],
        "timetable": [TimetableEntry, Period, Section, ClassLevel, StaffAbsence, Substitution, Holiday, TeacherAssignment],
        "leave": [LeaveRequest],
        "settings": [AttendanceSettings, FeeSettings, AlertPreference, ChannelPolicy, Holiday],
        "notices": [Notice],
        "fees": [FeeVoucher, FeePayment],
        "papers": [Paper, PaperPage],
    }
    for topic, models in watched.items():
        for model in models:
            def handler(sender, topic=topic, **kwargs):
                bump(topic)

            post_save.connect(handler, sender=model, weak=False, dispatch_uid=f"live-{topic}-{model.__name__}-save")
            post_delete.connect(handler, sender=model, weak=False, dispatch_uid=f"live-{topic}-{model.__name__}-del")
