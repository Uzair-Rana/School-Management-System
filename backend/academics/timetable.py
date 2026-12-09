"""Timetable (built by the Admin) and the "who takes attendance" rules that depend on it."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from core.audit import audit

from .models import Enrollment, Section, TimetableEntry

WEEKDAY_NAMES = TimetableEntry.WEEKDAYS


# ---------------------------------------------------------------- lookups
def entries_for_section(section, weekday):
    return list(TimetableEntry.objects.filter(section=section, weekday=weekday, period__is_break=False)
                .select_related("period", "subject", "teacher__user").order_by("period__number"))


def first_period_entry(section, day):
    """The first lecture of the day for a class (lowest period number on that weekday)."""
    return (TimetableEntry.objects.filter(section=section, weekday=day.weekday(), period__is_break=False)
            .select_related("period", "teacher__user").order_by("period__number").first())


def entry_for(section, day, period):
    return TimetableEntry.objects.filter(section=section, weekday=day.weekday(), period=period) \
        .select_related("teacher__user", "subject").first()


def taker(entry, day):
    """Who teaches this lecture on this day: the cover teacher if one is assigned, else the timetabled teacher."""
    from attendance.models import Substitution

    sub = Substitution.objects.filter(entry=entry, date=day).select_related("substitute__user").first()
    return sub.substitute if sub else entry.teacher


def covers_of(staff, day):
    """Lectures this teacher covers for absent colleagues on a day."""
    from attendance.models import Substitution

    return [s.entry for s in Substitution.objects.filter(substitute=staff, date=day)
            .select_related("entry__section__class_level", "entry__period", "entry__subject", "entry__teacher__user")]


def has_timetable(section, day):
    return TimetableEntry.objects.filter(section=section, weekday=day.weekday()).exists()


# ---------------------------------------------------------------- editing (Admin)
def slot_problem(teacher, weekday, period, *, extra_today=0, exclude_section=None):
    """Why ``teacher`` can't take ``period`` on ``weekday`` (besides being in two classes), or None."""
    wd = int(weekday)
    if not period.runs_on(wd):
        return f"{period.name} does not run on {WEEKDAY_NAMES[wd]}."
    if wd in (teacher.off_days or []):
        return f"{teacher.user.display_name} is off on {WEEKDAY_NAMES[wd]}s."
    if teacher.max_per_day:
        qs = TimetableEntry.objects.filter(teacher=teacher, weekday=wd)
        if exclude_section is not None:
            qs = qs.exclude(section=exclude_section)
        if qs.count() + extra_today >= teacher.max_per_day:
            return f"{teacher.user.display_name} already has {teacher.max_per_day} lectures on {WEEKDAY_NAMES[wd]} (daily limit)."
    return None


def _check_teacher(teacher):
    if teacher is None or not teacher.user.is_active or teacher.user.role != "TEACHER":
        raise ValidationError({"teacher": "Choose a registered, active teacher."})


@transaction.atomic
def save_entry(admin, *, section, weekday, period, subject, teacher, room="", notify=True):
    """Create or replace one cell. A teacher cannot be in two classes in the same period."""
    if admin.role != "ADMIN":
        raise PermissionDenied("Only the Admin edits the timetable.")
    if not 0 <= int(weekday) <= 6:
        raise ValidationError({"weekday": "0 (Monday) to 6 (Sunday)."})
    if period.is_break:
        raise ValidationError({"period": "This period is a break."})
    _check_teacher(teacher)
    same_cell = TimetableEntry.objects.filter(section=section, weekday=weekday, period=period, teacher=teacher).exists()
    if not same_cell and (problem := slot_problem(teacher, weekday, period)):
        raise ValidationError({"teacher": problem})
    clash = TimetableEntry.objects.filter(weekday=weekday, period=period, teacher=teacher).exclude(section=section) \
        .select_related("section__class_level").first()
    if clash:
        raise ValidationError({"teacher": f"{teacher.user.display_name} already teaches {clash.section} "
                                          f"in {period.name} on {WEEKDAY_NAMES[int(weekday)]}."})
    old = TimetableEntry.objects.filter(section=section, weekday=weekday, period=period) \
        .select_related("teacher__user", "subject").first()
    old_desc = f"{old.subject} with {old.teacher.user.display_name}" if old else None
    old_teacher = old.teacher if old else None
    entry, _ = TimetableEntry.objects.update_or_create(
        section=section, weekday=weekday, period=period,
        defaults={"subject": subject, "teacher": teacher, "room": room},
    )
    new_desc = f"{subject} with {teacher.user.display_name}"
    if old_desc != new_desc or (old and old.room != room):
        audit(admin, "TIMETABLE_CHANGE", str(section), weekday=WEEKDAY_NAMES[int(weekday)], period=period.name,
              old=old_desc or "", new=new_desc)
        if notify:
            what = f"{WEEKDAY_NAMES[int(weekday)]}, {period.name} ({period.starts_at:%H:%M}): {new_desc}" + \
                   (f" (was {old_desc})" if old_desc else "") + (f", room {room}" if room else "")
            transaction.on_commit(lambda: notify_change(section, what, teachers=[teacher, old_teacher]))
    return entry


@transaction.atomic
def delete_entry(admin, entry, notify=True):
    if admin.role != "ADMIN":
        raise PermissionDenied("Only the Admin edits the timetable.")
    section, teacher = entry.section, entry.teacher
    what = f"{WEEKDAY_NAMES[entry.weekday]}, {entry.period.name}: {entry.subject} with " \
           f"{entry.teacher.user.display_name} is cancelled"
    entry.delete()
    audit(admin, "TIMETABLE_CHANGE", str(section), removed=what)
    if notify:
        transaction.on_commit(lambda: notify_change(section, what, teachers=[teacher]))


def notify_change(section, what, teachers=()):
    """Tell the class's students and the teachers involved, on the channels chosen in Settings
    (message "timetable_change"), following each channel's privacy rule."""
    from accounts.models import User
    from core.audit import current_school
    from notifications.services import notify

    school = current_school()
    payload = {"school": school.name if school else "", "section": str(section), "change": what,
               "title": f"Timetable change: {section}", "body": what}
    users = set(User.objects.filter(student__enrollments__section=section, student__enrollments__session__is_current=True,
                                    student__status="ACTIVE", is_active=True))
    users |= {t.user for t in teachers if t is not None and t.user.is_active}
    for u in users:
        notify("timetable_change", payload, user=u)
    return len(users)


# ---------------------------------------------------------------- who may take attendance
def _staff(user):
    return getattr(user, "staff_profile", None)


def can_mark(teacher, section, day, period=None, cfg=None):
    """Returns None if this teacher may mark this class on this day (and period), else the reason."""
    from attendance.services import get_settings
    from .services import teacher_section_ids

    cfg = cfg or get_settings()
    staff = _staff(teacher)
    if staff is None:
        return "Only teachers mark attendance."
    from attendance.services import holiday_name

    if (h := holiday_name(day)):
        return f"{day:%d %b} is a holiday ({h}). No attendance is taken."
    if cfg.method == "BIOMETRIC":
        return "Attendance comes from the biometric devices. Request a correction instead."
    from attendance.models import StaffAbsence

    if StaffAbsence.objects.filter(teacher=staff, date=day).exists():
        return "You are marked absent today; your cover teacher takes attendance."
    covering = {e.section_id for e in covers_of(staff, day)}

    if cfg.frequency == "EVERY_PERIOD":
        if period is None:
            return "Attendance is taken every period: open the class from today's timetable."
        entry = entry_for(section, day, period)
        if entry is None:
            return f"{section} has no lecture in {period.name} today."
        who = taker(entry, day)
        if who.id != staff.id:
            return f"{period.name} in {section} today is {who.user.display_name}'s lecture."
        return None

    if cfg.taken_by == "INCHARGE":
        if section.incharge_id == staff.id:
            return None
        if section.incharge_id and StaffAbsence.objects.filter(teacher_id=section.incharge_id, date=day).exists():
            first = first_period_entry(section, day)  # in-charge away: whoever teaches the first lecture takes it
            if first and taker(first, day).id == staff.id:
                return None
        return (f"Only the class in-charge ({section.incharge.user.display_name}) takes attendance for {section}."
                if section.incharge_id else f"{section} has no class in-charge yet. Ask the Admin.")

    if cfg.taken_by == "FIRST_PERIOD":
        first = first_period_entry(section, day)
        if first is None:
            # No timetable for this day: fall back to the class in-charge so attendance is never blocked.
            if section.incharge_id == staff.id:
                return None
            return f"{section} has no timetable for {WEEKDAY_NAMES[day.weekday()]}. The class in-charge takes attendance."
        who = taker(first, day)
        if who.id == staff.id:
            return None
        return (f"The first lecture of {section} on {WEEKDAY_NAMES[day.weekday()]} is "
                f"{who.user.display_name}'s, so they take attendance.")

    # ASSIGNED: any teacher assigned to the class
    return None if (section.id in teacher_section_ids(teacher) or section.id in covering) else \
        "You are not assigned to this class."


def teacher_tasks(teacher, day):
    """What this teacher may mark today: [{section, period?, ...}], in timetable order."""
    from attendance.models import AttendanceLog, PeriodAttendance
    from attendance.services import get_settings
    from .services import teacher_section_ids

    cfg = get_settings()
    staff = _staff(teacher)
    if staff is None:
        return []
    from attendance.models import StaffAbsence, Substitution
    from attendance.services import holiday_name

    if StaffAbsence.objects.filter(teacher=staff, date=day).exists() or holiday_name(day):
        return []
    covered_away = set(Substitution.objects.filter(date=day, entry__teacher=staff).values_list("entry_id", flat=True))
    today_entries = [e for e in TimetableEntry.objects.filter(teacher=staff, weekday=day.weekday(), period__is_break=False)
                     .select_related("section__class_level", "period", "subject").order_by("period__number")
                     if e.id not in covered_away] + covers_of(staff, day)
    today_entries.sort(key=lambda e: e.period.number)
    tasks = []

    def students(section):
        return Enrollment.objects.filter(section=section, session__is_current=True, status="ACTIVE").count()

    if cfg.frequency == "EVERY_PERIOD":
        for e in today_entries:
            tasks.append({"section": e.section_id, "label": str(e.section), "period": e.period_id,
                          "period_name": e.period.name, "starts_at": e.period.starts_at, "ends_at": e.period.ends_at,
                          "subjects": [e.subject.name], "students": students(e.section),
                          "marked_today": PeriodAttendance.objects.filter(enrollment__section=e.section, date=day,
                                                                         period=e.period).count(),
                          "can_mark": cfg.method != "BIOMETRIC"})
        return tasks

    if cfg.taken_by == "INCHARGE":
        sections = list(Section.objects.filter(incharge=staff).select_related("class_level"))
        sections += [e.section for e in today_entries if e.section not in sections
                     and can_mark(teacher, e.section, day, None, cfg) is None]
    elif cfg.taken_by == "FIRST_PERIOD":
        sections = [e.section for e in today_entries if first_period_entry(e.section, day).id == e.id]
        # classes with no timetable today fall back to their in-charge
        sections += [s for s in Section.objects.filter(incharge=staff).select_related("class_level")
                     if not has_timetable(s, day) and s not in sections]
    else:
        sections = list(Section.objects.filter(id__in=teacher_section_ids(teacher) | {e.section_id for e in today_entries})
                        .select_related("class_level"))

    first_by_section = {}
    for e in today_entries:  # ordered by period, so keep the first lecture per class
        first_by_section.setdefault(e.section_id, e)
    for s in sections:
        e = first_by_section.get(s.id)
        tasks.append({"section": s.id, "label": str(s), "period": None,
                      "period_name": e.period.name if e else None, "starts_at": e.period.starts_at if e else None,
                      "ends_at": e.period.ends_at if e else None,
                      "subjects": sorted({x.subject.name for x in today_entries if x.section_id == s.id}),
                      "students": students(s),
                      "marked_today": AttendanceLog.objects.filter(enrollment__section=s, date=day).count(),
                      "can_mark": cfg.method != "BIOMETRIC"})
    return tasks


def today_for_user(user, day):
    """Today's timetable for the dashboard banner: teacher -> own lectures; student -> own class;
    parent -> each child's class; admin/owner -> nothing (they use the Timetable page)."""
    weekday = day.weekday()
    rows = []
    from attendance.services import holiday_name

    if (h := holiday_name(day)) and user.role in ("TEACHER", "STUDENT", "PARENT"):
        return [{"title": f"Holiday: {h}", "holiday": h, "rows": []}]
    if user.role == "TEACHER" and _staff(user):
        from attendance.models import Substitution

        staff = _staff(user)
        away = {s.entry_id: s.substitute.user.display_name for s in
                Substitution.objects.filter(date=day, entry__teacher=staff).select_related("substitute__user")}
        for e in TimetableEntry.objects.filter(teacher=staff, weekday=weekday) \
                .select_related("section__class_level", "period", "subject").order_by("period__number"):
            rows.append(_row(e, who=f"{e.section}" + (f" · covered by {away[e.id]}" if e.id in away else "")))
        for e in covers_of(staff, day):
            rows.append({**_row(e, who=f"{e.section} · cover for {e.teacher.user.display_name}"), "cover": True})
        rows.sort(key=lambda r: str(r["starts_at"]))
        return [{"title": "Your lectures today", "rows": rows}]
    from .models import Student

    if user.role == "STUDENT":
        students = Student.objects.filter(user=user)
    elif user.role == "PARENT":
        students = Student.objects.filter(guardianships__guardian=user, status="ACTIVE")
    else:
        return []
    out = []
    for st in students:
        enr = st.current_enrollment()
        if not enr:
            continue
        rows = [_row(e, who=e.teacher.user.display_name)
                for e in TimetableEntry.objects.filter(section=enr.section, weekday=weekday)
                .select_related("period", "subject", "teacher__user").order_by("period__number")]
        out.append({"title": f"{st.full_name} · {enr.section}" if user.role == "PARENT" else f"Your classes today · {enr.section}",
                    "rows": rows})
    return out


def _row(e, who):
    return {"period": e.period.name, "starts_at": e.period.starts_at, "ends_at": e.period.ends_at,
            "subject": e.subject.name, "with": who, "room": e.room}



# ---------------------------------------------------------------- teaching history
def snapshot_day(day):
    """Save that day's lectures for every teacher (once). Later timetable edits do not change history."""
    from .models import TeachingDay, TeachingRecord

    if TeachingDay.objects.filter(date=day).exists():
        return 0
    from attendance.services import holiday_name

    if holiday_name(day):
        return 0  # nothing scheduled on a holiday (snapshot later if the holiday is removed)
    with transaction.atomic():
        _, created = TeachingDay.objects.get_or_create(date=day)
        if not created:
            return 0
        rows = [TeachingRecord(date=day, teacher=e.teacher, section=e.section, subject=e.subject, period=e.period,
                               period_name=e.period.name, starts_at=e.period.starts_at, ends_at=e.period.ends_at,
                               room=e.room)
                for e in TimetableEntry.objects.filter(weekday=day.weekday(), period__is_break=False)
                .select_related("period")]
        TeachingRecord.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


def teacher_history(user, start, end):
    """Day-by-day record of a teacher's lectures, with whether the register was submitted."""
    from datetime import timedelta

    from django.utils import timezone

    from attendance.models import RegisterSubmission
    from attendance.services import get_settings

    from .models import TeachingRecord

    staff = _staff(user)
    if staff is None:
        return []
    today = timezone.localdate()
    cfg = get_settings()
    day = start
    while day <= min(end, today):
        snapshot_day(day)
        day += timedelta(days=1)
    records = list(TeachingRecord.objects.filter(teacher=staff, date__gte=start, date__lte=end)
                   .select_related("section__class_level", "subject").order_by("date", "starts_at"))
    sections = {r.section_id for r in records}
    subs = {(s.section_id, s.date, s.period_id): s for s in RegisterSubmission.objects.filter(
        date__gte=start, date__lte=end, section_id__in=sections).select_related("submitted_by")}
    from attendance.models import AttendanceLog, PeriodAttendance

    recorded_daily = set(AttendanceLog.objects.filter(enrollment__section_id__in=sections, date__gte=start, date__lte=end)
                         .values_list("enrollment__section_id", "date").distinct())
    recorded_period = set(PeriodAttendance.objects.filter(enrollment__section_id__in=sections, date__gte=start,
                                                          date__lte=end)
                          .values_list("enrollment__section_id", "date", "period_id").distinct())
    out, day = [], start
    while day <= end:
        rows, seen = [], set()
        for r in (x for x in records if x.date == day):
            per_period = cfg.frequency == "EVERY_PERIOD"
            key = (r.section_id, day, r.period_id if per_period else None)
            sub = subs.get(key)
            recorded = (key in recorded_period) if per_period else ((r.section_id, day) in recorded_daily)
            mine = can_mark(user, r.section, day, r.period if per_period else None, cfg) is None
            if not per_period and r.section_id in seen:
                status = "ONCE_A_DAY"  # the register was due at this class's earlier lecture
            elif sub and sub.submitted_by_id == user.id:
                status = "SUBMITTED"
            elif sub:
                status = "OTHER"
            elif recorded:
                status = "RECORDED"  # device punches, or attendance saved before registers were locked
            elif not mine:
                status = "NOT_YOURS"  # the rules give this register to someone else (or to the devices)
            else:
                status = None  # yours, and not submitted
            seen.add(r.section_id)
            rows.append({"period": r.period_name, "starts_at": r.starts_at, "ends_at": r.ends_at,
                         "section": str(r.section), "section_id": r.section_id, "subject": r.subject.name,
                         "room": r.room, "register": status,
                         "submitted_at": sub.submitted_at if sub else None,
                         "submitted_by": (sub.submitted_by.display_name if sub and sub.submitted_by else None)})
        from attendance.models import Substitution

        for s in Substitution.objects.filter(date=day, entry__teacher=staff).select_related("substitute__user", "entry"):
            for row in rows:
                if row["period"] == s.entry.period.name and row["section_id"] == s.entry.section_id:
                    row["register"], row["submitted_by"] = "COVERED", s.substitute.user.display_name
        for e in covers_of(staff, day):
            sub = RegisterSubmission.objects.filter(  # cover classes are not among the teacher's own classes
                section_id=e.section_id, date=day,
                period_id=e.period_id if cfg.frequency == "EVERY_PERIOD" else None).select_related("submitted_by").first()
            rows.append({"period": e.period.name, "starts_at": e.period.starts_at, "ends_at": e.period.ends_at,
                         "section": f"{e.section} (cover for {e.teacher.user.display_name})", "section_id": e.section_id,
                         "subject": e.subject.name, "room": e.room,
                         "register": "SUBMITTED" if sub and sub.submitted_by_id == user.id else ("OTHER" if sub else "COVER"),
                         "submitted_at": sub.submitted_at if sub else None,
                         "submitted_by": sub.submitted_by.display_name if sub and sub.submitted_by else None})
        rows.sort(key=lambda r: str(r["starts_at"]))
        from attendance.services import holiday_name

        h = holiday_name(day)
        out.append({"date": day, "weekday": WEEKDAY_NAMES[day.weekday()], "future": day > today, "holiday": h,
                    "lectures": [] if h else rows})
        day += timedelta(days=1)
    return out


# ---------------------------------------------------------------- class setup helpers
def section_teachers(section):
    """Subject -> teacher for a class in the current session (what the Admin assigned)."""
    from .models import TeacherAssignment

    return list(TeacherAssignment.objects.filter(section=section, session__is_current=True)
                .select_related("subject", "teacher__user").order_by("subject__name"))


@transaction.atomic
def set_section_teachers(admin, section, pairs):
    """``pairs``: [(subject, staff)]. Replaces this class's subject teachers for the current session."""
    from .models import AcademicSession, TeacherAssignment

    if admin.role != "ADMIN":
        raise PermissionDenied("Only the Admin assigns subject teachers.")
    session = AcademicSession.objects.filter(is_current=True).first()
    if session is None:
        raise ValidationError({"session": "Set a current academic session first."})
    seen = set()
    for subject, staff, *_ in pairs:
        if subject.id in seen:
            raise ValidationError({"pairs": f"{subject} is listed twice."})
        seen.add(subject.id)
        _check_teacher(staff)
    before = {a.subject_id: a.teacher for a in TeacherAssignment.objects.filter(section=section, session=session)
              .select_related("teacher")}
    TeacherAssignment.objects.filter(section=section, session=session).delete()
    moved = 0
    for subject, staff, *rest in pairs:
        TeacherAssignment.objects.create(section=section, session=session, subject=subject, teacher=staff,
                                         lessons_per_week=(rest[0] or None) if rest else None)
        old = before.get(subject.id)
        if old is not None and old.id != staff.id:
            moved += follow_teacher_change(section, subject, old, staff)
    audit(admin, "SUBJECT_TEACHERS", str(section), count=len(pairs), moved=moved)
    schedule_fill([section.id], notify=True)


@transaction.atomic
def autofill(admin, section, *, overwrite=False, notify=False):
    """Fill one class's empty periods from its subject teachers (``overwrite``: rebuild everything except
    locked lectures). Uses the same rules as the automatic timetable."""
    from .models import Period

    if admin.role != "ADMIN":
        raise PermissionDenied("Only the Admin edits the timetable.")
    if not section_teachers(section):
        raise ValidationError({"section": "Assign subject teachers to this class first."})
    if not Period.objects.filter(is_break=False).exists():
        raise ValidationError({"periods": "Add the bell schedule (periods) first."})
    if overwrite:
        TimetableEntry.objects.filter(section=section, locked=False).delete()
    r = fill_empty([section.id])
    audit(admin, "TIMETABLE_AUTOFILL", str(section), filled=r["added"], skipped=r["empty"], rebuild=overwrite)
    if notify and r["added"]:
        transaction.on_commit(lambda: notify_change(section, f"A new timetable has been published for {section}."))
    return {"filled": r["added"], "skipped": r["empty"]}


class WeekClash(Exception):
    def __init__(self, errors):
        super().__init__("Timetable has clashes")
        self.errors = errors


@transaction.atomic
def save_week(admin, section, cells, *, notify=True):
    """Replace a class's whole week in one go (the spreadsheet editor).

    ``cells``: [{"weekday", "period", "subject", "teacher", "room"}]; any cell not listed becomes empty.
    Everything is checked first; if one cell clashes nothing is saved and every problem is returned,
    keyed "weekday-period". The class and the teachers involved get one summary notification."""
    from .models import Period, StaffProfile, Subject

    if admin.role != "ADMIN":
        raise PermissionDenied("Only the Admin edits the timetable.")
    periods = {p.id: p for p in Period.objects.all()}
    subjects = {s.id: s for s in Subject.objects.all()}
    staff = {t.id: t for t in StaffProfile.objects.select_related("user")}
    busy = {(e.weekday, e.period_id, e.teacher_id): e.section for e in
            TimetableEntry.objects.exclude(section=section).select_related("section__class_level")}
    from collections import Counter

    errors, wanted, day_load = {}, {}, Counter()
    for c in sorted(cells, key=lambda c: (str(c.get("weekday")), str(c.get("period")))):
        try:
            wd, pid = int(c["weekday"]), int(c["period"])
            subj, teacher = subjects.get(int(c["subject"])), staff.get(int(c["teacher"]))
        except (KeyError, TypeError, ValueError):
            errors[f"{c.get('weekday')}-{c.get('period')}"] = "Choose both a subject and a teacher."
            continue
        key = f"{wd}-{pid}"
        p = periods.get(pid)
        if not 0 <= wd <= 6 or p is None:
            errors[key] = "Unknown day or period."
        elif p.is_break:
            errors[key] = "This period is a break."
        elif subj is None or teacher is None:
            errors[key] = "Choose both a subject and a teacher."
        elif teacher.user.role != "TEACHER" or not teacher.user.is_active:
            errors[key] = f"{teacher.user.display_name} is not an active teacher."
        elif (other := busy.get((wd, pid, teacher.id))) is not None:
            errors[key] = f"{teacher.user.display_name} already teaches {other} in {p.name} on {WEEKDAY_NAMES[wd]}."
        elif (problem := slot_problem(teacher, wd, p, extra_today=day_load[(teacher.id, wd)],
                                      exclude_section=section)):
            errors[key] = problem
        else:
            wanted[(wd, pid)] = (subj, teacher, (c.get("room") or "")[:40], bool(c.get("locked")))
            day_load[(teacher.id, wd)] += 1
    if errors:
        raise WeekClash(errors)

    current = {(e.weekday, e.period_id): e for e in
               TimetableEntry.objects.filter(section=section).select_related("subject", "teacher__user")}
    changes, involved = [], set()
    for key, e in current.items():
        if key not in wanted:
            changes.append(f"{WEEKDAY_NAMES[key[0]][:3]} {periods[key[1]].name}: {e.subject} cancelled")
            involved.add(e.teacher)
            e.delete()
    for (wd, pid), (subj, teacher, room, locked) in wanted.items():
        e = current.get((wd, pid))
        if e and (e.subject_id, e.teacher_id, e.room) == (subj.id, teacher.id, room):
            if e.locked != locked:
                e.locked = locked
                e.save(update_fields=["locked"])
            continue
        if e:
            involved.add(e.teacher)
        TimetableEntry.objects.update_or_create(section=section, weekday=wd, period_id=pid,
                                                defaults={"subject": subj, "teacher": teacher, "room": room,
                                                          "locked": locked})
        involved.add(teacher)
        changes.append(f"{WEEKDAY_NAMES[wd][:3]} {periods[pid].name}: {subj} with {teacher.user.display_name}")
    if changes:
        audit(admin, "TIMETABLE_WEEK", str(section), changes=len(changes))
        if notify:
            what = f"{len(changes)} change{'s' if len(changes) > 1 else ''}: " + "; ".join(changes[:8]) + \
                   (" …" if len(changes) > 8 else "")
            transaction.on_commit(lambda: notify_change(section, what, teachers=list(involved)))
    return {"changed": len(changes)}


# ---------------------------------------------------------------- dynamic filling
def fill_empty(sections=None, *, borrow_free=False, assign_missing=False):
    """Fill every empty lecture slot (working days x non-break periods) of ``sections`` (default: all).

    Subjects are spread evenly over the week (no subject twice a day where possible) and taught by the
    class's own subject teachers. Never double-books a teacher. ``borrow_free``: if all of the class's
    teachers are busy, a free teacher takes that period. ``assign_missing``: a class without subject
    teachers gets some (least busy teachers). Returns {"added", "empty", "sections": [ids changed]}."""
    from collections import Counter

    from attendance.services import get_settings

    from .models import AcademicSession, Period, Section, StaffProfile, Subject, TeacherAssignment

    lectures = list(Period.objects.filter(is_break=False).order_by("number"))
    session = AcademicSession.objects.filter(is_current=True).first()
    if not lectures or session is None:
        return {"added": 0, "empty": 0, "sections": []}
    days = sorted(get_settings().working_days)
    teachers = list(StaffProfile.objects.filter(user__role="TEACHER", user__is_active=True).select_related("user"))
    subjects = list(Subject.objects.order_by("name"))
    if not lectures:
        return {"added": 0, "empty": 0, "sections": []}
    qs = Section.objects.select_related("class_level").order_by("class_level__order", "name")
    sections = list(qs.filter(id__in=[getattr(x, "id", x) for x in sections]) if sections is not None else qs)
    active_ids = {t.id for t in teachers}

    busy = set(TimetableEntry.objects.values_list("teacher_id", "weekday", "period_id"))
    load = Counter(TimetableEntry.objects.values_list("teacher_id", flat=True))
    day_load = Counter(TimetableEntry.objects.values_list("teacher_id", "weekday"))
    staff_by_id = {t.id: t for t in teachers}

    def can(tid, wd):
        t = staff_by_id.get(tid)
        return t is not None and wd not in (t.off_days or []) and \
            (not t.max_per_day or day_load[(tid, wd)] < t.max_per_day)
    taken = set(TimetableEntry.objects.values_list("section_id", "weekday", "period_id"))
    new, empty, changed = [], 0, set()
    for si, section in enumerate(sections):
        assigned = [a for a in TeacherAssignment.objects.filter(section=section, session=session)
                    .select_related("teacher", "subject").order_by("subject__name") if a.teacher_id in active_ids]
        if not assigned and assign_missing and teachers and subjects:
            for subj in (subjects[si % len(subjects):] + subjects[:si % len(subjects)])[:6]:
                t = min(teachers, key=lambda x: (load[x.id], x.id))
                assigned.append(TeacherAssignment.objects.create(teacher=t, session=session, section=section,
                                                                 subject=subj))
                load[t.id] += len(days)
        if not assigned:
            continue
        if section.incharge_id is None:
            section.incharge = assigned[0].teacher
            section.save(update_fields=["incharge"])
        by_subject = {}
        for a in assigned:
            by_subject.setdefault(a.subject_id, a)
        week = Counter(TimetableEntry.objects.filter(section=section).values_list("subject_id", flat=True))
        for wd in days:
            today = Counter(TimetableEntry.objects.filter(section=section, weekday=wd)
                            .values_list("subject_id", flat=True))
            for p in lectures:
                if (section.id, wd, p.id) in taken or not p.runs_on(wd):
                    continue
                # subjects still under their weekly target first (no target = share the rest evenly)
                open_ = [a for a in by_subject.values()
                         if not a.lessons_per_week or week[a.subject_id] < a.lessons_per_week]
                order = sorted(open_, key=lambda a: (today[a.subject_id] > 0,
                                                     -(a.lessons_per_week or 0) + week[a.subject_id] if a.lessons_per_week
                                                     else week[a.subject_id],
                                                     (a.subject_id + wd + p.number) % 7))
                pick = next(((a.subject, a.teacher) for a in order
                             if (a.teacher_id, wd, p.id) not in busy and can(a.teacher_id, wd)), None)
                if pick is None and borrow_free and order:
                    free = [t for t in teachers if (t.id, wd, p.id) not in busy and can(t.id, wd)]
                    if free:
                        pick = (order[0].subject, min(free, key=lambda x: (load[x.id], x.id)))
                if pick is None:
                    empty += 1
                    continue
                subj, t = pick
                new.append(TimetableEntry(section=section, weekday=wd, period=p, subject=subj, teacher=t))
                busy.add((t.id, wd, p.id))
                taken.add((section.id, wd, p.id))
                load[t.id] += 1
                day_load[(t.id, wd)] += 1
                week[subj.id] += 1
                today[subj.id] += 1
                changed.add(section.id)
    TimetableEntry.objects.bulk_create(new)
    if new:
        from core import live

        live.bump("timetable")  # bulk_create sends no signals: refresh open timetables ourselves
    return {"added": len(new), "empty": empty, "sections": sorted(changed)}


def auto_enabled():
    from attendance.services import get_settings

    return get_settings().auto_timetable


def schedule_fill(sections=None, *, notify=False):
    """Fill after the current change is committed, if the agency has automatic timetables on."""
    if not auto_enabled():
        return

    def run():
        from .models import Section

        result = fill_empty(sections)
        if notify:
            for sec in Section.objects.filter(id__in=result["sections"]).select_related("class_level"):
                notify_change(sec, f"The weekly timetable of {sec} has been updated.")

    transaction.on_commit(run)


def follow_teacher_change(section, subject, old_teacher, new_teacher):
    """A class's subject has a new teacher: move that subject's lectures to them wherever they are free."""
    moved = 0
    for e in TimetableEntry.objects.filter(section=section, subject=subject, teacher=old_teacher):
        if not TimetableEntry.objects.filter(weekday=e.weekday, period=e.period, teacher=new_teacher).exists() \
                and slot_problem(new_teacher, e.weekday, e.period) is None:
            e.teacher = new_teacher
            e.save(update_fields=["teacher"])
            moved += 1
    return moved


@transaction.atomic
def copy_week(admin, source, target, *, notify=True):
    """Give ``target`` the same subject pattern as ``source``. Each subject is taught by the target class's
    own teacher for it; slots where that teacher is busy or unavailable are left empty and reported."""
    if admin.role != "ADMIN":
        raise PermissionDenied("Only the Admin edits the timetable.")
    teacher_of = {a.subject_id: a.teacher for a in section_teachers(target)}
    if not teacher_of:
        raise ValidationError({"section": f"Assign subject teachers to {target} first."})
    TimetableEntry.objects.filter(section=target, locked=False).delete()
    placed, skipped = 0, []
    for e in TimetableEntry.objects.filter(section=source).select_related("period", "subject"):
        if TimetableEntry.objects.filter(section=target, weekday=e.weekday, period=e.period).exists():
            continue
        t = teacher_of.get(e.subject_id)
        why = None
        if t is None:
            why = f"no {e.subject} teacher in {target}"
        elif TimetableEntry.objects.filter(weekday=e.weekday, period=e.period, teacher=t).exists():
            why = f"{t.user.display_name} is busy"
        else:
            why = slot_problem(t, e.weekday, e.period)
        if why:
            skipped.append(f"{WEEKDAY_NAMES[e.weekday][:3]} {e.period.name}: {why}")
            continue
        TimetableEntry.objects.create(section=target, weekday=e.weekday, period=e.period, subject=e.subject,
                                      teacher=t, room="")
        placed += 1
    audit(admin, "TIMETABLE_COPY", str(target), source=str(source), placed=placed)
    if notify and placed:
        transaction.on_commit(lambda: notify_change(target, f"A new timetable has been published for {target}."))
    return {"placed": placed, "skipped": skipped}


def availability():
    """Every active teacher with their days off, daily limit and weekly load."""
    from collections import Counter

    from .models import StaffProfile

    load = Counter(TimetableEntry.objects.values_list("teacher_id", flat=True))
    per_day = Counter(TimetableEntry.objects.values_list("teacher_id", "weekday"))
    return [{"id": t.id, "name": t.user.display_name, "off_days": t.off_days or [], "max_per_day": t.max_per_day,
             "lectures_week": load[t.id], "busiest_day": max((per_day[(t.id, d)] for d in range(7)), default=0)}
            for t in StaffProfile.objects.filter(user__role="TEACHER", user__is_active=True)
            .select_related("user").order_by("user__full_name")]


@transaction.atomic
def set_availability(admin, staff, *, off_days, max_per_day):
    if admin.role != "ADMIN":
        raise PermissionDenied("Only the Admin edits the timetable.")
    if not isinstance(off_days, list) or any(not isinstance(d, int) or not 0 <= d <= 6 for d in off_days):
        raise ValidationError({"off_days": "Weekdays 0 (Monday) to 6 (Sunday)."})
    if max_per_day in ("", 0):
        max_per_day = None
    if max_per_day is not None and not 1 <= int(max_per_day) <= 12:
        raise ValidationError({"max_per_day": "Between 1 and 12."})
    staff.off_days, staff.max_per_day = sorted(set(off_days)), max_per_day
    staff.save(update_fields=["off_days", "max_per_day"])
    clashes = TimetableEntry.objects.filter(teacher=staff, weekday__in=staff.off_days).count()
    audit(admin, "TEACHER_AVAILABILITY", staff.user.email, off_days=staff.off_days, max_per_day=max_per_day)
    from core import live

    live.bump("timetable")
    return {"lectures_on_off_days": clashes}
