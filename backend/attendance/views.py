from datetime import date as date_cls

from django.core import signing
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import Enrollment, Section
from academics.services import teacher_section_ids, visible_students
from accounts.views import raise_drf
from core.permissions import HasRole, SubscriptionAllows

from . import services
from .models import AttendanceCorrection, AttendanceLog, AttendanceSettings, AttendanceStatus, BiometricDevice


def _date(value):
    try:
        return date_cls.fromisoformat(value) if value else timezone.localdate()
    except ValueError:
        raise ValidationError({"date": "Use YYYY-MM-DD."})


class MySectionsView(APIView):
    """Teacher home: the classes (and, lecture-wise, the periods) this teacher may mark today,
    following the attendance rules in Settings and today's timetable."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("TEACHER")]

    def get(self, request):
        from academics.timetable import teacher_tasks

        return Response(teacher_tasks(request.user, timezone.localdate()))


class SheetView(APIView):
    """GET a class register for a day (and period, lecture-wise). POST marks it - only the teacher the
    attendance rules allow, today only."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("TEACHER", "ADMIN", "OWNER")]

    def _period(self, value):
        from academics.models import Period

        return get_object_or_404(Period, pk=value) if value else None

    def get(self, request):
        from academics.timetable import can_mark

        from .models import PeriodAttendance

        section = get_object_or_404(Section.objects.select_related("class_level", "incharge__user"),
                                    pk=request.query_params.get("section"))
        day = _date(request.query_params.get("date"))
        period = self._period(request.query_params.get("period"))
        cfg = services.get_settings()
        if request.user.role == "TEACHER":
            reason = can_mark(request.user, section, day, period, cfg)
            if reason and section.id not in teacher_section_ids(request.user):
                raise PermissionDenied(reason)
        else:
            reason = "Only teachers mark attendance."
        logs = {l.enrollment_id: l for l in AttendanceLog.objects.filter(enrollment__section=section, date=day)}
        per = {}
        if period is not None:
            per = {p.enrollment_id: p for p in PeriodAttendance.objects.filter(enrollment__section=section, date=day,
                                                                              period=period)}
        rows = []
        for e in Enrollment.objects.filter(section=section, session__is_current=True, status="ACTIVE") \
                .select_related("student"):
            l = logs.get(e.id)
            p = per.get(e.id)
            rows.append({
                "enrollment": e.id, "roll_number": e.roll_number, "student": e.student.full_name,
                "student_id": str(e.student_id), "log": l.id if l else None,
                "status": (p.status if p else None) if period is not None else (l.status if l else None),
                "day_status": l.status if l else None,
                "source": l.source if l else None, "check_in": l.check_in if l else None,
                "parent_reply": l.parent_reply if l else "",
            })
        # Roll numbers are text ("1", "2", "10", "A-3"): sort numbers by value, the rest after them.
        rows.sort(key=lambda r: (0, int(r["roll_number"]), "") if str(r["roll_number"]).isdigit()
                  else (1, 0, str(r["roll_number"])))
        today = timezone.localdate()
        from .models import RegisterSubmission

        sub = RegisterSubmission.objects.filter(section=section, date=day, period=period).select_related("submitted_by").first()
        if sub and reason is None:
            reason = "Submitted. Request a correction to change it."
        return Response({
            "section": section.id, "label": str(section), "date": day, "rows": rows,
            "submitted": {"by": sub.submitted_by.display_name if sub.submitted_by else None, "at": sub.submitted_at}
            if sub else None,
            "period": period.id if period else None, "period_name": period.name if period else None,
            "method": cfg.method, "frequency": cfg.frequency, "taken_by": cfg.taken_by,
            "incharge": section.incharge.user.display_name if section.incharge_id else None,
            "editable": request.user.role == "TEACHER" and day == today and reason is None,
            "not_editable_reason": None if (reason is None and day == today) else
            (reason if reason else "This day is closed."),
            "closed": day < today,
            "working_day": services.is_working_day(day, cfg),
            "holiday": services.holiday_name(day),
            "can_correct": cfg.teachers_can_correct,
        })

    def post(self, request):
        section = get_object_or_404(Section, pk=request.data.get("section"))
        day = _date(request.data.get("date"))
        try:
            n = services.mark(request.user, section=section, date=day, entries=request.data.get("entries", []),
                              period=self._period(request.data.get("period")))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response({"saved": n})


class StudentAttendanceView(APIView):
    """A student's attendance: parents (own children), the student, teachers, Admin, Owner."""

    permission_classes = [IsAuthenticated, SubscriptionAllows]

    def get(self, request, student_id):
        student = get_object_or_404(visible_students(request.user), pk=student_id)
        qs = services.counted(AttendanceLog.objects.filter(enrollment__student=student,
                                                           enrollment__session__is_current=True))
        if f := request.query_params.get("from"):
            qs = qs.filter(date__gte=_date(f))
        if t := request.query_params.get("to"):
            qs = qs.filter(date__lte=_date(t))
        counts = dict(qs.order_by().values("status").annotate(n=Count("id")).values_list("status", "n"))
        total = sum(counts.values())
        present = sum(counts.get(s, 0) for s in ("PRESENT", "LATE", "HALF_DAY"))
        return Response({
            "student": student.full_name,
            "summary": {"total": total, "percent": round(100 * present / total, 1) if total else None, **counts},
            "days": list(qs.order_by("-date").values("id", "date", "status", "source", "check_in", "parent_reply")[:120]),
        })


class SummaryView(APIView):
    """Live view for Admin and Owner: per-section counts for a day."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("ADMIN", "OWNER")]

    def get(self, request):
        day = _date(request.query_params.get("date"))
        sections = Section.objects.select_related("class_level").annotate(
            students=Count("enrollments", filter=Q(enrollments__session__is_current=True,
                                                   enrollments__status="ACTIVE"), distinct=True),
        )
        logs = (services.counted(AttendanceLog.objects.filter(date=day)).order_by()
                .values("enrollment__section_id", "status").annotate(n=Count("id")))
        by_section = {}
        for r in logs:
            by_section.setdefault(r["enrollment__section_id"], {})[r["status"]] = r["n"]
        from .models import RegisterSubmission

        subs = {}
        for sub in RegisterSubmission.objects.filter(date=day).select_related("submitted_by", "period").order_by("submitted_at"):
            subs.setdefault(sub.section_id, []).append({
                "by": sub.submitted_by.display_name if sub.submitted_by else None, "at": sub.submitted_at,
                "period": sub.period.name if sub.period else None, "present": sub.present, "students": sub.students})
        rows = [{"section": s.id, "label": str(s), "students": s.students, **by_section.get(s.id, {}),
                 "marked": sum(by_section.get(s.id, {}).values()), "submissions": subs.get(s.id, [])}
                for s in sections]
        totals = {k: sum(r.get(k, 0) for r in rows) for k in ["students", "marked", *AttendanceStatus.values]}
        with_students = [r for r in rows if r["students"]]
        totals["registers_submitted"] = sum(1 for r in with_students if r["submissions"])
        totals["registers_expected"] = len(with_students)
        holiday = services.holiday_name(day)
        if holiday or not services.is_working_day(day):
            totals["registers_expected"] = 0  # nothing due on a holiday / day off
        return Response({"date": day, "totals": totals, "sections": rows, "holiday": holiday})


class CorrectionSerializer(serializers.ModelSerializer):
    student = serializers.CharField(source="log.enrollment.student.full_name", read_only=True)
    section = serializers.CharField(source="log.enrollment.section.__str__", read_only=True)
    date = serializers.DateField(source="log.date", read_only=True)
    old_status = serializers.CharField(source="log.status", read_only=True)
    requested_by_name = serializers.CharField(source="requested_by.display_name", read_only=True)

    class Meta:
        model = AttendanceCorrection
        fields = ["id", "log", "student", "section", "date", "old_status", "new_status", "reason",
                  "requested_by_name", "requested_at", "status", "decided_at"]
        read_only_fields = ["status", "decided_at"]


class CorrectionListView(ListAPIView):
    serializer_class = CorrectionSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("TEACHER", "ADMIN", "OWNER")]

    def get_queryset(self):
        qs = AttendanceCorrection.objects.select_related(
            "log__enrollment__student", "log__enrollment__section__class_level", "requested_by").order_by("-requested_at")
        if self.request.user.role == "TEACHER":
            qs = qs.filter(requested_by=self.request.user)
        if st := self.request.query_params.get("status"):
            qs = qs.filter(status=st)
        return qs

    def post(self, request):
        if request.user.role != "TEACHER":
            raise PermissionDenied("Only teachers request corrections.")
        s = CorrectionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            c = services.request_correction(request.user, log=s.validated_data["log"],
                                            new_status=s.validated_data["new_status"],
                                            reason=s.validated_data["reason"])
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(CorrectionSerializer(c).data, status=201)


class CorrectionDecisionView(APIView):
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("ADMIN")]

    def post(self, request, pk, decision):
        c = get_object_or_404(AttendanceCorrection, pk=pk)
        try:
            services.decide_correction(request.user, c, approve=(decision == "approve"))
        except DjangoValidationError as e:
            raise_drf(e)
        return Response(CorrectionSerializer(c).data)


class ParentReplyView(APIView):
    """Public: the one-tap 'give reason' link from the absence alert. Served on the public schema."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def _log(self, token):
        try:
            data = services.read_reply_token(token)
        except signing.BadSignature:
            raise ValidationError("This link is invalid or has expired.")
        return data["s"], data["l"]

    def get(self, request, token):
        schema, log_id = self._log(token)
        with schema_context(schema):
            log = get_object_or_404(AttendanceLog.objects.select_related("enrollment__student"), pk=log_id)
            return Response({"student": log.enrollment.student.full_name, "date": log.date,
                             "status": log.status, "reply": log.parent_reply})

    def post(self, request, token):
        schema, log_id = self._log(token)
        reason = (request.data.get("reason") or "").strip()[:255]
        if not reason:
            raise ValidationError({"reason": "Please write a reason."})
        with schema_context(schema):
            AttendanceLog.objects.filter(pk=log_id).update(parent_reply=reason)
        return Response({"detail": "Thank you. The school has your reason."})


# ---------------------------------------------------------------- settings (Owner) and devices
class AttendanceSettingsSerializer(serializers.ModelSerializer):
    method_label = serializers.CharField(source="get_method_display", read_only=True)
    updated_by_name = serializers.SerializerMethodField()

    def get_updated_by_name(self, obj):
        u = obj.updated_by
        return f"{u.display_name} ({u.role.lower()})" if u else None
    biometric_allowed = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceSettings
        fields = ["method", "method_label", "frequency", "taken_by", "updated_by_name", "school_starts_at", "school_ends_at",
                  "late_after_minutes",
                  "half_day_after",
                  "absent_after", "working_days", "notify_absent", "notify_late", "teachers_can_correct",
                  "auto_timetable", "biometric_allowed", "updated_at"]

    def get_biometric_allowed(self, obj):
        return services.biometric_allowed()


class AttendanceSettingsView(APIView):
    """Everyone in the agency reads it (screens adapt); only the Owner changes it."""

    permission_classes = [IsAuthenticated, SubscriptionAllows]

    def get(self, request):
        return Response(AttendanceSettingsSerializer(services.get_settings()).data)

    def patch(self, request):
        s = AttendanceSettingsSerializer(services.get_settings(), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        try:
            cfg = services.update_settings(request.user, dict(s.validated_data))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(AttendanceSettingsSerializer(cfg).data)


class DeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = BiometricDevice
        fields = ["id", "name", "location", "campus_id", "is_active", "last_seen_at", "punches_received", "created_at"]


class DeviceListView(APIView):
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER", "ADMIN")]

    def get(self, request):
        from core import entitlements
        from core.audit import current_school

        return Response({
            "devices": DeviceSerializer(BiometricDevice.objects.filter(is_active=True).order_by("name"), many=True).data,
            "limit": entitlements.get(current_school()).get("biometric_devices"),
        })

    def post(self, request):
        try:
            d, token = services.add_device(request.user, name=request.data.get("name", ""),
                                           location=request.data.get("location", ""),
                                           campus_id=request.data.get("campus_id") or None)
        except DjangoPermissionDenied as e:
            raise_drf(e)
        # The token is shown once; the desktop agent stores it.
        return Response({**DeviceSerializer(d).data, "token": token}, status=201)


class DeviceDetailView(APIView):
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER", "ADMIN")]

    def delete(self, request, pk):
        d = get_object_or_404(BiometricDevice, pk=pk)
        d.is_active = False
        d.save(update_fields=["is_active"])
        from core.audit import audit

        audit(request.user, "REMOVE_BIOMETRIC_DEVICE", d.name)
        return Response(status=204)


class PunchView(APIView):
    """Biometric agent: POST punches with header ``X-Device-Token`` (and ``X-School``)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        from core.permissions import school_subscription

        device = services.device_for_token(request.headers.get("X-Device-Token", ""))
        if device is None:
            return Response({"detail": "Unknown or removed device."}, status=401)
        sub = school_subscription(request)
        if sub is None or sub.status not in ("TRIAL", "ACTIVE", "GRACE"):
            return Response({"detail": "This agency's subscription is not active."}, status=403)
        punches = request.data.get("punches") or []
        if not isinstance(punches, list) or len(punches) > 5000:
            raise ValidationError({"punches": "Send a list of up to 5000 punches."})
        try:
            return Response(services.record_punches(device, punches))
        except DjangoPermissionDenied as e:
            return Response({"detail": str(e)}, status=409)


# ---------------------------------------------------------------- register sheet (month grid) and history
class RegisterView(APIView):
    """GET /api/attendance/register?section=&month=YYYY-MM[&period=]  ->  the register as a sheet:
    students x working days, each cell's status, who submitted each day, and which day (if any) the
    signed-in teacher may still fill in (today, until they submit)."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("TEACHER", "ADMIN", "OWNER")]

    def get(self, request):
        import calendar
        from datetime import date as d

        from academics.models import Period
        from academics.timetable import can_mark

        from .models import PeriodAttendance, RegisterSubmission

        section = get_object_or_404(Section.objects.select_related("class_level"), pk=request.query_params.get("section"))
        period = get_object_or_404(Period, pk=request.query_params["period"]) if request.query_params.get("period") else None
        today = timezone.localdate()
        try:
            y, m = [int(x) for x in (request.query_params.get("month") or today.strftime("%Y-%m")).split("-")]
            first = d(y, m, 1)
        except ValueError:
            raise ValidationError({"month": "Use YYYY-MM."})
        last = d(y, m, calendar.monthrange(y, m)[1])
        cfg = services.get_settings()
        if request.user.role == "TEACHER":
            reason = can_mark(request.user, section, today, period, cfg)
            if reason and section.id not in teacher_section_ids(request.user):
                raise PermissionDenied(reason)
        else:
            reason = "Only teachers mark attendance."
        from academics.models import Holiday

        holidays = dict(Holiday.objects.filter(date__gte=first, date__lte=last).values_list("date", "name"))
        days = [d(y, m, i) for i in range(1, last.day + 1)
                if d(y, m, i).weekday() in cfg.working_days and d(y, m, i) not in holidays]
        enrollments = list(Enrollment.objects.filter(section=section, session__is_current=True, status="ACTIVE")
                           .select_related("student"))
        enrollments.sort(key=lambda e: (0, int(e.roll_number), "") if str(e.roll_number).isdigit() else (1, 0, e.roll_number))
        if period is not None:
            src = PeriodAttendance.objects.filter(enrollment__section=section, date__gte=first, date__lte=last, period=period)
        else:
            src = AttendanceLog.objects.filter(enrollment__section=section, date__gte=first, date__lte=last)
        cells = {}  # {enrollment: {date: {"s": status, "l": log id (daily only), "d": from device}}}
        for r in src.values("id", "enrollment_id", "date", "status", *(["source", "check_in"] if period is None else [])):
            cells.setdefault(r["enrollment_id"], {})[r["date"].isoformat()] = {
                "s": r["status"], "l": r["id"] if period is None else None,
                "d": r.get("source") == "BIOMETRIC", "t": r["check_in"].strftime("%H:%M") if r.get("check_in") else None}
        subs = {s.date.isoformat(): {"by": s.submitted_by.display_name if s.submitted_by else None,
                                     "at": s.submitted_at, "present": s.present, "students": s.students}
                for s in RegisterSubmission.objects.filter(section=section, date__gte=first, date__lte=last, period=period)
                .select_related("submitted_by")}
        editable = (request.user.role == "TEACHER" and reason is None and first <= today <= last
                    and today.weekday() in cfg.working_days and today not in holidays and today.isoformat() not in subs)
        return Response({
            "section": section.id, "label": str(section), "month": first.strftime("%Y-%m"),
            "period": period.id if period else None, "period_name": period.name if period else None,
            "method": cfg.method, "days": [x.isoformat() for x in days], "today": today.isoformat(),
            "editable_date": today.isoformat() if editable else None,
            "not_editable_reason": None if editable else (
                "Submitted. Request a correction to change it." if today.isoformat() in subs else
                f"Today is a holiday ({holidays[today]})." if today in holidays else
                "Today is not a school day, so there is nothing to mark." if today.weekday() not in cfg.working_days
                else reason or "Past days are locked."),
            "submissions": subs, "can_correct": cfg.teachers_can_correct,
            "holidays": {k.isoformat(): v for k, v in holidays.items()},
            "rows": [{"enrollment": e.id, "roll_number": e.roll_number, "student": e.student.full_name,
                      "cells": cells.get(e.id, {}),
                      "log_today": None} for e in enrollments],
        })


class HistoryView(APIView):
    """A teacher's teaching record: lectures per day for a week, and whether each register was submitted."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("TEACHER")]

    def get(self, request):
        from datetime import date as d
        from datetime import timedelta

        from academics.timetable import teacher_history

        today = timezone.localdate()
        try:
            start = d.fromisoformat(request.query_params["week"]) if request.query_params.get("week") else \
                today - timedelta(days=today.weekday())
        except ValueError:
            raise ValidationError({"week": "Use YYYY-MM-DD."})
        start = start - timedelta(days=start.weekday())  # always a Monday
        days = teacher_history(request.user, start, start + timedelta(days=6))
        lectures = [x for day in days for x in day["lectures"] if not day["future"]]
        return Response({
            "week_start": start, "week_end": start + timedelta(days=6), "days": days,
            "summary": {"lectures": len(lectures),
                        "registers_submitted": sum(1 for x in lectures if x["register"] == "SUBMITTED"),
                        "registers_missing": sum(1 for x in lectures if x["register"] is None)},
        })
