from datetime import date

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.services import visible_students
from accounts.views import raise_drf
from core import entitlements
from core.audit import current_school
from core.export import csv_response, wants_export
from core.permissions import HasRole, ReadOnlyFor, SubscriptionAllows

from . import services
from .models import FeeConcession, FeePayment, FeeSettings, FeeStructure, FeeVoucher


def _month(value):
    try:
        return date.fromisoformat(value + "-01" if value and len(value) == 7 else value) if value else None
    except ValueError:
        raise ValidationError({"month": "Use YYYY-MM."})


class FeeStructureSerializer(serializers.ModelSerializer):
    class_name = serializers.CharField(source="class_level.name", read_only=True)

    class Meta:
        model = FeeStructure
        fields = ["id", "session", "class_level", "class_name", "monthly_fee", "due_day"]


class ConcessionSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.full_name", read_only=True)

    class Meta:
        model = FeeConcession
        fields = ["id", "student", "student_name", "kind", "percent_off", "amount_off", "valid_until"]


class FeeSettingsSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = FeeSettings
        exclude = ["id", "updated_by"]
        read_only_fields = ["updated_at"]

    def get_updated_by_name(self, obj):
        u = obj.updated_by
        return f"{u.display_name} ({u.role.lower()})" if u else None


class PaymentSerializer(serializers.ModelSerializer):
    student = serializers.CharField(source="voucher.enrollment.student.full_name", read_only=True)
    month = serializers.DateField(source="voucher.month", read_only=True)
    submitted_by_name = serializers.CharField(source="submitted_by.display_name", read_only=True, default=None)

    class Meta:
        model = FeePayment
        fields = ["id", "voucher", "student", "month", "amount", "method", "gateway_ref", "receipt_image",
                  "receipt_no", "verified", "rejected", "submitted_by_name", "paid_at"]


class VoucherSerializer(serializers.ModelSerializer):
    student = serializers.CharField(source="enrollment.student.full_name", read_only=True)
    student_id = serializers.UUIDField(source="enrollment.student_id", read_only=True)
    admission_no = serializers.CharField(source="enrollment.student.admission_no", read_only=True)
    section = serializers.CharField(source="enrollment.section.__str__", read_only=True)
    total = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    paid = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    balance = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)

    class Meta:
        model = FeeVoucher
        fields = ["id", "student", "student_id", "admission_no", "section", "month", "amount", "discount",
                  "late_fee", "total", "paid", "balance", "due_date", "status", "reminders_sent", "payments"]


class FeeStructureViewSet(viewsets.ModelViewSet):
    serializer_class = FeeStructureSerializer
    pagination_class = None
    permission_classes = [IsAuthenticated, SubscriptionAllows, ReadOnlyFor]
    write_roles = ("ADMIN",)
    read_roles = ("OWNER", "PARENT", "STUDENT")

    def get_queryset(self):
        qs = FeeStructure.objects.select_related("class_level")
        if s := self.request.query_params.get("session"):
            qs = qs.filter(session_id=s)
        else:
            qs = qs.filter(session__is_current=True)
        return qs


class ConcessionViewSet(viewsets.ModelViewSet):
    queryset = FeeConcession.objects.select_related("student")
    serializer_class = ConcessionSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows, ReadOnlyFor]
    write_roles = ("ADMIN",)
    read_roles = ("OWNER",)


class FeeSettingsView(APIView):
    permission_classes = [IsAuthenticated, SubscriptionAllows, ReadOnlyFor]
    write_roles = ("OWNER", "ADMIN")  # shared settings: Owner and Admin edit the same values
    read_roles = ("ADMIN", "PARENT", "STUDENT")  # Admin reads; parents need the merchant details to pay

    def get(self, request):
        return Response(FeeSettingsSerializer(FeeSettings.get()).data)

    def patch(self, request):
        from core.audit import audit

        s = FeeSettingsSerializer(FeeSettings.get(), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save(updated_by=request.user)
        audit(request.user, "FEE_SETTINGS", "fees", fields=list(s.validated_data))
        return Response(FeeSettingsSerializer(FeeSettings.get()).data)


class VoucherViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Admin and Owner see all vouchers; parents and students see their own."""

    serializer_class = VoucherSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    # Parents can still pay fees when the school is Read-only (blueprint 4.2).
    @property
    def allow_in_read_only(self):
        return getattr(self, "action", None) == "submit_receipt"

    def get_queryset(self):
        user = self.request.user
        qs = FeeVoucher.objects.select_related("enrollment__student", "enrollment__section__class_level") \
            .prefetch_related("payments")
        if user.role in ("PARENT", "STUDENT"):
            qs = qs.filter(enrollment__student__in=visible_students(user))
        elif user.role not in ("ADMIN", "OWNER"):
            return qs.none()
        p = self.request.query_params
        if v := p.get("month"):
            qs = qs.filter(month=services.first_of_month(_month(v)))
        if v := p.get("status"):
            qs = qs.filter(status__in=v.split(","))
        if v := p.get("section"):
            qs = qs.filter(enrollment__section_id=v)
        if v := p.get("student"):
            qs = qs.filter(enrollment__student_id=v)
        if p.get("defaulters") == "1":
            qs = qs.filter(status__in=["UNPAID", "PARTIAL"], due_date__lt=timezone.localdate())
        if p.get("call_list") == "1":
            qs = qs.filter(status__in=["UNPAID", "PARTIAL"], reminders_sent__contains=["call_list"])
        return qs

    def list(self, request, *args, **kwargs):
        if wants_export(request):
            rows = ([v.enrollment.student.admission_no, v.enrollment.student.full_name, str(v.enrollment.section),
                     v.month.strftime("%Y-%m"), v.amount, v.discount, v.late_fee, v.total, v.paid, v.balance,
                     v.due_date, v.status] for v in self.get_queryset())
            return csv_response(request, "fee-vouchers.csv", ["Admission no", "Student", "Class", "Month", "Fee",
                                                              "Concession", "Late fee", "Total", "Paid", "Balance",
                                                              "Due", "Status"], rows)
        return super().list(request, *args, **kwargs)

    def _admin(self):
        if self.request.user.role != "ADMIN":
            raise DjangoPermissionDenied("Only the Admin handles fees.")

    @action(detail=False, methods=["post"])
    def generate(self, request):
        try:
            self._admin()
            month = _month(request.data.get("month")) or timezone.localdate()
            return Response(services.generate_vouchers(request.user, month))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)

    @action(detail=True, methods=["post"])
    def collect(self, request, pk=None):
        try:
            self._admin()
            p = services.collect(request.user, self.get_object(), amount=request.data.get("amount"),
                                 method=request.data.get("method", "CASH"),
                                 gateway_ref=request.data.get("gateway_ref", ""))
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(PaymentSerializer(p).data, status=201)

    @action(detail=True, methods=["post"], url_path="submit-receipt")
    def submit_receipt(self, request, pk=None):
        try:
            entitlements.require_feature(current_school(), "online_fees")
            p = services.submit_receipt(
                request.user, self.get_object(), amount=request.data.get("amount"),
                method=request.data.get("method", "RAAST"), gateway_ref=request.data.get("gateway_ref", ""),
                receipt_image=request.FILES.get("receipt_image"),
            )
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(PaymentSerializer(p).data, status=201)

    @action(detail=False, methods=["get"])
    def summary(self, request):
        if request.user.role not in ("ADMIN", "OWNER"):
            raise_drf(DjangoPermissionDenied("Only the Admin and Owner see fee totals."))
        return Response(services.summary(_month(request.query_params.get("month"))))


class PaymentViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("ADMIN", "OWNER")]

    def get_queryset(self):
        qs = FeePayment.objects.select_related("voucher__enrollment__student", "submitted_by")
        if self.request.query_params.get("pending") == "1":
            qs = qs.filter(verified=False, rejected=False)
        return qs

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        return self._decide(request, pk, True)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._decide(request, pk, False)

    def _decide(self, request, pk, approve):
        if request.user.role != "ADMIN":
            raise_drf(DjangoPermissionDenied("Only the Admin verifies payments."))
        payment = get_object_or_404(FeePayment, pk=pk)
        try:
            services.verify_payment(request.user, payment, approve)
        except DjangoValidationError as e:
            raise_drf(e)
        return Response(PaymentSerializer(payment).data)
