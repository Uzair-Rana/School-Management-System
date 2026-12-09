"""Attendance rules. The Owner's AttendanceSettings decide how attendance is taken and what counts:

- ONLINE     teachers mark in the app; only teacher records count.
- BIOMETRIC  device punches mark students; no punch by ``absent_after`` = absent; teachers can only
             request corrections; only device records count.
- HYBRID     device punches fill the register first, teachers mark the rest and may correct device
             records in their own sections; both sources count.
"""
import hashlib
import secrets
from datetime import datetime, timedelta

from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.utils import timezone

from academics.models import Enrollment, Guardianship, Student
from academics.services import teacher_section_ids
from core import entitlements
from core.audit import audit, current_school

from .models import (AttendanceCorrection, AttendanceLog, AttendanceMethod, AttendanceSettings, AttendanceStatus,
                     BiometricDevice, PeriodAttendance, RegisterSubmission)

ALERT_STATUSES = {AttendanceStatus.ABSENT, AttendanceStatus.LEAVE}
# Agency settings are shared: the Owner's and the Admin's Settings pages edit the same rows.
SETTINGS_ROLES = ("OWNER", "ADMIN")
REPLY_SALT = "attendance-reply"


# ---------------------------------------------------------------- settings
def get_settings():
    return AttendanceSettings.get()


def counted(qs, prefix=""):
    """Limit an AttendanceLog queryset (or a related lookup via ``prefix``) to the sources that count."""
    return qs.filter(**{f"{prefix}source__in": get_settings().counted_sources})


def biometric_allowed(school=None):
    """Plans with 0 biometric devices cannot use the biometric or hybrid method."""
    limit = entitlements.get(school or current_school()).get("biometric_devices")
    return limit is None or int(limit) > 0


def update_settings(user, data):
    if user.role not in SETTINGS_ROLES:
        raise PermissionDenied("Only the Owner or the Admin changes attendance settings.")
    s = get_settings()
    method = data.get("method", s.method)
    if method not in AttendanceMethod.values:
        raise ValidationError({"method": "Choose ONLINE, BIOMETRIC or HYBRID."})
    if method != AttendanceMethod.ONLINE and not biometric_allowed():
        raise PermissionDenied(entitlements.upgrade_message("biometric_devices").replace(
            "is not included", "are not included"))
    old = s.method
    old_days = set(s.working_days or [])
    if data.get("frequency", s.frequency) not in ("DAILY", "EVERY_PERIOD"):
        raise ValidationError({"frequency": "DAILY or EVERY_PERIOD."})
    if data.get("taken_by", s.taken_by) not in ("ASSIGNED", "INCHARGE", "FIRST_PERIOD"):
        raise ValidationError({"taken_by": "ASSIGNED, INCHARGE or FIRST_PERIOD."})
    for f in ("frequency", "taken_by", "method", "school_starts_at", "school_ends_at", "late_after_minutes",
              "half_day_after", "absent_after",
              "working_days", "notify_absent", "notify_late", "teachers_can_correct", "auto_timetable"):
        if f in data:
            setattr(s, f, data[f] if f != "method" else method)
    days = s.working_days
    if not isinstance(days, list) or not days or any(not isinstance(d, int) or d < 0 or d > 6 for d in days):
        raise ValidationError({"working_days": "Pick at least one day."})
    s.working_days = sorted(set(days))
    s.updated_by = user
    s.full_clean(exclude=["updated_by"])
    s.save()
    audit(user, "ATTENDANCE_SETTINGS", s.method, previous=old)
    if s.auto_timetable and (set(s.working_days) - old_days or data.get("auto_timetable") is True):
        from academics.timetable import schedule_fill

        schedule_fill()
    return s


def holiday_name(day):
    from academics.models import Holiday

    return Holiday.objects.filter(date=day).values_list("name", flat=True).first()


def is_working_day(day, s=None):
    """A school day: one of the agency's working weekdays and not a holiday."""
    return day.weekday() in (s or get_settings()).working_days and holiday_name(day) is None


def classify(check_in, s=None):
    """Device punch time -> PRESENT / LATE / HALF_DAY by the agency's time rules."""
    s = s or get_settings()
    start = datetime.combine(datetime.today(), s.school_starts_at)
    late_from = (start + timedelta(minutes=s.late_after_minutes)).time()
    if check_in <= late_from:
        return AttendanceStatus.PRESENT
    if check_in <= s.half_day_after:
        return AttendanceStatus.LATE
    return AttendanceStatus.HALF_DAY


# ---------------------------------------------------------------- alerts
def reply_token(log):
    return signing.dumps({"s": connection.schema_name, "l": log.pk}, salt=REPLY_SALT)


def read_reply_token(token, max_age_days=7):
    return signing.loads(token, salt=REPLY_SALT, max_age=max_age_days * 86400)


def wants_alert(log, s=None):
    s = s or get_settings()
    if log.alert_sent:
        return False
    if log.status in ALERT_STATUSES:
        return s.notify_absent
    return log.status == AttendanceStatus.LATE and s.notify_late


def send_absence_alert(log):
    """Instant alert to every guardian who receives alerts, with a one-tap 'give reason' link."""
    from notifications.services import notify

    student = log.enrollment.student
    link = f"{settings.FRONTEND_URL}/reply/{reply_token(log)}"
    for g in Guardianship.objects.filter(student=student, receives_alerts=True, guardian__is_active=True) \
            .select_related("guardian"):
        notify("absent_alert", {
            "guardian": g.guardian.full_name or "Parent", "student": student.full_name,
            "date": log.date.strftime("%d %b %Y"), "status": log.get_status_display().lower(),
            "reply_link": link,
        }, user=g.guardian)
    log.alert_sent = True
    log.save(update_fields=["alert_sent"])


# ---------------------------------------------------------------- teachers (online / hybrid)
@transaction.atomic
def mark(teacher, *, section, date, entries, period=None):
    """``entries``: [{"enrollment": id, "status": "PRESENT"|...}]. One tap per class.

    Who may mark follows the settings (any assigned teacher / class in-charge / first-period teacher /
    each period's teacher). With lecture-wise attendance the first period of the day also sets the
    daily record that dashboards, alerts and reports use."""
    from academics.timetable import can_mark, first_period_entry

    if teacher.role != "TEACHER":
        raise PermissionDenied("Only teachers mark attendance.")
    s = get_settings()
    reason = can_mark(teacher, section, date, period, s)
    if reason:
        raise PermissionDenied(reason)
    done = RegisterSubmission.objects.filter(section=section, date=date, period=period).select_related("submitted_by").first()
    if done:
        raise PermissionDenied(f"The register was already submitted by {done.submitted_by.display_name if done.submitted_by else 'a teacher'} "
                               f"at {timezone.localtime(done.submitted_at):%H:%M}. Request a correction to change it.")
    today = timezone.localdate()
    if date > today:
        raise ValidationError({"date": "You cannot mark attendance for a future date."})
    if date < today:
        raise ValidationError({"date": "This day is closed. Request a correction instead."})

    valid = {e.id: e for e in Enrollment.objects.select_related("student").filter(
        section=section, session__is_current=True, status="ACTIVE")}
    lecture_wise = s.frequency == "EVERY_PERIOD"
    if lecture_wise:
        first = first_period_entry(section, date)
        write_daily = first is not None and first.period_id == period.id
    else:
        write_daily = True
    alerts, saved = [], 0
    for item in entries:
        enrollment = valid.get(int(item["enrollment"]))
        status = item["status"]
        if enrollment is None:
            raise ValidationError({"entries": f"Enrollment {item['enrollment']} is not in this section."})
        if status not in AttendanceStatus.values:
            raise ValidationError({"entries": f"Unknown status {status}."})
        if lecture_wise:
            PeriodAttendance.objects.update_or_create(
                enrollment=enrollment, date=date, period=period, defaults={"status": status, "marked_by": teacher})
        if not write_daily:
            saved += 1
            continue
        log, created = AttendanceLog.objects.get_or_create(
            enrollment=enrollment, date=date,
            defaults={"status": status, "source": AttendanceLog.Source.TEACHER, "marked_by": teacher},
        )
        if not created and log.status != status:
            if log.source == AttendanceLog.Source.BIOMETRIC and not s.teachers_can_correct:
                continue  # hybrid: device record stands unless the Owner lets teachers override it
            log.status = status
            log.marked_by = teacher
            log.source = AttendanceLog.Source.TEACHER
            log.save(update_fields=["status", "marked_by", "source", "marked_at"])
        if wants_alert(log, s):
            alerts.append(log)
        saved += 1
    present = sum(1 for item in entries if item["status"] in ("PRESENT", "LATE", "HALF_DAY"))
    RegisterSubmission.objects.create(section=section, date=date, period=period, submitted_by=teacher,
                                      students=saved, present=present)
    audit(teacher, "MARK_ATTENDANCE", str(section), date=date.isoformat(), count=saved,
          period=period.name if period else "")
    transaction.on_commit(lambda: [send_absence_alert(lg) for lg in alerts])
    return saved


def request_correction(teacher, *, log, new_status, reason):
    if not get_settings().teachers_can_correct:
        raise PermissionDenied("Corrections by teachers are switched off. Ask the Admin.")
    if log.enrollment.section_id not in teacher_section_ids(teacher):
        raise PermissionDenied("You can only correct your own sections.")
    if log.status == new_status:
        raise ValidationError({"new_status": "That is already the status."})
    if AttendanceCorrection.objects.filter(log=log, status="PENDING").exists():
        raise ValidationError({"log": "A correction for this entry is already waiting for the Admin."})
    c = AttendanceCorrection.objects.create(log=log, new_status=new_status, reason=reason, requested_by=teacher)
    audit(teacher, "REQUEST_ATTENDANCE_CORRECTION", str(log.enrollment), id=c.pk)
    return c


@transaction.atomic
def decide_correction(admin, correction, approve):
    if correction.status != "PENDING":
        raise ValidationError("Already decided.")
    correction.status = "APPROVED" if approve else "REJECTED"
    correction.decided_by = admin
    correction.decided_at = timezone.now()
    correction.save()
    if approve:
        log = correction.log
        log.status = correction.new_status
        log.save(update_fields=["status", "marked_at"])
        if wants_alert(log):
            transaction.on_commit(lambda: send_absence_alert(log))
    audit(admin, f"CORRECTION_{correction.status}", str(correction.log.enrollment), id=correction.pk)
    return correction


# ---------------------------------------------------------------- biometric devices
def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def add_device(user, *, name, location="", campus_id=None):
    if user.role not in SETTINGS_ROLES:
        raise PermissionDenied("Only the Owner or the Admin registers biometric devices.")
    limit = entitlements.get(current_school()).get("biometric_devices")
    count = BiometricDevice.objects.filter(is_active=True).count()
    if limit is not None and count >= int(limit):
        raise PermissionDenied(f"Your plan allows {limit} biometric device(s). Upgrade to add more."
                               if limit else entitlements.upgrade_message("biometric_devices"))
    raw = f"dev_{connection.schema_name}.{secrets.token_urlsafe(24)}"
    d = BiometricDevice.objects.create(name=name.strip() or "Device", location=location, campus_id=campus_id,
                                       token_hash=_hash(raw))
    audit(user, "ADD_BIOMETRIC_DEVICE", d.name)
    return d, raw


def device_for_token(raw):
    return BiometricDevice.objects.filter(token_hash=_hash(raw or ""), is_active=True).first()


@transaction.atomic
def record_punches(device, punches):
    """``punches``: [{"person_id": "GD-100", "time": "2026-11-28T07:52:00"}]. The first punch of the
    day decides the status; later punches the same day are ignored. Unknown IDs are reported back."""
    s = get_settings()
    if s.method == AttendanceMethod.ONLINE:
        raise PermissionDenied("This agency takes attendance online; device punches are not used.")
    tz = timezone.get_current_timezone()
    created, ignored, unknown, alerts = 0, 0, [], []
    for p in punches:
        pid = str(p.get("person_id", "")).strip()
        try:
            ts = datetime.fromisoformat(str(p.get("time")))
        except ValueError:
            unknown.append(pid)
            continue
        if timezone.is_aware(ts):
            ts = ts.astimezone(tz)
        student = Student.objects.filter(status="ACTIVE").filter(biometric_id=pid).first() or \
            Student.objects.filter(status="ACTIVE", biometric_id="", admission_no=pid).first()
        enrollment = student and student.enrollments.filter(session__is_current=True, status="ACTIVE").first()
        if not enrollment:
            unknown.append(pid)
            continue
        log, was_created = AttendanceLog.objects.get_or_create(
            enrollment=enrollment, date=ts.date(),
            defaults={"status": classify(ts.time(), s), "source": AttendanceLog.Source.BIOMETRIC,
                      "check_in": ts.time().replace(microsecond=0)},
        )
        if not was_created:
            ignored += 1
            continue
        created += 1
        if wants_alert(log, s):
            alerts.append(log)
    device.last_seen_at = timezone.now()
    device.punches_received += created
    device.save(update_fields=["last_seen_at", "punches_received"])
    transaction.on_commit(lambda: [send_absence_alert(lg) for lg in alerts])
    return {"recorded": created, "duplicates": ignored, "unknown_ids": unknown}


@transaction.atomic
def close_biometric_day(day=None, now=None):
    """Biometric method: after ``absent_after`` on a working day, everyone without a punch is absent."""
    s = get_settings()
    now = now or timezone.localtime()
    day = day or now.date()
    if s.method != AttendanceMethod.BIOMETRIC or not is_working_day(day, s):
        return 0
    if day == now.date() and now.time() < s.absent_after:
        return 0
    have = set(AttendanceLog.objects.filter(date=day).values_list("enrollment_id", flat=True))
    missing = Enrollment.objects.filter(session__is_current=True, status="ACTIVE").exclude(id__in=have)
    logs = [AttendanceLog.objects.create(enrollment=e, date=day, status=AttendanceStatus.ABSENT,
                                         source=AttendanceLog.Source.BIOMETRIC) for e in missing]
    alerts = [lg for lg in logs if wants_alert(lg, s)]
    transaction.on_commit(lambda: [send_absence_alert(lg) for lg in alerts])
    return len(logs)
