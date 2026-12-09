"""Explore: the whole agency seen class-wise, section-wise and teacher-wise (Owner and Admin, read-only).

Every number is computed from the live records (attendance that counts under the agency's attendance
method, verified fee payments, the timetable), so each perspective always agrees with the others.
"""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from .models import ClassLevel, Enrollment, Section, StaffProfile, TeacherAssignment, TimetableEntry

PRESENTISH = ("PRESENT", "LATE", "HALF_DAY")
ZERO = Decimal("0")


def default_month():
    """This month, or the latest month that has attendance or fee records (early in a month)."""
    from attendance.models import AttendanceLog
    from fees.models import FeeVoucher

    first = timezone.localdate().replace(day=1)
    if AttendanceLog.objects.filter(date__gte=first).exists() or FeeVoucher.objects.filter(month=first).exists():
        return first.strftime("%Y-%m")
    latest = max([d for d in (AttendanceLog.objects.order_by("-date").values_list("date", flat=True).first(),
                              FeeVoucher.objects.order_by("-month").values_list("month", flat=True).first()) if d],
                 default=first)
    return latest.strftime("%Y-%m")


def section_labels():
    """{section id: label}; the campus is added when two campuses have the same class and section."""
    secs = list(Section.objects.select_related("class_level__campus"))
    seen = Counter(str(s) for s in secs)
    return {s.id: f"{s} ({s.class_level.campus.name})" if seen[str(s)] > 1 and s.class_level.campus_id else str(s)
            for s in secs}


def month_range(value=None):
    """'2026-11' -> (first day, last day). Default: this month (or the latest month with records)."""
    today = timezone.localdate()
    value = value or default_month()
    try:
        y, m = (int(x) for x in value.split("-")[:2]) if value else (today.year, today.month)
        first = date(y, m, 1)
    except (ValueError, AttributeError):
        first = today.replace(day=1)
    nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return first, date.fromordinal(nxt.toordinal() - 1)


def _pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


# ---------------------------------------------------------------- building blocks (bulk, few queries)
def _enrollments(section_ids=None):
    qs = Enrollment.objects.filter(session__is_current=True, student__status="ACTIVE")
    return qs.filter(section_id__in=section_ids) if section_ids is not None else qs


def _attendance_by(key, first, last, section_ids=None):
    """{key value: Counter(status)} for counted attendance in the month. key: 'enrollment__section_id' etc."""
    from attendance.models import AttendanceLog
    from attendance.services import counted

    qs = counted(AttendanceLog.objects.filter(date__gte=first, date__lte=min(last, timezone.localdate()),
                                              enrollment__session__is_current=True))
    if section_ids is not None:
        qs = qs.filter(enrollment__section_id__in=section_ids)
    out = defaultdict(Counter)
    for k, status, n in qs.values_list(key, "status").annotate(n=Count("id")):
        out[k][status] += n
    return out


def _att_summary(c):
    marked = sum(c.values())
    present = c["PRESENT"] + c["LATE"] + c["HALF_DAY"] * 0.5
    return {"present": c["PRESENT"], "late": c["LATE"], "half_day": c["HALF_DAY"], "absent": c["ABSENT"],
            "leave": c["LEAVE"], "marked": marked, "pct": _pct(present, marked)}


def _fees_by(key, first, section_ids=None):
    """{key value: {billed, paid, due, vouchers, unpaid}} for vouchers of the month."""
    from fees.models import FeePayment, FeeVoucher

    vq = FeeVoucher.objects.filter(month=first)
    if section_ids is not None:
        vq = vq.filter(enrollment__section_id__in=section_ids)
    out = defaultdict(lambda: {"billed": ZERO, "paid": ZERO, "due": ZERO, "vouchers": 0, "unpaid": 0})
    for k, amount, discount, late, status in vq.values_list(key, "amount", "discount", "late_fee", "status"):
        o = out[k]
        o["billed"] += amount - discount + late
        o["vouchers"] += 1
        o["unpaid"] += status != "PAID"
    pay_key = "voucher__" + key
    for k, s in FeePayment.objects.filter(verified=True, voucher__in=vq).values_list(pay_key).annotate(s=Sum("amount")):
        out[k]["paid"] += s or ZERO
    for o in out.values():
        o["due"] = max(o["billed"] - o["paid"], ZERO)
    return out


def _today_marked(section_ids=None):
    from attendance.models import AttendanceLog
    from attendance.services import counted

    qs = counted(AttendanceLog.objects.filter(date=timezone.localdate(), enrollment__session__is_current=True))
    if section_ids is not None:
        qs = qs.filter(enrollment__section_id__in=section_ids)
    out = defaultdict(Counter)
    for sid, status, n in qs.values_list("enrollment__section_id", "status").annotate(n=Count("id")):
        out[sid][status] += n
    return out


def _section_row(s, students, att, fee, today, lectures, teachers):
    t = today.get(s.id, Counter())
    return {"id": s.id, "name": s.name, "label": LABELS.get(s.id, str(s)), "class_id": s.class_level_id,
            "incharge": s.incharge_id, "incharge_name": s.incharge.user.display_name if s.incharge_id else None,
            "students": students.get(s.id, 0),
            "attendance": _att_summary(att.get(s.id, Counter())),
            "today": {"marked": sum(t.values()), "present": t["PRESENT"] + t["LATE"] + t["HALF_DAY"],
                      "absent": t["ABSENT"], "leave": t["LEAVE"]},
            "fees": fee.get(s.id, {"billed": ZERO, "paid": ZERO, "due": ZERO, "vouchers": 0, "unpaid": 0}),
            "lectures_week": lectures.get(s.id, 0), "teachers": teachers.get(s.id, 0)}


# ---------------------------------------------------------------- class-wise
LABELS = {}


def classes_overview(month=None):
    first, last = month_range(month)
    LABELS.clear()
    LABELS.update(section_labels())
    sections = list(Section.objects.select_related("class_level", "incharge__user"))
    students = dict(_enrollments().values_list("section_id").annotate(n=Count("id")))
    att = _attendance_by("enrollment__section_id", first, last)
    fee = _fees_by("enrollment__section_id", first)
    today = _today_marked()
    lectures = dict(TimetableEntry.objects.values_list("section_id").annotate(n=Count("id")))
    teachers = dict(TimetableEntry.objects.values_list("section_id").annotate(n=Count("teacher", distinct=True)))
    by_class = defaultdict(list)
    for s in sections:
        by_class[s.class_level_id].append(_section_row(s, students, att, fee, today, lectures, teachers))
    out = []
    for cl in ClassLevel.objects.select_related("campus").order_by("campus__name", "order", "name"):
        rows = by_class.get(cl.id, [])
        c = Counter()
        for r in rows:
            for k in ("present", "late", "half_day", "absent", "leave"):
                c[k.upper()] += r["attendance"][k]
        out.append({"id": cl.id, "name": cl.name, "campus": cl.campus.name if cl.campus_id else "",
                    "students": sum(r["students"] for r in rows), "sections": rows,
                    "attendance": _att_summary(c),
                    "fees": {k: sum((r["fees"][k] for r in rows), ZERO if k in ("billed", "paid", "due") else 0)
                             for k in ("billed", "paid", "due", "vouchers", "unpaid")},
                    "today": {k: sum(r["today"][k] for r in rows) for k in ("marked", "present", "absent", "leave")}})
    return {"month": first.strftime("%Y-%m"), "classes": out}


# ---------------------------------------------------------------- section-wise
def section_detail(section, month=None):
    from attendance.models import RegisterSubmission
    from papers.models import Paper

    first, last = month_range(month)
    enrs = list(_enrollments([section.id]).select_related("student").order_by("roll_number", "student__full_name"))
    att = _attendance_by("enrollment_id", first, last, [section.id])
    fee = _fees_by("enrollment_id", first, [section.id])
    att_all = Counter()
    for c in att.values():
        att_all.update(c)
    fees_all = {"billed": sum((f["billed"] for f in fee.values()), ZERO),
                "paid": sum((f["paid"] for f in fee.values()), ZERO)}
    fees_all["due"] = max(fees_all["billed"] - fees_all["paid"], ZERO)
    week = Counter(TimetableEntry.objects.filter(section=section).values_list("subject_id", flat=True))
    teachers_in_tt = defaultdict(set)
    for sid, name in TimetableEntry.objects.filter(section=section).values_list("subject_id", "teacher__user__full_name"):
        teachers_in_tt[sid].add(name)
    subject_rows = []
    for a in TeacherAssignment.objects.filter(section=section, session__is_current=True) \
            .select_related("subject", "teacher__user").order_by("subject__name"):
        subject_rows.append({"subject": a.subject.name, "teacher": a.teacher.user.display_name, "teacher_id": a.teacher_id,
                             "lessons_week": week.get(a.subject_id, 0), "target": a.lessons_per_week,
                             "also_taught_by": sorted(teachers_in_tt.get(a.subject_id, set()) - {a.teacher.user.full_name})})
    students = []
    for e in enrs:
        f = fee.get(e.id)
        students.append({"id": e.student_id, "name": e.student.full_name, "roll": e.roll_number,
                         "admission_no": e.student.admission_no, "attendance": _att_summary(att.get(e.id, Counter())),
                         "fees": f or None})
    papers = [{"id": p.id, "title": p.title or str(p.subject), "subject": str(p.subject),
               "teacher": p.teacher.user.display_name, "status": p.get_status_display(), "exam_date": p.exam_date}
              for p in Paper.objects.filter(section=section).select_related("subject", "teacher__user")
              .order_by("-id")[:20]]
    registers = RegisterSubmission.objects.filter(section=section, date__gte=first, date__lte=last).count()
    return {
        "id": section.id, "label": section_labels()[section.id], "name": section.name, "class_name": section.class_level.name,
        "class_id": section.class_level_id, "month": first.strftime("%Y-%m"),
        "incharge_name": section.incharge.user.display_name if section.incharge_id else None,
        "incharge_id": section.incharge_id,
        "stats": {"students": len(enrs), "attendance": _att_summary(att_all), "fees": fees_all,
                  "lectures_week": sum(week.values()), "registers_submitted": registers,
                  "students_below_75": sum(1 for s in students if (s["attendance"]["pct"] or 100) < 75),
                  "students_with_dues": sum(1 for s in students if s["fees"] and s["fees"]["due"] > 0)},
        "subjects": subject_rows, "students": students, "papers": papers,
    }


# ---------------------------------------------------------------- teacher-wise
def _teacher_base():
    return StaffProfile.objects.filter(user__role="TEACHER").select_related("user", "campus")


def teachers_overview(month=None):
    from attendance.models import LeaveRequest, RegisterSubmission, StaffAbsence, Substitution
    from papers.models import Paper

    first, last = month_range(month)
    lectures = dict(TimetableEntry.objects.values_list("teacher_id").annotate(n=Count("id")))
    sections = defaultdict(set)
    subjects = defaultdict(set)
    for tid, sec, subj in TimetableEntry.objects.values_list("teacher_id", "section_id", "subject__name"):
        sections[tid].add(sec)
        subjects[tid].add(subj)
    for tid, sec, subj in TeacherAssignment.objects.filter(session__is_current=True) \
            .values_list("teacher_id", "section_id", "subject__name"):
        sections[tid].add(sec)
        subjects[tid].add(subj)
    labels = section_labels()
    incharge = defaultdict(list)
    for sid, tid in Section.objects.exclude(incharge=None).values_list("id", "incharge_id"):
        incharge[tid].append(labels[sid])
    in_month = {"date__gte": first, "date__lte": last}
    registers = dict(RegisterSubmission.objects.filter(**in_month).values_list("submitted_by__staff_profile")
                     .annotate(n=Count("id")))
    absences = dict(StaffAbsence.objects.filter(**in_month).values_list("teacher_id").annotate(n=Count("id")))
    covers = dict(Substitution.objects.filter(**in_month).values_list("substitute_id").annotate(n=Count("id")))
    papers = dict(Paper.objects.values_list("teacher_id").annotate(n=Count("id")))
    pending_leave = dict(LeaveRequest.objects.filter(kind="STAFF_LEAVE", status="PENDING")
                         .values_list("applicant__staff_profile").annotate(n=Count("id")))
    out = []
    for t in _teacher_base().order_by("user__full_name"):
        out.append({"id": t.id, "name": t.user.display_name, "email": t.user.email, "active": t.user.is_active,
                    "campus": t.campus.name if t.campus_id else "",
                    "classes": sorted(labels[s] for s in sections[t.id] if s in labels),
                    "subjects": sorted(subjects[t.id]), "incharge_of": sorted(incharge[t.id]),
                    "lectures_week": lectures.get(t.id, 0), "max_per_day": t.max_per_day, "off_days": t.off_days or [],
                    "registers_submitted": registers.get(t.id, 0), "absent_days": absences.get(t.id, 0),
                    "covers_given": covers.get(t.id, 0), "papers": papers.get(t.id, 0),
                    "pending_leave": pending_leave.get(t.id, 0)})
    return {"month": first.strftime("%Y-%m"), "teachers": out}


def teacher_detail(staff, month=None):
    from attendance.models import LeaveRequest, RegisterSubmission, StaffAbsence, Substitution
    from papers.models import Paper

    first, last = month_range(month)
    in_month = {"date__gte": first, "date__lte": last}
    entries = list(TimetableEntry.objects.filter(teacher=staff)
                   .select_related("section__class_level", "subject", "period").order_by("weekday", "period__number"))
    section_ids = {e.section_id for e in entries} | set(
        TeacherAssignment.objects.filter(teacher=staff, session__is_current=True).values_list("section_id", flat=True))
    students = dict(_enrollments(section_ids).values_list("section_id").annotate(n=Count("id")))
    att = _attendance_by("enrollment__section_id", first, last, section_ids)
    per_section = defaultdict(lambda: {"lectures": 0, "subjects": set()})
    for e in entries:
        per_section[e.section_id]["lectures"] += 1
        per_section[e.section_id]["subjects"].add(e.subject.name)
    for a in TeacherAssignment.objects.filter(teacher=staff, session__is_current=True).select_related("subject"):
        per_section[a.section_id]["subjects"].add(a.subject.name)
    sections = []
    labels = section_labels()
    for s in Section.objects.filter(id__in=section_ids).select_related("class_level"):
        ps = per_section[s.id]
        sections.append({"id": s.id, "label": labels[s.id], "subjects": sorted(ps["subjects"]), "lectures_week": ps["lectures"],
                         "students": students.get(s.id, 0), "incharge": s.incharge_id == staff.id,
                         "attendance_pct": _att_summary(att.get(s.id, Counter()))["pct"]})
    sections.sort(key=lambda x: x["label"])
    per_day = Counter(e.weekday for e in entries)
    return {
        "id": staff.id, "name": staff.user.display_name, "email": staff.user.email, "phone": staff.user.phone,
        "active": staff.user.is_active, "joined_on": staff.joined_on, "campus": staff.campus.name if staff.campus_id else "",
        "off_days": staff.off_days or [], "max_per_day": staff.max_per_day, "month": first.strftime("%Y-%m"),
        "stats": {"lectures_week": len(entries), "classes": len(sections), "busiest_day": max(per_day.values(), default=0),
                  "students_taught": sum(s["students"] for s in sections),
                  "registers_submitted": RegisterSubmission.objects.filter(submitted_by=staff.user, **in_month).count(),
                  "absent_days": StaffAbsence.objects.filter(teacher=staff, **in_month).count(),
                  "covers_given": Substitution.objects.filter(substitute=staff, **in_month).count(),
                  "covered_for_them": Substitution.objects.filter(entry__teacher=staff, **in_month).count()},
        "sections": sections,
        "timetable": [{"weekday": e.weekday, "period": e.period.name, "period_number": e.period.number,
                       "starts_at": e.period.starts_at, "ends_at": e.period.ends_at, "section": str(e.section),
                       "subject": e.subject.name} for e in entries],
        "registers": [{"date": r.date, "section": str(r.section), "period": r.period.name if r.period_id else None,
                       "submitted_at": r.submitted_at}
                      for r in RegisterSubmission.objects.filter(submitted_by=staff.user, **in_month)
                      .select_related("section__class_level", "period").order_by("-date")[:40]],
        "absences": [{"date": a.date, "reason": a.reason, "source": a.source}
                     for a in StaffAbsence.objects.filter(teacher=staff).order_by("-date")[:20]],
        "leave": [{"id": lr.id, "type": lr.get_leave_type_display(), "from": lr.from_date, "to": lr.to_date,
                   "status": lr.status, "message": lr.message}
                  for lr in LeaveRequest.objects.filter(applicant=staff.user, kind="STAFF_LEAVE").order_by("-created_at")[:20]],
        "papers": [{"id": p.id, "title": p.title or str(p.subject), "section": str(p.section), "status": p.get_status_display(),
                    "exam_date": p.exam_date}
                   for p in Paper.objects.filter(teacher=staff).select_related("section__class_level", "subject")
                   .order_by("-id")[:20]],
    }



