from datetime import date as d

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import StaffProfile, Student, TimetableEntry
from accounts.models import User
from accounts.views import raise_drf
from core.permissions import HasRole, SubscriptionAllows

from . import cover
from .models import LeaveRequest, StaffAbsence, Substitution


def _day(v):
    try:
        return d.fromisoformat(v) if v else timezone.localdate()
    except ValueError:
        raise ValidationError({"date": "Use YYYY-MM-DD."})


ADMINISH = [IsAuthenticated, SubscriptionAllows, HasRole("ADMIN", "OWNER")]


class CoverBoardView(APIView):
    """Admin: who is absent on a day, their lectures, and who covers each one."""

    permission_classes = ADMINISH

    def get(self, request):
        day = _day(request.query_params.get("date"))
        board = cover.cover_board(day)
        return Response({"date": day, "absent": board, "uncovered": sum(a["uncovered"] for a in board),
                         "teachers": [{"id": t.id, "name": t.user.display_name} for t in
                                      StaffProfile.objects.filter(user__role="TEACHER", user__is_active=True)
                                      .select_related("user").order_by("user__full_name")]})


class AbsenceView(APIView):
    permission_classes = ADMINISH

    def post(self, request):
        staff = get_object_or_404(StaffProfile, pk=request.data.get("teacher"))
        try:
            a = cover.mark_absent(request.user, staff, _day(request.data.get("date")), request.data.get("reason", ""))
        except DjangoPermissionDenied as e:
            raise_drf(e)
        return Response({"id": a.id}, status=201)

    def delete(self, request, pk):
        try:
            cover.unmark_absent(request.user, get_object_or_404(StaffAbsence, pk=pk))
        except DjangoPermissionDenied as e:
            raise_drf(e)
        return Response(status=204)


class FreeTeachersView(APIView):
    permission_classes = ADMINISH

    def get(self, request):
        entry = get_object_or_404(TimetableEntry.objects.select_related("period"), pk=request.query_params.get("entry"))
        return Response(cover.free_teachers(_day(request.query_params.get("date")), entry.period))


class SubstitutionView(APIView):
    permission_classes = ADMINISH

    def post(self, request):
        entry = get_object_or_404(TimetableEntry.objects.select_related("period", "section", "subject", "teacher__user"),
                                  pk=request.data.get("entry"))
        substitute = get_object_or_404(StaffProfile, pk=request.data.get("substitute"))
        try:
            s = cover.assign_cover(request.user, entry=entry, day=_day(request.data.get("date")), substitute=substitute,
                                   note=request.data.get("note", ""))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response({"id": s.id}, status=201)

    def delete(self, request, pk):
        if request.user.role != "ADMIN":
            raise_drf(DjangoPermissionDenied("Only the Admin."))
        get_object_or_404(Substitution, pk=pk).delete()
        return Response(status=204)


# ---------------------------------------------------------------- leave applications & messages
class LeaveSerializer(serializers.ModelSerializer):
    applicant_name = serializers.CharField(source="applicant.display_name", read_only=True)
    applicant_role = serializers.CharField(source="applicant.role", read_only=True)
    student_name = serializers.CharField(source="student.full_name", read_only=True, default=None)
    section = serializers.SerializerMethodField()
    recipient_name = serializers.CharField(source="recipient.display_name", read_only=True, default=None)
    decided_by_name = serializers.CharField(source="decided_by.display_name", read_only=True, default=None)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    leave_type_label = serializers.CharField(source="get_leave_type_display", read_only=True)
    days = serializers.SerializerMethodField()

    class Meta:
        model = LeaveRequest
        fields = ["id", "kind", "kind_label", "applicant_name", "applicant_role", "student", "student_name", "section",
                  "recipient", "recipient_name", "leave_type", "leave_type_label", "from_date", "to_date", "days",
                  "subject", "message", "status", "reply", "decided_by_name", "decided_at", "created_at"]
        read_only_fields = ["status", "reply", "decided_at"]

    def get_section(self, obj):
        e = obj.student.current_enrollment() if obj.student_id else None
        return str(e.section) if e else None

    def get_days(self, obj):
        return (obj.to_date - obj.from_date).days + 1 if obj.from_date and obj.to_date else None


class LeaveViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Students / parents -> teachers (leave or message); teachers -> Admin (own leave).
    Lists what the signed-in user sent, plus (teachers, Admin) what was sent to them."""

    serializer_class = LeaveSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows]

    def get_queryset(self):
        u = self.request.user
        qs = LeaveRequest.objects.select_related("applicant", "student", "recipient", "decided_by")
        box = self.request.query_params.get("box")
        if u.role == "ADMIN":
            mine = Q(kind=LeaveRequest.Kind.STAFF_LEAVE) | Q(applicant=u)
            qs = qs.filter(mine)
        elif u.role == "OWNER":
            qs = qs.filter(kind=LeaveRequest.Kind.STAFF_LEAVE)
        elif u.role == "TEACHER":
            qs = qs.filter(recipient=u) if box == "inbox" else qs.filter(applicant=u) if box == "sent" else \
                qs.filter(Q(recipient=u) | Q(applicant=u))
        else:
            qs = qs.filter(applicant=u)
        for f in ("status", "kind"):
            if v := self.request.query_params.get(f):
                qs = qs.filter(**{f: v})
        return qs

    def create(self, request):
        data = request.data
        kind = data.get("kind")
        fd = _day(data["from_date"]) if data.get("from_date") else None
        td = _day(data["to_date"]) if data.get("to_date") else None
        try:
            if kind == LeaveRequest.Kind.STAFF_LEAVE:
                req = cover.submit_staff_leave(request.user, from_date=fd, to_date=td, message=data.get("message", ""),
                                               leave_type=data.get("leave_type", "SICK"))
            else:
                student = get_object_or_404(Student, pk=data.get("student"))
                recipient = get_object_or_404(User, pk=data["recipient"]) if data.get("recipient") else None
                req = cover.submit_student_request(request.user, student=student, kind=kind, message=data.get("message", ""),
                                                   subject=data.get("subject", ""), from_date=fd, to_date=td,
                                                   recipient=recipient, leave_type=data.get("leave_type", "SICK"))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(LeaveSerializer(req).data, status=201)

    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        req = get_object_or_404(LeaveRequest, pk=pk)
        approve = request.data.get("approve")
        try:
            cover.decide(request.user, req, approve=None if approve is None else bool(approve),
                         reply=request.data.get("reply", ""))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(LeaveSerializer(req).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        try:
            req = cover.cancel(request.user, get_object_or_404(LeaveRequest, pk=pk))
        except DjangoPermissionDenied as e:
            raise_drf(e)
        return Response(LeaveSerializer(req).data)

    @action(detail=False, methods=["get"])
    def teachers(self, request):
        """Who a student / parent can write to for a given child (class in-charge first)."""
        student = get_object_or_404(Student, pk=request.query_params.get("student"))
        try:
            cover._check_family(request.user, student)
        except DjangoPermissionDenied as e:
            raise_drf(e)
        enr = student.current_enrollment()
        incharge = enr.section.incharge.user_id if enr and enr.section.incharge_id else None
        return Response([{"id": str(u.id), "name": u.display_name, "incharge": u.id == incharge}
                         for u in cover.student_teachers(student)])
