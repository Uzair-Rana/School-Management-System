"""Owner / Admin analytics board: KPIs and chart-ready datasets for one agency.

GET /api/analytics/board?from=YYYY-MM-DD&to=YYYY-MM-DD&campus=<id>

Every dataset has a ``kind`` that tells the web app which chart types fit it:
  series   - x is time (months or days), one or more measures
  category - x is a category (class, campus), one or more measures
  parts    - part-to-whole: items [{name, value}]
  matrix   - x labels, y labels, values [[x, y, v]]
  ratio    - a single 0..100 value (gauge / ring)
Datasets marked advanced need the plan feature ``analytics_full``; on other plans they are
listed with ``locked: true`` and no data, so the board can show what an upgrade unlocks.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import entitlements
from core.audit import current_school
from core.permissions import HasRole, SubscriptionAllows

PRESENT = ["PRESENT", "LATE", "HALF_DAY"]

# key -> (title, kind, unit, advanced)
DATASETS = {
    "fees_trend": ("Fees billed vs collected", "series", "PKR", False),
    "fee_status": ("Fee vouchers by status", "parts", "vouchers", False),
    "attendance_trend": ("Attendance rate by day", "series", "%", False),
    "attendance_status": ("Attendance by status", "parts", "records", False),
    "students_by_class": ("Students by class", "category", "students", False),
    "students_by_gender": ("Students by gender", "parts", "students", False),
    "collection_rate": ("Fee collection rate", "ratio", "%", False),
    "attendance_rate": ("Attendance rate", "ratio", "%", False),
    "students_by_campus": ("Students by campus", "parts", "students", False),
    "collection_methods": ("Collections by payment method", "parts", "PKR", True),
    "attendance_by_class": ("Attendance rate by class", "category", "%", True),
    "dues_by_class": ("Outstanding dues by class", "category", "PKR", True),
    "admissions_trend": ("New admissions by month", "series", "students", True),
    "attendance_heatmap": ("Attendance heatmap (weekday × week)", "matrix", "%", True),
    "teacher_load": ("Sections per teacher (top 12)", "category", "sections", True),
    "attendance_by_source": ("Online vs biometric", "parts", "records", False),
    "attendance_source_trend": ("Daily marking by source", "series", "records", False),
    "checkin_times": ("Biometric check-in times", "category", "students", True),
}


def _pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def _num(v):
    return float(v or 0)


def _months(start, end):
    out, d = [], start.replace(day=1)
    while d <= end:
        out.append(d)
        d = (d + timedelta(days=32)).replace(day=1)
    return out


class BoardView(APIView):
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER", "ADMIN")]

    def get(self, request):
        from academics.models import AcademicSession, Campus, ClassLevel, Enrollment, Student, TeacherAssignment
        from accounts.models import User
        from attendance.models import AttendanceLog
        from django.utils import timezone
        from fees.models import FeePayment, FeeVoucher

        today = timezone.localdate()
        try:
            end = date.fromisoformat(request.query_params.get("to") or today.isoformat())
            start = date.fromisoformat(request.query_params.get("from") or (end - timedelta(days=89)).isoformat())
        except ValueError:
            raise ValidationError({"from": "Use YYYY-MM-DD."})
        if start > end:
            start, end = end, start
        campus = request.query_params.get("campus") or None
        # Attendance source: TEACHER (online, marked in the app) or BIOMETRIC (device punch); empty = both
        source = (request.query_params.get("source") or "").upper()
        if source not in ("", "TEACHER", "BIOMETRIC"):
            raise ValidationError({"source": "TEACHER or BIOMETRIC"})

        school = current_school()
        advanced = entitlements.has_feature(school, "analytics_full")
        session = AcademicSession.objects.filter(is_current=True).first()

        enr = Enrollment.objects.filter(session=session, status="ACTIVE") if session else Enrollment.objects.none()
        # The Owner's attendance method decides what counts; the source switch only exists for HYBRID.
        from attendance.services import get_settings

        cfg = get_settings()
        if cfg.method != "HYBRID":
            source = ""
        att_all = AttendanceLog.objects.filter(date__gte=start, date__lte=end, source__in=cfg.counted_sources)
        att = att_all.filter(source=source) if source else att_all
        vouchers = FeeVoucher.objects.filter(month__gte=start.replace(day=1), month__lte=end)
        payments = FeePayment.objects.filter(verified=True, voucher__in=vouchers)
        students = Student.objects.filter(status="ACTIVE")
        teachers = User.objects.filter(role="TEACHER", is_active=True)
        if campus:
            enr = enr.filter(section__class_level__campus_id=campus)
            att = att.filter(enrollment__section__class_level__campus_id=campus)
            att_all = att_all.filter(enrollment__section__class_level__campus_id=campus)
            vouchers = vouchers.filter(enrollment__section__class_level__campus_id=campus)
            payments = payments.filter(voucher__enrollment__section__class_level__campus_id=campus)
            students = students.filter(enrollments__in=enr).distinct()
            teachers = teachers.filter(staff_profile__campus_id=campus)

        # ---------------- KPIs
        billed_q = vouchers.aggregate(a=Sum("amount"), d=Sum("discount"), l=Sum("late_fee"))
        billed = _num(billed_q["a"]) - _num(billed_q["d"]) + _num(billed_q["l"])
        collected = _num(payments.aggregate(s=Sum("amount"))["s"])
        att_counts = dict(att.order_by().values("status").annotate(n=Count("id")).values_list("status", "n"))
        att_total = sum(att_counts.values())
        att_present = sum(att_counts.get(s, 0) for s in PRESENT)
        today_logs = AttendanceLog.objects.filter(date=today, source__in=[source] if source else cfg.counted_sources)
        if campus:
            today_logs = today_logs.filter(enrollment__section__class_level__campus_id=campus)
        kpis = {
            "students": students.count(),
            "teachers": teachers.count(),
            "parents": User.objects.filter(role="PARENT", is_active=True).count(),
            "attendance_rate": _pct(att_present, att_total),
            "absent_today": today_logs.filter(status="ABSENT").count(),
            "billed": billed,
            "collected": collected,
            "pending": max(billed - collected, 0),
            "collection_rate": _pct(collected, billed),
            "defaulters": vouchers.filter(status__in=["UNPAID", "PARTIAL"], due_date__lt=today).count(),
            "new_admissions": students.filter(admission_date__gte=start, admission_date__lte=end).count(),
        }

        data = {}

        # ---------------- fees
        months = _months(start, end)
        labels = [m.strftime("%b %Y") for m in months]
        bm = defaultdict(float)
        for r in vouchers.annotate(m=TruncMonth("month")).values("m").annotate(
                a=Sum("amount"), d=Sum("discount"), l=Sum("late_fee")).order_by():
            bm[r["m"]] = _num(r["a"]) - _num(r["d"]) + _num(r["l"])
        cm = {r["m"]: _num(r["s"]) for r in payments.annotate(m=TruncMonth("voucher__month")).values("m")
              .annotate(s=Sum("amount")).order_by()}
        data["fees_trend"] = {"x": labels, "series": [
            {"name": "Billed", "data": [bm.get(m, 0) for m in months]},
            {"name": "Collected", "data": [cm.get(m, 0) for m in months]},
            {"name": "Outstanding", "data": [max(bm.get(m, 0) - cm.get(m, 0), 0) for m in months]},
        ]}
        st = dict(vouchers.order_by().values("status").annotate(n=Count("id")).values_list("status", "n"))
        data["fee_status"] = {"items": [{"name": "Paid", "value": st.get("PAID", 0)},
                                        {"name": "Partial", "value": st.get("PARTIAL", 0)},
                                        {"name": "Unpaid", "value": st.get("UNPAID", 0)}]}
        data["collection_rate"] = {"value": kpis["collection_rate"], "label": "of billed fees collected"}

        # ---------------- attendance
        by_day = {r["date"]: r for r in att.order_by().values("date").annotate(
            t=Count("id"), p=Count("id", filter=Q(status__in=PRESENT)))}
        days = sorted(by_day)
        data["attendance_trend"] = {"x": [d.strftime("%d %b") for d in days],
                                    "series": [{"name": "Present %", "data": [_pct(by_day[d]["p"], by_day[d]["t"]) for d in days]}]}
        data["attendance_status"] = {"items": [{"name": n, "value": att_counts.get(k, 0)} for k, n in
                                               [("PRESENT", "Present"), ("LATE", "Late"), ("HALF_DAY", "Half day"),
                                                ("LEAVE", "Leave"), ("ABSENT", "Absent")]]}
        data["attendance_rate"] = {"value": kpis["attendance_rate"], "label": "present (incl. late)"}

        # ---------------- attendance source (ignores the source filter so both are always compared)
        src = dict(att_all.order_by().values("source").annotate(n=Count("id")).values_list("source", "n"))
        data["attendance_by_source"] = {"items": [{"name": "Online (teacher app)", "value": src.get("TEACHER", 0)},
                                                  {"name": "Biometric device", "value": src.get("BIOMETRIC", 0)}]}
        sd = defaultdict(lambda: {"TEACHER": 0, "BIOMETRIC": 0})
        for r in att_all.order_by().values("date", "source").annotate(n=Count("id")):
            sd[r["date"]][r["source"]] = r["n"]
        sdays = sorted(sd)
        data["attendance_source_trend"] = {"x": [d.strftime("%d %b") for d in sdays], "series": [
            {"name": "Online (teacher app)", "data": [sd[d]["TEACHER"] for d in sdays]},
            {"name": "Biometric device", "data": [sd[d]["BIOMETRIC"] for d in sdays]},
        ]}
        kpis["biometric_share"] = _pct(src.get("BIOMETRIC", 0), sum(src.values()))

        # ---------------- students
        classes = list(ClassLevel.objects.filter(**({"campus_id": campus} if campus else {}))
                       .order_by("order", "name").values_list("name", flat=True).distinct())
        classes = list(dict.fromkeys(classes))
        g = defaultdict(lambda: defaultdict(int))
        for r in enr.values("section__class_level__name", "student__gender").annotate(n=Count("id")).order_by():
            g[r["section__class_level__name"]][(r["student__gender"] or "").upper()[:1]] += r["n"]
        classes = [c for c in classes if c in g]
        data["students_by_class"] = {"x": classes, "series": [
            {"name": "Boys", "data": [g[c]["M"] for c in classes]},
            {"name": "Girls", "data": [g[c]["F"] for c in classes]},
        ] + ([{"name": "Not set", "data": [g[c][""] for c in classes]}] if any(g[c][""] for c in classes) else [])}
        gender = defaultdict(int)
        for c in classes:
            for k, v in g[c].items():
                gender[k] += v
        data["students_by_gender"] = {"items": [{"name": "Boys", "value": gender["M"]},
                                                {"name": "Girls", "value": gender["F"]}]
                                      + ([{"name": "Not set", "value": gender[""]}] if gender[""] else [])}
        camp = enr.values("section__class_level__campus__name").annotate(n=Count("id")).order_by("-n")
        data["students_by_campus"] = {"items": [{"name": r["section__class_level__campus__name"], "value": r["n"]}
                                                for r in camp]}

        # ---------------- advanced
        if advanced:
            meth = payments.values("method").annotate(s=Sum("amount")).order_by("-s")
            data["collection_methods"] = {"items": [{"name": r["method"].title(), "value": _num(r["s"])} for r in meth]}

            ac = {r["enrollment__section__class_level__name"]: _pct(r["p"], r["t"]) for r in att.values(
                "enrollment__section__class_level__name").annotate(
                t=Count("id"), p=Count("id", filter=Q(status__in=PRESENT))).order_by()}
            cls = [c for c in classes if c in ac]
            data["attendance_by_class"] = {"x": cls, "series": [{"name": "Present %", "data": [ac[c] for c in cls]}]}

            dues = defaultdict(float)
            for v in vouchers.filter(status__in=["UNPAID", "PARTIAL"]).annotate(
                    paid_sum=Coalesce(Sum("payments__amount", filter=Q(payments__verified=True)), Value(Decimal("0")),
                                      output_field=DecimalField())).values(
                    "enrollment__section__class_level__name", "amount", "discount", "late_fee", "paid_sum"):
                dues[v["enrollment__section__class_level__name"]] += _num(v["amount"]) - _num(v["discount"]) + \
                    _num(v["late_fee"]) - _num(v["paid_sum"])
            cls = [c for c in classes if dues.get(c)]
            data["dues_by_class"] = {"x": cls, "series": [{"name": "Outstanding", "data": [round(dues[c]) for c in cls]}]}

            adm_start = min(start, end.replace(day=1) - timedelta(days=330)).replace(day=1)
            am = {r["m"]: r["n"] for r in Student.objects.filter(admission_date__gte=adm_start, admission_date__lte=end)
                  .annotate(m=TruncMonth("admission_date")).values("m").annotate(n=Count("id")).order_by()}
            ams = _months(adm_start, end)
            data["admissions_trend"] = {"x": [m.strftime("%b %Y") for m in ams],
                                        "series": [{"name": "Admissions", "data": [am.get(m, 0) for m in ams]}]}

            cells, weeks = {}, []
            for d in days:
                wk = (d - timedelta(days=d.weekday())).strftime("%d %b")
                if wk not in weeks:
                    weeks.append(wk)
                cells[(wk, d.weekday())] = _pct(by_day[d]["p"], by_day[d]["t"])
            wd = [i for i in range(7) if any((w, i) in cells for w in weeks)]
            data["attendance_heatmap"] = {"x": weeks, "y": [["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i] for i in wd],
                                          "values": [[xi, yi, cells[(w, i)]] for xi, w in enumerate(weeks)
                                                     for yi, i in enumerate(wd) if (w, i) in cells]}

            # Arrival times from biometric punches, in 15-minute slots
            slots = defaultdict(int)
            for t in att_all.filter(source="BIOMETRIC", check_in__isnull=False).values_list("check_in", flat=True):
                slots[(t.hour, t.minute // 15 * 15)] += 1
            keys = sorted(slots)
            data["checkin_times"] = {"x": [f"{h:02d}:{m:02d}" for h, m in keys],
                                     "series": [{"name": "Check-ins", "data": [slots[k] for k in keys]}]}

            load = TeacherAssignment.objects.filter(session=session).values("teacher__user__full_name") \
                .annotate(n=Count("section", distinct=True)).order_by("-n")[:12] if session else []
            data["teacher_load"] = {"x": [r["teacher__user__full_name"] for r in load],
                                    "series": [{"name": "Sections", "data": [r["n"] for r in load]}]}

        datasets = []
        for key, (title, kind, unit, adv) in DATASETS.items():
            if key == "students_by_campus" and len(data.get(key, {}).get("items", [])) < 2:
                continue  # one campus: nothing to compare
            if key in ("attendance_by_source", "attendance_source_trend") and cfg.method != "HYBRID":
                continue  # one source only: nothing to compare
            if key == "checkin_times" and cfg.method == "ONLINE":
                continue  # no device punches
            locked = adv and not advanced
            datasets.append({"key": key, "title": title, "kind": kind, "unit": unit, "advanced": adv,
                             "locked": locked, "data": None if locked else data.get(key)})
        return Response({
            "range": {"from": start, "to": end}, "campus": campus, "source": source or None, "advanced": advanced,
            "attendance_method": cfg.method,
            "campuses": list(Campus.objects.values("id", "name")),
            "kpis": kpis, "datasets": datasets,
        })

