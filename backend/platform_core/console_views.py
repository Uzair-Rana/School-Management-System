"""Platform Admin console API (blueprint 5), served on the public schema at /api/console/.

Student privacy (5.6): the console shows school-level data and Owner/Admin
contacts only. Individual students' records are reachable only through the
audited "log in as".
"""
import csv
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, DecimalField, Q, Sum
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.serializers import MeSerializer
from core import entitlements, platform_settings
from core.audit import platform_audit
from core.auth import issue_tokens
from core.permissions import IsPlatformStaff

from . import services
from .models import (AddOn, Announcement, Coupon, Invoice, LoginDirectory, PlanPriceHistory, PlatformAuditLog,
                     PlatformSetting, School, SchoolNote, Subscription, SubscriptionPlan, UsageSnapshot)
from .serializers import (AddOnSerializer, AnnouncementSerializer, AuditSerializer, CouponSerializer,
                          InvoiceSerializer, NoteSerializer, OverrideSerializer, PlanSerializer,
                          PriceHistorySerializer, SchoolAddOnSerializer, SchoolCreateSerializer,
                          SchoolListSerializer, StaffSerializer, UsageSerializer)

CONSOLE = [IsAuthenticated, IsPlatformStaff]


def drf(e):
    raise ValidationError(getattr(e, "message_dict", None) or e.messages)


class ConsoleLoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        email = (request.data.get("email") or "").strip().lower()
        with schema_context("public"):
            user = authenticate(request, username=email, password=request.data.get("password", ""))
            if user is None or not user.platform_role:
                return Response({"detail": "Wrong email or password."}, status=401)
            user.last_login = timezone.now()
            user.save(update_fields=["last_login"])
            return Response({**issue_tokens(user, "public"), "user": MeSerializer(user).data})


class FeatureCatalogView(APIView):
    """Every limit and feature a plan can have (drives the plans editor)."""

    permission_classes = CONSOLE

    def get(self, request):
        return Response(entitlements.FEATURE_CATALOG)


class ConsoleMeView(APIView):
    permission_classes = CONSOLE

    def get(self, request):
        return Response(MeSerializer(request.user).data)


def _latest_snapshots(school_ids):
    snaps = UsageSnapshot.objects.filter(school_id__in=school_ids).order_by("school_id", "-taken_at") \
        .distinct("school_id")
    return {s.school_id: s for s in snaps}


class DashboardView(APIView):
    """Home cards (blueprint 5.1)."""

    permission_classes = CONSOLE

    def get(self, request):
        today = timezone.localdate()
        schools = School.objects.exclude(schema_name="public")
        subs = list(Subscription.objects.select_related("plan", "school").exclude(school__schema_name="public"))
        by_status = {s: 0 for s in Subscription.Status.values}
        mrr = Decimal("0")
        for sub in subs:
            by_status[sub.status] += 1
            mrr += services.monthly_value(sub)

        month_start = today.replace(day=1)
        paid_this_month = Invoice.objects.filter(status="PAID", paid_at__date__gte=month_start) \
            .aggregate(s=Sum("amount"))["s"] or Decimal("0")
        renewals_30 = [s for s in subs if s.status in ("ACTIVE", "GRACE") and s.current_period_end
                       and s.current_period_end <= today + timedelta(days=30)]

        trials = [s for s in subs if s.status == "TRIAL"]
        ever_trial = PlatformAuditLog.objects.filter(action="STATUS_TRIAL").values("school").distinct().count()
        converted = PlatformAuditLog.objects.filter(action="STATUS_ACTIVE", data__previous="TRIAL") \
            .values("school").distinct().count()

        growth = []
        for i in range(11, -1, -1):
            start = (month_start - timedelta(days=i * 30)).replace(day=1)
            end = (start + timedelta(days=32)).replace(day=1)
            growth.append({
                "month": start.strftime("%Y-%m"),
                "new": schools.filter(created_at__date__gte=start, created_at__date__lt=end).count(),
                "churned": PlatformAuditLog.objects.filter(action="STATUS_CANCELLED", at__date__gte=start,
                                                           at__date__lt=end).count(),
            })

        snaps = _latest_snapshots([s.school_id for s in subs])
        totals = {"students": 0, "teachers": 0, "parents": 0, "active_users": 0, "whatsapp_sent": 0}
        for snap in snaps.values():
            for k in ("students", "teachers", "parents"):
                totals[k] += (snap.counts or {}).get(k, 0)
            totals["active_users"] += snap.active_users
            totals["whatsapp_sent"] += snap.whatsapp_sent

        alerts = []
        for s in trials:
            if s.trial_ends_on and s.trial_ends_on <= today + timedelta(days=3):
                alerts.append({"kind": "trial_ending", "school": s.school_id, "name": s.school.name,
                               "detail": f"Trial ends {s.trial_ends_on:%d %b}"})
        for inv in Invoice.objects.filter(status="FAILED").select_related("school")[:20]:
            alerts.append({"kind": "payment_failed", "school": inv.school_id, "name": inv.school.name,
                           "detail": f"Payment of {inv.amount} failed"})
        for sub in subs:
            snap = snaps.get(sub.school_id)
            limit = entitlements.get(sub.school).get("max_students")
            if snap and limit and (snap.counts or {}).get("students", 0) >= 0.9 * int(limit):
                alerts.append({"kind": "near_limit", "school": sub.school_id, "name": sub.school.name,
                               "detail": f"{snap.counts.get('students')} / {limit} students"})
            last = sub.school.last_activity_at
            if sub.status in ("TRIAL", "ACTIVE", "GRACE") and (last is None or last < timezone.now() - timedelta(days=14)):
                alerts.append({"kind": "inactive", "school": sub.school_id, "name": sub.school.name,
                               "detail": "No logins for 14+ days"})

        return Response({
            "schools_by_status": by_status,
            "revenue": {"mrr": mrr, "arr": mrr * 12, "this_month": paid_this_month,
                        "renewals_due_30d": len(renewals_30),
                        "renewals_due_30d_value": sum((services.monthly_value(s) for s in renewals_30), Decimal("0"))},
            "trials": {
                "running": len(trials),
                "ending_7d": sum(1 for s in trials if s.trial_ends_on and s.trial_ends_on <= today + timedelta(days=7)),
                "conversion_pct": round(100 * converted / ever_trial, 1) if ever_trial else None,
            },
            "growth": growth,
            "usage": totals,
            "alerts": alerts,
        })


class SchoolViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                    viewsets.GenericViewSet):
    permission_classes = CONSOLE
    serializer_class = SchoolListSerializer
    platform_write_roles = ("SALES",)
    platform_action_roles = {
        "create": ("SALES",), "grant_trial": ("SALES",), "extend_trial": ("SALES",), "end_trial": ("SALES",),
        "change_plan": ("SALES", "FINANCE"), "record_payment": ("FINANCE",), "suspend": ("FINANCE",),
        "reactivate": ("FINANCE",), "cancel": (), "login_as": ("SUPPORT",), "bulk": ("SALES",),
        "disable_member": ("SUPPORT",), "resend_owner_invite": ("SALES", "SUPPORT"),
        "overrides": ("SALES", "FINANCE"), "addons": ("SALES", "FINANCE"),
        "notes": ("SALES", "SUPPORT", "FINANCE"),
    }

    def get_queryset(self):
        p = self.request.query_params
        qs = School.objects.exclude(schema_name="public").select_related("subscription__plan") \
            .prefetch_related("domains").annotate(
                total_paid=Coalesce(Sum("invoices__amount", filter=Q(invoices__status="PAID")), Decimal("0"),
                                    output_field=DecimalField()))
        if v := p.get("q"):
            qs = qs.filter(Q(name__icontains=v) | Q(owner_name__icontains=v) | Q(owner_email__icontains=v) |
                           Q(owner_phone__icontains=v) | Q(city__icontains=v) | Q(domains__domain__icontains=v) |
                           Q(slug__icontains=v))
        if v := p.get("status"):
            qs = qs.filter(subscription__status__in=v.split(","))
        if v := p.get("plan"):
            qs = qs.filter(subscription__plan__code=v)
        if v := p.get("city"):
            qs = qs.filter(city__iexact=v)
        today = timezone.localdate()
        if v := p.get("trial_ending_days"):
            qs = qs.filter(subscription__status="TRIAL", subscription__trial_ends_on__lte=today + timedelta(days=int(v)))
        if v := p.get("inactive_days"):
            qs = qs.filter(Q(last_activity_at__isnull=True) | Q(last_activity_at__lt=timezone.now() - timedelta(days=int(v))))
        ordering = p.get("ordering") or "-created_at"
        allowed = {"name", "-name", "created_at", "-created_at", "last_activity_at", "-last_activity_at",
                   "subscription__trial_ends_on", "subscription__current_period_end", "total_paid", "-total_paid"}
        return qs.order_by(ordering if ordering in allowed else "-created_at").distinct()

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["snapshots"] = getattr(self, "_snapshots", {})
        return ctx

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        near = request.query_params.get("near_limit") == "1"
        if near or request.query_params.get("export") == "csv":
            rows = list(qs)
            self._snapshots = _latest_snapshots([s.id for s in rows])
            if near:
                rows = [s for s in rows if self._near_limit(s)]
            if request.query_params.get("export") == "csv":
                return self._csv(rows)
            return Response(self.get_serializer(rows, many=True).data)
        page = self.paginate_queryset(qs)
        self._snapshots = _latest_snapshots([s.id for s in page])
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def _near_limit(self, school):
        snap = self._snapshots.get(school.id)
        limit = entitlements.get(school).get("max_students")
        return bool(snap and limit and (snap.counts or {}).get("students", 0) >= 0.9 * int(limit))

    def _csv(self, rows):
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="subscribers.csv"'
        w = csv.writer(resp)
        w.writerow(["School", "Subdomain", "Owner", "Email", "Phone", "City", "Plan", "Period", "Status",
                    "Trial ends", "Renews", "Students", "Teachers", "Admins", "WhatsApp", "Last activity", "Joined"])
        for s in rows:
            sub = getattr(s, "subscription", None)
            c = (self._snapshots.get(s.id).counts if self._snapshots.get(s.id) else {}) or {}
            w.writerow([s.name, s.schema_name, s.owner_name, s.owner_email, s.owner_phone, s.city,
                        sub.plan.name if sub else "", sub.period if sub else "", sub.status if sub else "",
                        sub.trial_ends_on if sub else "", sub.current_period_end if sub else "",
                        c.get("students", ""), c.get("teachers", ""), c.get("admins", ""),
                        self._snapshots.get(s.id).whatsapp_sent if self._snapshots.get(s.id) else "",
                        s.last_activity_at or "", s.created_at.date()])
        return resp

    def retrieve(self, request, *args, **kwargs):
        school = self.get_object()
        self._snapshots = _latest_snapshots([school.id])
        data = self.get_serializer(school).data
        data["overrides"] = OverrideSerializer(school.overrides.all(), many=True).data
        data["addons"] = SchoolAddOnSerializer(school.addons.select_related("addon"), many=True).data
        data["entitlements"] = entitlements.get(school)
        data["invoices"] = InvoiceSerializer(school.invoices.all()[:50], many=True).data
        return Response(data)

    def create(self, request):
        s = SchoolCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            school = services.create_school(actor=request.user, **s.validated_data)
        except DjangoValidationError as e:
            drf(e)
        school = self.get_queryset().get(pk=school.pk)
        return Response(self.get_serializer(school).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        school = self.get_object()
        data = dict(request.data)
        try:
            if data.get("slug"):
                services.change_agency_slug(school, data.pop("slug"), actor=request.user, by_platform=True)
            services.rename_agency(school, actor=request.user, by_platform=True, name=data.pop("name", None),
                                   city=data.pop("city", None), owner_phone=data.pop("owner_phone", None))
        except DjangoValidationError as e:
            drf(e)
        owner_fields = {k: v for k, v in data.items() if k in ("owner_name", "owner_email")}
        if owner_fields:
            School.objects.filter(pk=school.pk).update(**owner_fields)
            platform_audit(request.user, "EDIT_OWNER", school, fields=list(owner_fields))
        return self.retrieve(request, *args, **kwargs)

    # ---- subscription actions
    def _sub(self):
        return Subscription.objects.select_related("school", "plan").get(school=self.get_object())

    def _done(self):
        return self.retrieve(self.request)

    @action(detail=True, methods=["post"], url_path="grant-trial")
    def grant_trial(self, request, pk=None):
        services.grant_trial(self._sub(), int(request.data.get("days") or platform_settings.get("trial_days")),
                             request.user)
        return self._done()

    @action(detail=True, methods=["post"], url_path="extend-trial")
    def extend_trial(self, request, pk=None):
        services.extend_trial(self._sub(), int(request.data.get("days") or 7), request.user)
        return self._done()

    @action(detail=True, methods=["post"], url_path="end-trial")
    def end_trial(self, request, pk=None):
        try:
            services.end_trial(self._sub(), request.user)
        except DjangoValidationError as e:
            drf(e)
        return self._done()

    @action(detail=True, methods=["post"], url_path="change-plan")
    def change_plan(self, request, pk=None):
        plan = get_object_or_404(SubscriptionPlan, pk=request.data.get("plan"))
        services.change_plan(self._sub(), plan, request.user, period=request.data.get("period"))
        return self._done()

    @action(detail=True, methods=["post"], url_path="record-payment")
    def record_payment(self, request, pk=None):
        """Manual payment (bank transfer, cash, Raast). Creates and pays an invoice for the next period."""
        sub = self._sub()
        period = request.data.get("period") or sub.period or "MONTHLY"
        invoice = services.open_invoice(sub, period)
        if amount := request.data.get("amount"):
            invoice.amount = Decimal(str(amount))
            invoice.save(update_fields=["amount"])
        services.mark_invoice_paid(invoice, method=request.data.get("method") or "BANK",
                                   gateway_ref=request.data.get("reference", ""), actor=request.user)
        return self._done()

    @action(detail=True, methods=["post"])
    def suspend(self, request, pk=None):
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "A reason is required."})
        services.suspend(self._sub(), request.user, reason)
        return self._done()

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        services.reactivate(self._sub(), request.user, request.data.get("reason", ""))
        return self._done()

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        services.cancel(self._sub(), request.user, request.data.get("reason", ""))
        return self._done()

    # ---- members, usage, activity, notes, modules
    @action(detail=True, methods=["get"])
    def members(self, request, pk=None):
        """Every account with role, status and last login. Students' and parents' accounts are counted,
        not listed, to keep student data private."""
        school = self.get_object()
        rows = LoginDirectory.objects.filter(school=school)
        staff = rows.filter(role__in=["OWNER", "ADMIN", "TEACHER"]).order_by("role", "full_name")
        counts = dict(rows.order_by().values("role").annotate(n=Count("id")).values_list("role", "n"))
        return Response({
            "staff": list(staff.values("email", "full_name", "role", "status", "last_login")),
            "counts": counts,
        })

    @action(detail=True, methods=["post"], url_path="disable-member")
    def disable_member(self, request, pk=None):
        from accounts.models import User

        school = self.get_object()
        email = (request.data.get("email") or "").lower()
        reason = request.data.get("reason", "")
        with schema_context(school.schema_name):
            user = get_object_or_404(User, email=email, role__in=["OWNER", "ADMIN", "TEACHER"])
            user.deactivate()
        LoginDirectory.objects.filter(school=school, email=email).update(status="DISABLED")
        platform_audit(request.user, "DISABLE_MEMBER", school, reason=reason, email=email)
        return Response({"detail": "Login disabled."})

    @action(detail=True, methods=["post"], url_path="resend-owner-invite")
    def resend_owner_invite(self, request, pk=None):
        from accounts.models import User
        from accounts.services import create_invitation

        school = self.get_object()
        with schema_context(school.schema_name):
            owner = User.objects.filter(role="OWNER").first()
            if owner is None or owner.has_usable_password():
                raise ValidationError("The Owner has already accepted.")
            create_invitation(owner)
        platform_audit(request.user, "RESEND_OWNER_INVITE", school)
        return Response({"detail": "Invite sent."})

    @action(detail=True, methods=["get"])
    def usage(self, request, pk=None):
        days = int(request.query_params.get("days") or 90)
        qs = UsageSnapshot.objects.filter(school=self.get_object(),
                                          taken_at__gte=timezone.now() - timedelta(days=days)).order_by("taken_at")
        # One point per day keeps the chart light.
        by_day = {}
        for s in qs:
            by_day[s.taken_at.date()] = s
        return Response(UsageSerializer(list(by_day.values()), many=True).data)

    @action(detail=True, methods=["post"], url_path="snapshot-now")
    def snapshot_now(self, request, pk=None):
        from .tasks import snapshot_school

        return Response(UsageSerializer(snapshot_school(self.get_object())).data)

    @action(detail=True, methods=["get"])
    def activity(self, request, pk=None):
        qs = PlatformAuditLog.objects.filter(school=self.get_object()).select_related("actor")[:200]
        return Response(AuditSerializer(qs, many=True).data)

    @action(detail=True, methods=["get", "post"])
    def notes(self, request, pk=None):
        school = self.get_object()
        if request.method == "POST":
            text = (request.data.get("text") or "").strip()
            if not text:
                raise ValidationError({"text": "Write a note."})
            SchoolNote.objects.create(school=school, author=request.user, text=text)
        return Response(NoteSerializer(school.notes.select_related("author"), many=True).data)

    @action(detail=True, methods=["get", "post", "delete"])
    def overrides(self, request, pk=None):
        """Per-school deal: custom price, discount, higher limits or extra features (incl. module on/off)."""
        school = self.get_object()
        if request.method == "POST":
            s = OverrideSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            s.save(school=school)
            platform_audit(request.user, "SET_DEAL", school, **{k: str(v) for k, v in s.validated_data.items()})
        elif request.method == "DELETE":
            school.overrides.filter(pk=request.query_params.get("id")).delete()
            platform_audit(request.user, "REMOVE_DEAL", school)
        entitlements.invalidate(school.id)
        return Response(OverrideSerializer(school.overrides.all(), many=True).data)

    @action(detail=True, methods=["get", "post", "delete"])
    def addons(self, request, pk=None):
        school = self.get_object()
        if request.method == "POST":
            s = SchoolAddOnSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            s.save(school=school)
            platform_audit(request.user, "ADD_ADDON", school, addon=s.validated_data["addon"].code)
        elif request.method == "DELETE":
            school.addons.filter(pk=request.query_params.get("id")).delete()
        entitlements.invalidate(school.id)
        return Response(SchoolAddOnSerializer(school.addons.select_related("addon"), many=True).data)

    @action(detail=True, methods=["post"], url_path="login-as")
    def login_as(self, request, pk=None):
        """Support: log in as the Owner. Reason required; written to both audit logs."""
        from accounts.models import User
        from core.audit import audit

        reason = (request.data.get("reason") or "").strip()
        if len(reason) < 5:
            raise ValidationError({"reason": "Give a reason (at least 5 characters)."})
        school = self.get_object()
        with schema_context(school.schema_name):
            owner = User.objects.filter(role="OWNER", is_active=True).first()
            if owner is None:
                raise ValidationError("This school has no active Owner.")
            tokens = issue_tokens(owner, school.schema_name, impersonated_by=request.user.email)
            audit(None, "PLATFORM_LOGIN_AS", owner.email, by=request.user.email, reason=reason)
        platform_audit(request.user, "LOGIN_AS", school, reason=reason)
        return Response({**tokens, "school": {"schema": school.schema_name, "name": school.name}})

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """Bulk actions: extend_trial {days}, change_plan {plan}, announce {title, body}."""
        ids = request.data.get("ids") or []
        kind = request.data.get("action")
        subs = Subscription.objects.select_related("school", "plan").filter(school_id__in=ids)
        if kind == "extend_trial":
            for sub in subs:
                services.extend_trial(sub, int(request.data.get("days") or 7), request.user)
        elif kind == "change_plan":
            plan = get_object_or_404(SubscriptionPlan, pk=request.data.get("plan"))
            for sub in subs:
                services.change_plan(sub, plan, request.user)
        elif kind == "announce":
            a = Announcement.objects.create(title=request.data.get("title", ""), body=request.data.get("body", ""),
                                            created_by=request.user)
            a.schools.set([s.school for s in subs])
        else:
            raise ValidationError({"action": "extend_trial, change_plan or announce"})
        return Response({"updated": subs.count()})


class PlanViewSet(viewsets.ModelViewSet):
    """Plans & pricing editor (blueprint 5.5). Price changes are kept in history."""

    pagination_class = None
    serializer_class = PlanSerializer
    permission_classes = CONSOLE
    platform_write_roles = ()

    def get_queryset(self):
        return SubscriptionPlan.objects.prefetch_related("features").annotate(
            schools=Count("subscription", distinct=True))

    def perform_update(self, serializer):
        serializer.save()
        entitlements.invalidate_all()  # apps read features live
        platform_audit(self.request.user, "EDIT_PLAN", None, plan=serializer.instance.code)

    def perform_create(self, serializer):
        serializer.save()
        platform_audit(self.request.user, "CREATE_PLAN", None, plan=serializer.instance.code)

    def destroy(self, request, *args, **kwargs):
        plan = self.get_object()
        if plan.subscription_set.exists():
            plan.is_retired = True
            plan.is_public = False
            plan.save()
            return Response({"detail": "Plan has schools, so it was retired instead of deleted."})
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        qs = PlanPriceHistory.objects.filter(plan=self.get_object()).select_related("changed_by").order_by("-changed_at")
        return Response(PriceHistorySerializer(qs, many=True).data)


class AddOnViewSet(viewsets.ModelViewSet):
    pagination_class = None
    queryset = AddOn.objects.all().order_by("code")
    serializer_class = AddOnSerializer
    permission_classes = CONSOLE
    platform_write_roles = ()

    def perform_update(self, serializer):
        serializer.save()
        entitlements.invalidate_all()


class CouponViewSet(viewsets.ModelViewSet):
    queryset = Coupon.objects.all().order_by("-id")
    serializer_class = CouponSerializer
    permission_classes = CONSOLE
    platform_write_roles = ("SALES", "FINANCE")


class InvoiceViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = CONSOLE
    platform_action_roles = {"mark_paid": ("FINANCE",), "void": ("FINANCE",)}

    def get_queryset(self):
        qs = Invoice.objects.select_related("school", "plan")
        if v := self.request.query_params.get("status"):
            qs = qs.filter(status=v)
        if v := self.request.query_params.get("school"):
            qs = qs.filter(school_id=v)
        return qs

    @action(detail=True, methods=["post"], url_path="mark-paid")
    def mark_paid(self, request, pk=None):
        inv = get_object_or_404(Invoice, pk=pk)
        services.mark_invoice_paid(inv, method=request.data.get("method") or "BANK",
                                   gateway_ref=request.data.get("reference", ""), actor=request.user)
        return Response(InvoiceSerializer(inv).data)

    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        inv = get_object_or_404(Invoice, pk=pk, status__in=["DUE", "FAILED"])
        inv.status = "VOID"
        inv.save(update_fields=["status"])
        platform_audit(request.user, "VOID_INVOICE", inv.school, invoice=inv.pk)
        return Response(InvoiceSerializer(inv).data)


class SettingsView(APIView):
    """Grace, read-only and retention days; invite expiry; maintenance mode and banners (5.6)."""

    permission_classes = CONSOLE
    platform_write_roles = ()

    def get(self, request):
        return Response(platform_settings.get_all())

    def put(self, request):
        from django.conf import settings as dj

        unknown = set(request.data) - set(dj.PLATFORM_DEFAULTS) - {"payment_instructions"}
        if unknown:
            raise ValidationError({"detail": f"Unknown settings: {', '.join(sorted(unknown))}"})
        for k, v in request.data.items():
            PlatformSetting.objects.update_or_create(key=k, defaults={"value": v, "updated_by": request.user})
        platform_settings.invalidate()
        platform_audit(request.user, "EDIT_SETTINGS", None, keys=list(request.data))
        return Response(platform_settings.get_all())


class AuditView(APIView):
    permission_classes = CONSOLE

    def get(self, request):
        qs = PlatformAuditLog.objects.select_related("actor", "school")
        if v := request.query_params.get("action"):
            qs = qs.filter(action=v)
        return Response(AuditSerializer(qs[:300], many=True).data)


class TeamViewSet(viewsets.ModelViewSet):
    """Your team: Super Admin, Sales, Support, Finance. Only Super Admin edits."""

    pagination_class = None
    serializer_class = StaffSerializer
    permission_classes = CONSOLE
    platform_write_roles = ()

    def get_queryset(self):
        from accounts.models import User

        return User.objects.exclude(platform_role="").order_by("email")

    def perform_destroy(self, user):
        user.deactivate()


class AnnouncementViewSet(viewsets.ModelViewSet):
    queryset = Announcement.objects.all().order_by("-created_at")
    serializer_class = AnnouncementSerializer
    permission_classes = CONSOLE
    platform_write_roles = ("SALES", "SUPPORT")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

