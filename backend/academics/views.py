"""Academics endpoints. Roles follow matrix 3.2: the Admin writes, the Owner views."""
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.services import remove_user, restore_user
from accounts.views import raise_drf
from core import entitlements
from core.audit import current_school
from core.export import csv_response, wants_export
from core.entitlements import LimitReached
from core.permissions import ReadOnlyFor, SubscriptionAllows

from . import services
from .models import (AcademicSession, Campus, ClassLevel, Enrollment, Holiday, ModuleVisibility, Notice, Period, Section,
                     TimetableEntry,
                     StaffProfile, Subject)
from .serializers import (PeriodSerializer, TimetableEntrySerializer, CampusSerializer, ClassLevelSerializer, GuardianInput, ModuleVisibilitySerializer,
                          NoticeSerializer, PromoteSerializer, SectionSerializer, SessionSerializer,
                          StudentCreateSerializer, StudentDetailSerializer, StudentSerializer,
                          SubjectSerializer, TeacherCreateSerializer, TeacherSerializer)

PERMS = [IsAuthenticated, SubscriptionAllows, ReadOnlyFor]
ALL_SCHOOL_ROLES = ("OWNER", "ADMIN", "TEACHER", "STUDENT", "PARENT")


class CampusViewSet(viewsets.ModelViewSet):
    """The Owner adds campuses (plan limit: max_campuses)."""

    pagination_class = None  # small reference list (dropdowns)
    queryset = Campus.objects.all().order_by("name")
    serializer_class = CampusSerializer
    permission_classes = PERMS
    write_roles = ("OWNER",)
    read_roles = ("ADMIN", "TEACHER")

    def perform_create(self, serializer):
        try:
            entitlements.check_limit(current_school(), "max_campuses", Campus.objects.count())
        except LimitReached as e:
            raise_drf(e)
        serializer.save()


class SessionViewSet(viewsets.ModelViewSet):
    pagination_class = None  # small reference list (dropdowns)
    queryset = AcademicSession.objects.all()
    serializer_class = SessionSerializer
    permission_classes = PERMS
    write_roles = ("ADMIN",)
    read_roles = ALL_SCHOOL_ROLES


class ClassLevelViewSet(viewsets.ModelViewSet):
    pagination_class = None  # small reference list (dropdowns)
    serializer_class = ClassLevelSerializer
    permission_classes = PERMS
    write_roles = ("ADMIN",)
    read_roles = ("OWNER", "TEACHER")

    def perform_create(self, serializer):
        cl = serializer.save()
        names = self.request.data.get("sections")
        if isinstance(names, str):
            names = [n.strip() for n in names.split(",")]
        for name in [n for n in (names or ["A"]) if n][:12]:
            Section.objects.get_or_create(class_level=cl, name=name[:20])

    def get_queryset(self):
        qs = ClassLevel.objects.prefetch_related("sections")
        if c := self.request.query_params.get("campus"):
            qs = qs.filter(campus_id=c)
        return qs


class SectionTeachersMixin:
    @action(detail=True, methods=["get", "put"], url_path="teachers")
    def teachers(self, request, pk=None):
        """GET / PUT a class's subject teachers: [{"subject": id, "teacher": staff id}]."""
        from . import timetable

        section = self.get_object()
        if request.method == "PUT":
            pairs = []
            for row in request.data.get("pairs") or []:
                lpw = row.get("lessons_per_week")
                try:
                    lpw = int(lpw) if lpw not in (None, "") else None
                except (TypeError, ValueError):
                    raise ValidationError({"lessons_per_week": "A number, e.g. 6."})
                if lpw is not None and not 0 <= lpw <= 40:
                    raise ValidationError({"lessons_per_week": "Between 1 and 40."})
                pairs.append((get_object_or_404(Subject, pk=row.get("subject")),
                              get_object_or_404(StaffProfile.objects.select_related("user"), pk=row.get("teacher")),
                              lpw))
            try:
                timetable.set_section_teachers(request.user, section, pairs)
            except (DjangoValidationError, DjangoPermissionDenied) as e:
                raise_drf(e)
        return Response([{"subject": a.subject_id, "subject_name": a.subject.name, "teacher": a.teacher_id,
                          "teacher_name": a.teacher.user.display_name, "lessons_per_week": a.lessons_per_week}
                         for a in timetable.section_teachers(section)])


class SectionViewSet(SectionTeachersMixin, viewsets.ModelViewSet):
    """Sections can be renamed at any time; every screen shows the class label (e.g. "Class 5-Blue")
    from the current name, so a rename shows up everywhere at once."""

    pagination_class = None  # small reference list (dropdowns)
    serializer_class = SectionSerializer
    permission_classes = PERMS
    write_roles = ("ADMIN",)
    read_roles = ("OWNER", "TEACHER")

    def perform_update(self, serializer):
        from core.audit import audit

        old = serializer.instance.name
        section = serializer.save()
        if section.name != old:
            audit(self.request.user, "SECTION_RENAMED", str(section), old=old, new=section.name)

    def perform_destroy(self, section):
        from core.audit import audit

        if section.enrollments.exists():
            raise ValidationError({"detail": f"{section} has students. Move them to another section first."})
        label = str(section)
        section.delete()
        audit(self.request.user, "SECTION_DELETED", label)

    def get_queryset(self):
        qs = Section.objects.select_related("class_level", "incharge__user")
        if c := self.request.query_params.get("class_level"):
            qs = qs.filter(class_level_id=c)
        if self.request.query_params.get("mine") == "1" and self.request.user.role == "TEACHER":
            # classes this teacher teaches: assigned, class in-charge, or on the timetable
            from django.db.models import Q

            staff = getattr(self.request.user, "staff_profile", None)
            qs = qs.filter(Q(id__in=services.teacher_section_ids(self.request.user)) | Q(incharge=staff) |
                           Q(timetable__teacher=staff)).distinct()
        return qs


class SubjectViewSet(viewsets.ModelViewSet):
    pagination_class = None  # small reference list (dropdowns)
    queryset = Subject.objects.all().order_by("name")
    serializer_class = SubjectSerializer
    permission_classes = PERMS
    write_roles = ("ADMIN",)
    read_roles = ALL_SCHOOL_ROLES


class TeacherViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                     viewsets.GenericViewSet):
    """The Admin adds teachers with subjects, classes, salary and joining date."""

    serializer_class = TeacherSerializer
    permission_classes = PERMS
    write_roles = ("ADMIN",)
    read_roles = ("OWNER",)

    def get_queryset(self):
        qs = StaffProfile.objects.filter(user__role="TEACHER").select_related("user").order_by("user__full_name")
        if q := self.request.query_params.get("q"):
            qs = qs.filter(user__full_name__icontains=q)
        if self.action == "list" and self.request.query_params.get("include_disabled") != "1":
            qs = qs.filter(user__is_active=True)
        return qs

    def create(self, request):
        s = TeacherCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            profile = services.create_teacher(request.user, **s.validated_data)
        except (DjangoValidationError, DjangoPermissionDenied, LimitReached) as e:
            raise_drf(e)
        return Response(TeacherSerializer(profile).data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        profile = serializer.save()
        user = profile.user
        for f in ("full_name", "phone", "whatsapp_number"):
            if f in self.request.data:
                setattr(user, f, self.request.data[f])
        user.save()

    @action(detail=True, methods=["put"])
    def assignments(self, request, pk=None):
        from .serializers import AssignmentInput

        s = AssignmentInput(data=request.data.get("assignments", []), many=True)
        s.is_valid(raise_exception=True)
        try:
            services.set_assignments(request.user, self.get_object(), s.validated_data)
        except DjangoValidationError as e:
            raise_drf(e)
        return Response(TeacherSerializer(self.get_object()).data)

    @action(detail=True, methods=["post"])
    def disable(self, request, pk=None):
        profile = self.get_object()
        try:
            remove_user(request.user, profile.user)
        except DjangoPermissionDenied as e:
            raise_drf(e)
        profile.user.refresh_from_db()
        return Response(TeacherSerializer(profile).data)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        profile = self.get_object()
        try:
            restore_user(request.user, profile.user)
        except (DjangoPermissionDenied, DjangoValidationError, LimitReached) as e:
            raise_drf(e)
        profile.user.refresh_from_db()
        return Response(TeacherSerializer(profile).data)


class StudentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                     viewsets.GenericViewSet):
    """Only the Admin adds, removes or promotes students. Others see what they are allowed to."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, ReadOnlyFor]
    write_roles = ("ADMIN",)
    read_roles = ALL_SCHOOL_ROLES

    def get_serializer_class(self):
        return StudentDetailSerializer if self.action == "retrieve" else StudentSerializer

    def get_queryset(self):
        p = self.request.query_params
        qs = services.visible_students(self.request.user).prefetch_related(
            Prefetch("enrollments", queryset=Enrollment.objects.select_related("session", "section__class_level"))
        )
        if self.action == "retrieve":
            qs = qs.prefetch_related("guardianships__guardian")
        if v := p.get("status"):
            qs = qs.filter(status=v)
        elif self.action == "list":
            qs = qs.filter(status="ACTIVE")
        if v := p.get("section"):
            qs = qs.filter(enrollments__section_id=v, enrollments__session__is_current=True)
        if v := p.get("class_level"):
            qs = qs.filter(enrollments__section__class_level_id=v, enrollments__session__is_current=True)
        if v := p.get("session"):
            qs = qs.filter(enrollments__session_id=v)
        if v := p.get("shift"):
            qs = qs.filter(enrollments__section__shift=v, enrollments__session__is_current=True)
        if v := p.get("q"):
            qs = qs.filter(full_name__icontains=v) | qs.filter(admission_no__icontains=v)
        if v := p.get("fee_status"):
            # Paid / Partial / Defaulter (any unpaid voucher past due)
            from django.utils import timezone

            if v == "DEFAULTER":
                qs = qs.filter(enrollments__vouchers__status__in=["UNPAID", "PARTIAL"],
                               enrollments__vouchers__due_date__lt=timezone.localdate())
            else:
                qs = qs.filter(enrollments__vouchers__status=v)
        if v := p.get("attendance_band"):
            qs = _filter_attendance_band(qs, v)
        return qs.distinct()

    def list(self, request, *args, **kwargs):
        if wants_export(request):
            qs = self.get_queryset()
            rows = []
            for st in qs:
                cur = next((e for e in st.enrollments.all() if e.session.is_current), None)
                rows.append([st.admission_no, st.full_name, str(cur.section) if cur else "",
                             cur.roll_number if cur else "", st.status, st.admission_date, st.date_of_birth or "",
                             st.gender])
            return csv_response(request, "students.csv", ["Admission no", "Name", "Class", "Roll", "Status",
                                                          "Admitted", "Date of birth", "Gender"], rows)
        return super().list(request, *args, **kwargs)

    def create(self, request):
        s = StudentCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            student = services.create_student(request.user, **s.validated_data)
        except (DjangoValidationError, DjangoPermissionDenied, LimitReached) as e:
            raise_drf(e)
        return Response(StudentDetailSerializer(student).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def guardians(self, request, pk=None):
        s = GuardianInput(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            services.add_guardian(request.user, self.get_object(), **s.validated_data)
        except (DjangoValidationError, DjangoPermissionDenied, LimitReached) as e:
            raise_drf(e)
        return Response(StudentDetailSerializer(self.get_object()).data)

    @action(detail=True, methods=["post"])
    def remove(self, request, pk=None):
        """Mark as left and disable the student's own login. History stays."""
        student = self.get_object()
        services.promote(request.user, enrollments=student.enrollments.filter(session__is_current=True),
                         to_session=services.current_session(), outcome=request.data.get("outcome", "LEFT"))
        if student.user:
            try:
                remove_user(request.user, student.user)
            except DjangoPermissionDenied:
                pass
        student.refresh_from_db()
        return Response(StudentDetailSerializer(student).data)

    @action(detail=False, methods=["post"])
    def promote(self, request):
        s = PromoteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        from_section = data.pop("from_section", None)
        if from_section is not None:
            # Every active student of the section in the current session, however many.
            data["enrollments"] = list(Enrollment.objects.filter(
                section=from_section, session__is_current=True, status="ACTIVE").select_related("student"))
        if not data.get("enrollments"):
            raise ValidationError({"enrollments": "Choose a section or students to move."})
        try:
            n = services.promote(request.user, **data)
        except DjangoValidationError as e:
            raise_drf(e)
        return Response({"moved": n})

    @action(detail=False, methods=["post"], parser_classes=[MultiPartParser, FormParser], url_path="import")
    def import_csv(self, request):
        try:
            entitlements.require_feature(current_school(), "csv_import")
        except DjangoPermissionDenied as e:
            raise_drf(e)
        f = request.FILES.get("file")
        campus = Campus.objects.filter(pk=request.data.get("campus")).first() or Campus.objects.first()
        if not f or campus is None:
            raise ValidationError({"file": "Upload a CSV file (and create a campus first)."})
        try:
            result = services.import_students_csv(request.user, f, campus)
        except DjangoValidationError as e:
            raise_drf(e)
        return Response(result)

    @action(detail=False, methods=["get"], url_path="import-template")
    def import_template(self, request):
        return Response({"columns": services.CSV_COLUMNS})


def _filter_attendance_band(qs, band):
    """<75%, 75-90%, >90% present in the current session."""
    from django.db.models import Count, F, FloatField, Q
    from django.db.models.functions import Cast

    from attendance.services import get_settings

    src = get_settings().counted_sources
    qs = qs.annotate(
        _total=Count("enrollments__attendance", filter=Q(enrollments__session__is_current=True,
                                                         enrollments__attendance__source__in=src)),
        _present=Count("enrollments__attendance", filter=Q(
            enrollments__session__is_current=True, enrollments__attendance__source__in=src,
            enrollments__attendance__status__in=["PRESENT", "LATE", "HALF_DAY"])),
    ).filter(_total__gt=0).annotate(_pct=Cast(F("_present"), FloatField()) * 100.0 / F("_total"))
    if band == "LT75":
        return qs.filter(_pct__lt=75)
    if band == "75_90":
        return qs.filter(_pct__gte=75, _pct__lte=90)
    if band == "GT90":
        return qs.filter(_pct__gt=90)
    return qs


class NoticeViewSet(viewsets.ModelViewSet):
    """Notices and announcements. Owner and Admin post in-app notices; only the Owner chooses extra
    channels (WhatsApp / email), which send the notice to every selected parent, teacher and student."""

    serializer_class = NoticeSerializer
    permission_classes = PERMS
    write_roles = ("ADMIN", "OWNER")
    read_roles = ALL_SCHOOL_ROLES

    AUDIENCE_FOR_ROLE = {"TEACHER": "TEACHERS", "PARENT": "PARENTS", "STUDENT": "STUDENTS"}

    def get_queryset(self):
        qs = Notice.objects.select_related("created_by").prefetch_related("sections")
        role = self.request.user.role
        if role in self.AUDIENCE_FOR_ROLE:
            qs = qs.filter(audiences__contains=[self.AUDIENCE_FOR_ROLE[role]])
        return qs

    def perform_create(self, serializer):
        from core.audit import audit

        audiences = [a for a in (self.request.data.get("audiences") or []) if a in services.AUDIENCES]
        if not audiences:
            raise ValidationError({"audiences": "Choose who should receive it."})
        channels = [c for c in (self.request.data.get("channels") or []) if c in services.BROADCAST_CHANNELS]
        if channels and self.request.user.role != "OWNER":
            raise ValidationError({"channels": "Only the Owner sends notices by WhatsApp, SMS or email."})
        # Channels the Owner set to "send every notice automatically" apply to every notice.
        from notifications.services import auto_notice_channels

        channels = sorted(set(channels) | set(auto_notice_channels()))
        notice = serializer.save(created_by=self.request.user, audiences=audiences, channels=channels,
                                 audience="ALL" if len(audiences) == 3 else audiences[0])
        services.broadcast_notice(notice)
        audit(self.request.user, "SEND_NOTICE", notice.title, audiences=audiences, channels=channels)

    @action(detail=False, methods=["post"], url_path="preview")
    def preview(self, request):
        """How many people a notice would reach (shown before sending)."""
        from django.db import transaction

        audiences = [a for a in (request.data.get("audiences") or []) if a in services.AUDIENCES]
        if not audiences:
            return Response({"recipients": 0})
        with transaction.atomic():
            n = Notice.objects.create(title="preview", body="", audiences=audiences)
            if request.data.get("sections"):
                n.sections.set(request.data["sections"])
            count = services.notice_recipients(n).count()
            transaction.set_rollback(True)  # nothing is saved
        return Response({"recipients": count})


class ModuleVisibilityViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Public / Logged in / Role-restricted per public-facing module (blueprint 6)."""

    pagination_class = None  # small reference list (dropdowns)
    queryset = ModuleVisibility.objects.all().order_by("module")
    serializer_class = ModuleVisibilitySerializer
    permission_classes = PERMS
    write_roles = ("ADMIN",)
    read_roles = ("OWNER",)


# ---------------------------------------------------------------- timetable
class PeriodViewSet(viewsets.ModelViewSet):
    """The bell schedule. The Admin edits it; everyone in the agency can read it."""

    queryset = Period.objects.all()
    serializer_class = PeriodSerializer
    pagination_class = None
    permission_classes = PERMS
    write_roles = ("ADMIN",)
    read_roles = ALL_SCHOOL_ROLES

    def perform_update(self, serializer):
        """Changing which days a period runs keeps the timetable in step: lectures on days it no longer
        runs are removed; days it now runs are filled (automatic timetable)."""
        from . import timetable

        period = serializer.save()
        gone = TimetableEntry.objects.filter(period=period).exclude(weekday__in=period.days) if period.days else             TimetableEntry.objects.none()
        removed = gone.count()
        gone.delete()
        if period.is_break:
            TimetableEntry.objects.filter(period=period).delete()
        else:
            timetable.schedule_fill()
        if removed:
            from core.audit import audit

            audit(self.request.user, "PERIOD_DAYS", period.name, removed=removed, days=period.days)

    def perform_destroy(self, period):
        """Deleting a period also removes its lectures from every class (the screen asks first)."""
        from core.audit import audit

        n = period.entries.count()
        period.delete()
        audit(self.request.user, "PERIOD_DELETED", period.name, lectures_removed=n)


class TimetableViewSet(viewsets.ModelViewSet):
    """The Admin builds and edits the timetable; each change notifies the class and the teachers.
    Filters: ?section=  ?teacher=  ?weekday=  (teachers default to their own lectures)."""

    serializer_class = TimetableEntrySerializer
    pagination_class = None
    permission_classes = PERMS
    write_roles = ("ADMIN",)
    read_roles = ALL_SCHOOL_ROLES

    def get_queryset(self):
        p = self.request.query_params
        qs = TimetableEntry.objects.select_related("section__class_level", "period", "subject", "teacher__user")
        user = self.request.user
        if user.role in ("STUDENT", "PARENT"):
            sections = services.visible_students(user).filter(enrollments__session__is_current=True) \
                .values_list("enrollments__section_id", flat=True)
            qs = qs.filter(section_id__in=list(sections))
        if v := p.get("section"):
            qs = qs.filter(section_id=v)
        if v := p.get("teacher"):
            qs = qs.filter(teacher_id=v)
        elif user.role == "TEACHER" and not p.get("section"):
            qs = qs.filter(teacher__user=user)
        if (v := p.get("weekday")) not in (None, ""):
            qs = qs.filter(weekday=v)
        return qs.order_by("section", "weekday", "period__number")

    def _save(self, request, instance=None):
        from . import timetable

        s = TimetableEntrySerializer(instance, data=request.data, partial=instance is not None)
        s.is_valid(raise_exception=True)
        d = {**({"section": instance.section, "weekday": instance.weekday, "period": instance.period,
                 "subject": instance.subject, "teacher": instance.teacher, "room": instance.room} if instance else {}),
             **s.validated_data}
        try:
            if instance and (d["section"], d["weekday"], d["period"]) != (instance.section, instance.weekday, instance.period):
                timetable.delete_entry(request.user, instance, notify=False)  # moved to another slot
            entry = timetable.save_entry(request.user, section=d["section"], weekday=d["weekday"], period=d["period"],
                                         subject=d["subject"], teacher=d["teacher"], room=d.get("room", ""),
                                         notify=d.get("notify", True))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        # "Also apply to" other weekdays: same subject, teacher and room; days where it clashes are reported.
        applied, skipped = [], []
        for wd in request.data.get("also_days") or []:
            try:
                wd = int(wd)
                if wd == int(d["weekday"]):
                    continue
                timetable.save_entry(request.user, section=d["section"], weekday=wd, period=d["period"],
                                     subject=d["subject"], teacher=d["teacher"], room=d.get("room", ""),
                                     notify=d.get("notify", True))
                applied.append(wd)
            except (DjangoValidationError, ValueError) as e:
                skipped.append({"weekday": wd, "reason": "; ".join(getattr(e, "messages", [str(e)]))})
        data = TimetableEntrySerializer(entry).data
        data.update({"also_applied": applied, "also_skipped": skipped})
        return Response(data, status=201 if instance is None else 200)

    def create(self, request, *args, **kwargs):
        return self._save(request)

    def update(self, request, *args, **kwargs):
        return self._save(request, self.get_object())

    def destroy(self, request, *args, **kwargs):
        from . import timetable

        try:
            timetable.delete_entry(request.user, self.get_object(), notify=request.query_params.get("notify") != "0")
        except DjangoPermissionDenied as e:
            raise_drf(e)
        return Response(status=204)

    @action(detail=False, methods=["post"])
    def copy(self, request):
        """Copy another class's week: {"from_section", "section"}."""
        from . import timetable

        source = get_object_or_404(Section, pk=request.data.get("from_section"))
        target = get_object_or_404(Section, pk=request.data.get("section"))
        if source.id == target.id:
            raise ValidationError({"from_section": "Choose a different class."})
        try:
            return Response(timetable.copy_week(request.user, source, target,
                                                notify=request.data.get("notify", True) is not False))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)

    @action(detail=False, methods=["get", "put"])
    def availability(self, request):
        """GET every teacher's days off / daily limit / load; PUT {"teacher", "off_days", "max_per_day"}."""
        from . import timetable

        if request.user.role not in ("ADMIN", "OWNER"):
            raise PermissionDenied("Only the Admin.")
        if request.method == "PUT":
            staff = get_object_or_404(StaffProfile.objects.select_related("user"), pk=request.data.get("teacher"))
            try:
                r = timetable.set_availability(request.user, staff, off_days=request.data.get("off_days") or [],
                                               max_per_day=request.data.get("max_per_day"))
            except (DjangoValidationError, DjangoPermissionDenied) as e:
                raise_drf(e)
            return Response({**r, "teachers": timetable.availability()})
        return Response(timetable.availability())

    @action(detail=False, methods=["post"])
    def week(self, request):
        """Save a class's whole week at once: {"section", "cells": [...], "notify"}."""
        from . import timetable

        section = get_object_or_404(Section, pk=request.data.get("section"))
        try:
            result = timetable.save_week(request.user, section, request.data.get("cells") or [],
                                         notify=request.data.get("notify", True) is not False)
        except timetable.WeekClash as e:
            n = len(e.errors)
            return Response({"detail": f"{n} cell{'s' if n > 1 else ''} need fixing; nothing was saved.",
                             "cells": e.errors}, status=400)
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(result)

    @action(detail=False, methods=["post"])
    def autofill(self, request):
        from . import timetable

        if request.data.get("all"):
            if request.user.role != "ADMIN":
                raise PermissionDenied("Only the Admin edits the timetable.")
            r = timetable.fill_empty(borrow_free=bool(request.data.get("borrow_free", True)))
            return Response({"filled": r["added"], "skipped": r["empty"], "classes": len(r["sections"])})
        section = get_object_or_404(Section, pk=request.data.get("section"))
        try:
            result = timetable.autofill(request.user, section, overwrite=bool(request.data.get("overwrite")),
                                        notify=bool(request.data.get("notify")))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(result)

    @action(detail=False, methods=["get"])
    def today(self, request):
        """The dashboard banner: the signed-in user's own timetable for today."""
        from django.utils import timezone

        from . import timetable

        from attendance.services import holiday_name

        day = timezone.localdate()
        return Response({"weekday": timetable.WEEKDAY_NAMES[day.weekday()], "date": day,
                         "holiday": holiday_name(day), "groups": timetable.today_for_user(request.user, day)})


class HolidaySerializer(serializers.ModelSerializer):
    class Meta:
        model = Holiday
        fields = ["id", "date", "name"]


class HolidayViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Days off for the whole agency. Admin / Owner add a date range (optionally announced to everyone);
    everyone can see them. Attendance, timetables and dashboards follow automatically."""

    serializer_class = HolidaySerializer
    pagination_class = None
    permission_classes = PERMS
    write_roles = ("ADMIN", "OWNER")
    read_roles = ALL_SCHOOL_ROLES

    def get_queryset(self):
        qs = Holiday.objects.all()
        if v := self.request.query_params.get("year"):
            qs = qs.filter(date__year=v)
        if v := self.request.query_params.get("from"):
            qs = qs.filter(date__gte=v)
        return qs

    def create(self, request):
        from datetime import date as d
        from datetime import timedelta

        from core.audit import audit

        try:
            start = d.fromisoformat(request.data.get("from_date"))
            end = d.fromisoformat(request.data.get("to_date") or request.data.get("from_date"))
        except (TypeError, ValueError):
            raise ValidationError({"from_date": "Choose the date(s)."})
        name = (request.data.get("name") or "").strip()
        if not name:
            raise ValidationError({"name": "Give the holiday a name, e.g. Eid ul Adha."})
        if end < start or (end - start).days > 120:
            raise ValidationError({"to_date": "Up to 120 days, ending on or after the start."})
        created, day = [], start
        while day <= end:
            h, _ = Holiday.objects.update_or_create(date=day, defaults={"name": name[:120], "created_by": request.user})
            created.append(h)
            day += timedelta(days=1)
        audit(request.user, "HOLIDAY", name, start=start.isoformat(), end=end.isoformat())
        if request.data.get("announce"):
            from notifications.services import auto_notice_channels

            when = f"{start:%a %d %b}" + (f" to {end:%a %d %b %Y}" if end != start else f" {start:%Y}")
            notice = Notice.objects.create(
                title=f"Holiday: {name}", body=f"The school will be closed on {when} for {name}.",
                audiences=list(services.AUDIENCES), audience="ALL", created_by=request.user,
                channels=sorted(set(c for c in auto_notice_channels() if c in services.BROADCAST_CHANNELS)))
            services.broadcast_notice(notice)
        return Response(HolidaySerializer(created, many=True).data, status=201)

    @action(detail=False, methods=["post"], url_path="remove")
    def remove(self, request):
        """Remove every holiday with this name (e.g. undo a whole Eid break)."""
        if request.user.role not in ("ADMIN", "OWNER"):
            raise PermissionDenied("Only the Admin or Owner.")
        n, _ = Holiday.objects.filter(name=request.data.get("name", "")).delete()
        return Response({"removed": n})
