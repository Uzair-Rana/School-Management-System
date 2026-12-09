"""Teacher absence, cover (substitution) and leave applications."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from academics.models import Guardianship, StaffProfile, TeacherAssignment, TimetableEntry
from core.audit import audit

from .models import AttendanceLog, LeaveRequest, StaffAbsence, Substitution

DAYS = TimetableEntry.WEEKDAYS


def _admins():
    from accounts.models import User

    return User.objects.filter(role="ADMIN", is_active=True)


def _notify(template, users, payload):
    from notifications.services import notify

    for u in users:
        if u is not None:
            notify(template, payload, user=u)


def _days(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


# ---------------------------------------------------------------- absence and cover
def lectures_of(staff, day):
    return list(TimetableEntry.objects.filter(teacher=staff, weekday=day.weekday(), period__is_break=False)
                .select_related("section__class_level", "period", "subject").order_by("period__number"))


def is_absent(staff, day):
    return StaffAbsence.objects.filter(teacher=staff, date=day).exists()


def free_teachers(day, period):
    """Teachers who can cover this period: active, not absent, no own lecture then (unless that lecture is
    itself being covered), and not already covering something else in that period."""
    busy_own = set(TimetableEntry.objects.filter(weekday=day.weekday(), period=period).values_list("teacher_id", flat=True))
    covered_away = set(Substitution.objects.filter(date=day, entry__period=period).values_list("entry__teacher_id", flat=True))
    covering = set(Substitution.objects.filter(date=day, entry__period=period).values_list("substitute_id", flat=True))
    absent = set(StaffAbsence.objects.filter(date=day).values_list("teacher_id", flat=True))
    out = []
    for t in StaffProfile.objects.filter(user__role="TEACHER", user__is_active=True).select_related("user"):
        if t.id in absent or t.id in covering or (t.id in busy_own and t.id not in covered_away):
            continue
        if day.weekday() in (t.off_days or []):
            continue
        load = TimetableEntry.objects.filter(teacher=t, weekday=day.weekday()).count() + \
            Substitution.objects.filter(date=day, substitute=t).count()
        out.append({"id": t.id, "name": t.user.display_name, "lectures_today": load})
    return sorted(out, key=lambda x: (x["lectures_today"], x["name"]))


def cover_board(day):
    """Absent teachers on a day, each with their lectures and who (if anyone) covers them."""
    subs = {s.entry_id: s for s in Substitution.objects.filter(date=day).select_related("substitute__user")}
    rows = []
    for a in StaffAbsence.objects.filter(date=day).select_related("teacher__user", "created_by"):
        lectures = []
        for e in lectures_of(a.teacher, day):
            s = subs.get(e.id)
            lectures.append({"entry": e.id, "period": e.period.name, "period_id": e.period_id,
                             "starts_at": e.period.starts_at, "ends_at": e.period.ends_at, "section": str(e.section),
                             "subject": e.subject.name, "cover": {"id": s.id, "teacher": s.substitute.user.display_name,
                                                                  "teacher_id": s.substitute_id, "note": s.note} if s else None})
        rows.append({"absence": a.id, "teacher_id": a.teacher_id, "teacher": a.teacher.user.display_name,
                     "source": a.source, "reason": a.reason, "lectures": lectures,
                     "uncovered": sum(1 for x in lectures if not x["cover"])})
    return rows


def _cover_needed_alert(staff, day, why):
    n = len(lectures_of(staff, day))
    if not n:
        return
    _notify("cover_needed", _admins(), {
        "title": "Teacher absent: cover needed",
        "body": f"{staff.user.display_name} is absent on {day:%a %d %b} ({why}). {n} lecture{'s' if n > 1 else ''} need cover.",
        "teacher": staff.user.display_name, "date": day.strftime("%d %b"), "lectures": n})


@transaction.atomic
def mark_absent(admin, staff, day, reason="", source=StaffAbsence.Source.MANUAL):
    if admin.role not in ("ADMIN", "OWNER") and source == StaffAbsence.Source.MANUAL:
        raise PermissionDenied("Only the Admin marks teachers absent.")
    absence, created = StaffAbsence.objects.get_or_create(
        teacher=staff, date=day, defaults={"source": source, "reason": reason[:255], "created_by": admin})
    if created:
        audit(admin, "TEACHER_ABSENT", staff.user.email, date=day.isoformat(), source=source)
        transaction.on_commit(lambda: _cover_needed_alert(staff, day, reason or absence.get_source_display().lower()))
    return absence


@transaction.atomic
def unmark_absent(admin, absence):
    if admin.role not in ("ADMIN", "OWNER"):
        raise PermissionDenied("Only the Admin.")
    Substitution.objects.filter(date=absence.date, entry__teacher=absence.teacher).delete()
    audit(admin, "TEACHER_PRESENT", absence.teacher.user.email, date=absence.date.isoformat())
    absence.delete()


@transaction.atomic
def assign_cover(admin, *, entry, day, substitute, note=""):
    if admin.role != "ADMIN":
        raise PermissionDenied("Only the Admin assigns cover.")
    if entry.weekday != day.weekday():
        raise ValidationError({"entry": "That lecture is not on this day."})
    if substitute.id == entry.teacher_id:
        raise ValidationError({"substitute": "Choose a different teacher."})
    free = {t["id"] for t in free_teachers(day, entry.period)}
    current = Substitution.objects.filter(date=day, entry=entry).first()
    if substitute.id not in free and not (current and current.substitute_id == substitute.id):
        raise ValidationError({"substitute": f"{substitute.user.display_name} is not free in {entry.period.name}."})
    sub, _ = Substitution.objects.update_or_create(date=day, entry=entry, defaults={
        "substitute": substitute, "note": note[:255], "created_by": admin})
    audit(admin, "ASSIGN_COVER", str(entry.section), date=day.isoformat(), period=entry.period.name,
          substitute=substitute.user.email)
    what = f"{entry.section} · {entry.subject} · {entry.period.name} ({entry.period.starts_at:%H:%M}) on {day:%a %d %b}"
    transaction.on_commit(lambda: _notify("cover_assigned", [substitute.user], {
        "title": "Cover lecture assigned", "body": f"Please take {what} for {entry.teacher.user.display_name}." +
        (f" Note: {note}" if note else ""), "lecture": what, "for": entry.teacher.user.display_name}))
    return sub


def substitution_for(entry, day):
    return Substitution.objects.filter(entry=entry, date=day).select_related("substitute__user").first()


# ---------------------------------------------------------------- leave applications and messages
def student_teachers(student):
    """Teachers a student / parent may write to: the class in-charge and the class's teachers."""
    enr = student.current_enrollment()
    if not enr:
        return []
    ids = set(TeacherAssignment.objects.filter(section=enr.section, session__is_current=True)
              .values_list("teacher__user_id", flat=True))
    ids |= set(TimetableEntry.objects.filter(section=enr.section).values_list("teacher__user_id", flat=True))
    if enr.section.incharge_id:
        ids.add(enr.section.incharge.user_id)
    from accounts.models import User

    users = list(User.objects.filter(id__in=ids, is_active=True))
    incharge = enr.section.incharge.user_id if enr.section.incharge_id else None
    return sorted(users, key=lambda u: (u.id != incharge, u.display_name))


def _check_family(user, student):
    if user.role == "STUDENT" and student.user_id == user.id:
        return
    if user.role == "PARENT" and Guardianship.objects.filter(guardian=user, student=student).exists():
        return
    raise PermissionDenied("You can only write for your own child / yourself.")


@transaction.atomic
def submit_student_request(user, *, student, kind, message, subject="", from_date=None, to_date=None,
                           recipient=None, leave_type="SICK"):
    _check_family(user, student)
    if kind not in (LeaveRequest.Kind.STUDENT_LEAVE, LeaveRequest.Kind.STUDENT_MESSAGE):
        raise ValidationError({"kind": "STUDENT_LEAVE or STUDENT_MESSAGE."})
    allowed = student_teachers(student)
    if recipient is None:
        if not allowed:
            raise ValidationError({"recipient": "Your class has no teacher yet."})
        recipient = allowed[0]  # class in-charge first
    elif recipient not in allowed:
        raise PermissionDenied("You can only write to your class's teachers.")
    if kind == LeaveRequest.Kind.STUDENT_LEAVE:
        if not from_date or not to_date or to_date < from_date:
            raise ValidationError({"to_date": "Choose the leave dates (from - to)."})
        if (to_date - from_date).days > 60:
            raise ValidationError({"to_date": "Up to 60 days at a time."})
    if not (message or "").strip():
        raise ValidationError({"message": "Write a message."})
    req = LeaveRequest.objects.create(kind=kind, applicant=user, student=student, recipient=recipient,
                                      leave_type=leave_type, from_date=from_date, to_date=to_date,
                                      subject=subject[:150], message=message.strip())
    label = "leave application" if kind == LeaveRequest.Kind.STUDENT_LEAVE else "message"
    transaction.on_commit(lambda: _notify("leave_request", [recipient], {
        "title": f"New {label}", "body": f"{student.full_name}: {subject or message[:120]}",
        "from": user.display_name, "student": student.full_name}))
    return req


@transaction.atomic
def submit_staff_leave(user, *, from_date, to_date, message, leave_type="SICK"):
    if user.role != "TEACHER":
        raise PermissionDenied("Teachers apply for leave here.")
    if not from_date or not to_date or to_date < from_date:
        raise ValidationError({"to_date": "Choose the leave dates (from - to)."})
    if not (message or "").strip():
        raise ValidationError({"message": "Write the reason."})
    req = LeaveRequest.objects.create(kind=LeaveRequest.Kind.STAFF_LEAVE, applicant=user, leave_type=leave_type,
                                      from_date=from_date, to_date=to_date, message=message.strip())
    transaction.on_commit(lambda: _notify("leave_request", _admins(), {
        "title": "Teacher leave application",
        "body": f"{user.display_name}: {req.get_leave_type_display()} leave {from_date:%d %b} - {to_date:%d %b}. {message[:120]}",
        "from": user.display_name, "student": ""}))
    return req


@transaction.atomic
def decide(user, req, *, approve=None, reply=""):
    """Teacher answers a student request (approve / reject a leave, or reply to a message);
    the Admin approves / rejects a teacher's leave."""
    from attendance.services import get_settings, is_working_day

    if req.status not in (LeaveRequest.Status.PENDING,):
        raise ValidationError("This request has already been answered.")
    if req.kind == LeaveRequest.Kind.STAFF_LEAVE:
        if user.role != "ADMIN":
            raise PermissionDenied("Only the Admin decides teachers' leave.")
    elif not (req.recipient_id == user.id or (user.role == "ADMIN")):
        raise PermissionDenied("This request was sent to another teacher.")
    if req.kind == LeaveRequest.Kind.STUDENT_MESSAGE:
        if not reply.strip():
            raise ValidationError({"reply": "Write a reply."})
        req.status = LeaveRequest.Status.ANSWERED
    else:
        if approve is None:
            raise ValidationError({"approve": "Approve or reject."})
        req.status = LeaveRequest.Status.APPROVED if approve else LeaveRequest.Status.REJECTED
    req.reply = reply.strip()
    req.decided_by = user
    req.decided_at = timezone.now()
    req.save()

    cfg = get_settings()
    if req.status == LeaveRequest.Status.APPROVED:
        if req.kind == LeaveRequest.Kind.STUDENT_LEAVE:
            enr = req.student.current_enrollment()
            for day in _days(req.from_date, req.to_date):
                if enr and is_working_day(day, cfg):
                    log, created = AttendanceLog.objects.get_or_create(
                        enrollment=enr, date=day, defaults={"status": "LEAVE", "source": "TEACHER", "marked_by": user,
                                                            "alert_sent": True, "parent_reply": "Approved leave"})
                    if not created and log.status == "ABSENT":
                        log.status, log.alert_sent, log.parent_reply = "LEAVE", True, "Approved leave"
                        log.save(update_fields=["status", "alert_sent", "parent_reply", "marked_at"])
        else:
            staff = req.applicant.staff_profile
            for day in _days(req.from_date, req.to_date):
                if is_working_day(day, cfg):
                    mark_absent(user, staff, day, reason=f"{req.get_leave_type_display()} leave",
                                source=StaffAbsence.Source.LEAVE)
    audit(user, f"LEAVE_{req.status}", req.get_kind_display(), id=req.id)
    what = {"APPROVED": "was approved", "REJECTED": "was not approved", "ANSWERED": "has a reply"}[req.status]
    transaction.on_commit(lambda: _notify("leave_decision", [req.applicant], {
        "title": f"Your {req.get_kind_display().lower()} {what}",
        "body": f"{req.get_kind_display()} {what}" + (f": {req.reply}" if req.reply else "."),
        "status": what}))
    return req


def cancel(user, req):
    if req.applicant_id != user.id or req.status != LeaveRequest.Status.PENDING:
        raise PermissionDenied("Only your own pending requests can be cancelled.")
    req.status = LeaveRequest.Status.CANCELLED
    req.save(update_fields=["status"])
    return req

