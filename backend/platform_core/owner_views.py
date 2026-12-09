"""Served inside an agency's schema: the agency's own view of itself and its subscription.

Also PublicAgencyView (public schema): the agency's own URL /a/<slug> looks it up.
"""
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import Http404
from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import entitlements, platform_settings
from core.audit import audit, current_school
from core.permissions import HasRole, RequiresFeature, SubscriptionAllows

from . import safepay, services
from .models import Coupon, Invoice, School, Subscription, SubscriptionPlan

log = logging.getLogger(__name__)

BANNERS = {
    "GRACE": "Your subscription payment is overdue. Renew now to avoid read-only mode.",
    "READ_ONLY": "Your agency is in read-only mode. Renew to make changes again.",
    "SUSPENDED": "Your agency's access is suspended. Renew to restore access.",
    "TRIAL": None,
}


def usage_counts():
    from accounts.models import User
    from academics.models import Campus, Student
    from notifications.services import whatsapp_used_this_month

    return {
        "max_students": Student.objects.filter(status="ACTIVE").count(),
        "max_admins": User.objects.filter(role="ADMIN", is_active=True).count(),
        "max_teachers": User.objects.filter(role="TEACHER", is_active=True).count(),
        "max_campuses": Campus.objects.count(),
        "whatsapp_month": whatsapp_used_this_month(),
    }


def plan_cards(current_plan_id=None):
    """Public plans, cheapest first, with everything a plan card shows. Call in the public schema."""
    out = []
    for p in SubscriptionPlan.objects.filter(is_public=True, is_retired=False).prefetch_related("features"):
        fm = {**entitlements.FEATURE_DEFAULTS, **p.feature_map()}
        yearly_saving = (p.monthly_price * 12 - p.yearly_price) if p.yearly_price else Decimal("0")
        out.append({
            "id": p.id, "code": p.code, "name": p.name, "tagline": p.tagline, "color": p.color,
            "is_featured": p.is_featured, "is_current": p.id == current_plan_id,
            "monthly_price": p.monthly_price, "yearly_price": p.yearly_price, "currency": p.currency,
            "yearly_saving": max(yearly_saving, Decimal("0")),
            "features": fm,
        })
    return out


def agency_payload(school, request=None):
    return {
        "id": school.id, "schema": school.schema_name, "name": school.name, "slug": school.slug,
        "url": services.agency_url(school), "city": school.city, "owner_name": school.owner_name,
        "owner_email": school.owner_email, "owner_phone": school.owner_phone,
    }


class PublicAgencyView(APIView):
    """Public: the agency's own login page (app.yourdomain.pk/a/<slug>) shows its name."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, slug):
        with schema_context("public"):
            school = School.objects.filter(slug=slug.lower()).exclude(schema_name="public").first()
            if school is None:
                raise Http404("No agency with this address.")
            status = Subscription.objects.filter(school=school).values_list("status", flat=True).first()
        if status == "CANCELLED":
            raise Http404("No agency with this address.")
        return Response({"name": school.name, "slug": school.slug, "city": school.city,
                         "schema": school.schema_name})


class AgencyView(APIView):
    """GET: anyone in the agency. PATCH: the Owner renames the agency or (plan permitting) changes its URL."""

    permission_classes = [IsAuthenticated, SubscriptionAllows]
    allow_in_read_only = True  # renaming is allowed even when read-only

    def get(self, request):
        return Response(agency_payload(current_school()))

    def patch(self, request):
        if request.user.role != "OWNER":
            raise PermissionDenied("Only the Owner can change the agency's details.")
        school = current_school()
        try:
            if request.data.get("slug") and request.data["slug"] != school.slug:
                entitlements.require_feature(school, "custom_branding")
                school = services.change_agency_slug(school, request.data["slug"], actor=request.user)
            school = services.rename_agency(
                school, actor=request.user, name=request.data.get("name"), city=request.data.get("city"),
                owner_phone=request.data.get("owner_phone"),
            )
        except DjangoPermissionDenied as e:
            raise PermissionDenied(str(e))
        except DjangoValidationError as e:
            raise ValidationError(getattr(e, "message_dict", None) or e.messages)
        audit(request.user, "EDIT_AGENCY", school.name)
        return Response(agency_payload(school))


def _attendance_info():
    from attendance.services import get_settings

    from datetime import timedelta

    from academics.models import Holiday
    from attendance.services import holiday_name

    s = get_settings()
    today = timezone.localdate()
    upcoming = list(Holiday.objects.filter(date__gte=today, date__lte=today + timedelta(days=30))
                    .values("date", "name")[:10])
    return {"method": s.method, "label": s.get_method_display(), "school_starts_at": s.school_starts_at,
            "holiday_today": holiday_name(today), "upcoming_holidays": upcoming,
            "school_ends_at": s.school_ends_at,
            "working_days": s.working_days, "teachers_can_correct": s.teachers_can_correct,
            "updated_at": s.updated_at}


class SchoolInfoView(APIView):
    """Any signed-in user: agency name, status, banner and feature switches (apps read these live)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        school = current_school()
        sub = Subscription.objects.select_related("plan").get(school_id=school.id)
        today = timezone.localdate()
        banner = BANNERS.get(sub.status)
        if sub.status == "TRIAL" and sub.trial_ends_on:
            days = (sub.trial_ends_on - today).days
            banner = f"Free trial: {days} day{'s' if days != 1 else ''} left." if days <= 7 else None
        return Response({
            "schema": school.schema_name, "name": school.name, "city": school.city, "slug": school.slug,
            "url": services.agency_url(school),
            "subscription_status": sub.status, "plan": sub.plan.name, "plan_code": sub.plan.code,
            "banner": banner if request.user.role in ("OWNER", "ADMIN") else None,
            "platform_banner": platform_settings.get("banner") or None,
            "features": entitlements.get(school),
            "catalog": entitlements.FEATURE_CATALOG,
            "attendance": _attendance_info(),
        })


class PlansView(APIView):
    """Plan cards for the Owner and Admin dashboards."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER", "ADMIN")]
    allow_in_read_only = True
    allow_when_suspended = True

    def get(self, request):
        school = current_school()
        with schema_context("public"):
            sub = Subscription.objects.select_related("plan").get(school_id=school.id)
            cards = plan_cards(sub.plan_id)
        return Response({"current": sub.plan.code, "period": sub.period or "MONTHLY", "plans": cards,
                         "catalog": entitlements.FEATURE_CATALOG})


class BillingView(APIView):
    """The Owner's renew page. Works in Read-only and while Suspended."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER")]
    allow_in_read_only = True
    allow_when_suspended = True

    def get(self, request):
        school = current_school()
        with schema_context("public"):
            sub = Subscription.objects.select_related("plan").get(school_id=school.id)
            invoices = list(Invoice.objects.filter(school_id=school.id).values(
                "id", "period", "period_start", "period_end", "amount", "currency", "status", "method", "paid_at")[:24])
            plans = plan_cards(sub.plan_id)
            next_price = services.price_for(sub)
        ent = entitlements.get(school)
        used = usage_counts()
        return Response({
            "subscription": {
                "status": sub.status, "plan": sub.plan.code, "plan_name": sub.plan.name, "period": sub.period,
                "trial_ends_on": sub.trial_ends_on, "current_period_end": sub.current_period_end,
                "next_price": next_price, "currency": sub.plan.currency,
            },
            "limits": {k: {"used": used[k], "limit": ent.get(k)} for k in used},
            "invoices": invoices, "plans": plans, "catalog": entitlements.FEATURE_CATALOG,
            "payment_instructions": platform_settings.get("payment_instructions") or
            "Pay by bank transfer or Raast to the account shown on your invoice, then send the reference to support.",
        })


class CheckoutView(APIView):
    """Choose plan and period; creates the invoice to pay. A gateway webhook (or the console's
    'record payment') marks it paid and activates the plan."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER")]
    allow_in_read_only = True
    allow_when_suspended = True

    def post(self, request):
        school = current_school()
        period = request.data.get("period") or "MONTHLY"
        if period not in ("MONTHLY", "YEARLY"):
            raise ValidationError({"period": "MONTHLY or YEARLY"})
        used = usage_counts()  # measured in this agency's schema, before switching to public
        with schema_context("public"):
            sub = Subscription.objects.select_related("plan", "school").get(school_id=school.id)
            plan_code = request.data.get("plan") or sub.plan.code
            plan = SubscriptionPlan.objects.filter(code=plan_code, is_retired=False).first()
            if plan is None:
                raise ValidationError({"plan": "Unknown plan."})
            coupon = None
            if code := (request.data.get("coupon") or "").strip():
                coupon = Coupon.objects.filter(code__iexact=code).first()
                if coupon is None:
                    raise ValidationError({"coupon": "Unknown coupon."})
            try:
                if plan.id != sub.plan_id:
                    # Downgrades must still fit the new plan's limits.
                    feats = {**entitlements.FEATURE_DEFAULTS, **plan.feature_map()}
                    for k, n in used.items():
                        if feats.get(k) is not None and k != "whatsapp_month" and n > int(feats[k]):
                            label = entitlements.CATALOG[k]["label"].lower()
                            raise ValidationError({"plan": f"You have {n} {label}; {plan.name} allows {feats[k]}."})
                Invoice.objects.filter(school=sub.school, status="DUE").update(status="VOID")
                # The plan switches when this invoice is paid (services.mark_invoice_paid).
                invoice = services.open_invoice(sub, period, coupon, plan)
            except DjangoValidationError as e:
                raise ValidationError(getattr(e, "message_dict", None) or e.messages)
            payment_url, payment_error = None, None
            if safepay.enabled():
                back = settings.FRONTEND_URL.rstrip("/") + "/owner/billing"
                try:
                    payment_url = safepay.start_checkout(invoice, return_url=back + "?payment=done",
                                                         cancel_url=back + "?payment=cancelled")
                except safepay.SafepayError as e:
                    payment_error = "Online payment is unavailable right now; use the instructions below."
                    log.warning("Safepay checkout for invoice %s failed: %s", invoice.id, e)
        return Response({"invoice": {"id": invoice.id, "plan": plan.name, "amount": invoice.amount,
                                     "currency": invoice.currency, "period": invoice.period,
                                     "period_start": invoice.period_start, "period_end": invoice.period_end},
                         "payment_url": payment_url, "payment_error": payment_error})


class AnalyticsView(APIView):
    """Analytics dashboard (plan feature analytics_full): fees by month and attendance by day."""

    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER", "ADMIN"),
                          RequiresFeature("analytics_full")]

    def get(self, request):
        from attendance.models import AttendanceLog
        from fees.models import FeePayment, FeeVoucher

        today = timezone.localdate()
        start = (today.replace(day=1) - timedelta(days=150)).replace(day=1)
        billed = {r["m"].strftime("%Y-%m"): r["s"] for r in FeeVoucher.objects.filter(month__gte=start)
                  .annotate(m=TruncMonth("month")).values("m").annotate(s=Sum("amount")).order_by()}
        collected = {r["m"].strftime("%Y-%m"): r["s"] for r in FeePayment.objects.filter(
            verified=True, voucher__month__gte=start).annotate(m=TruncMonth("voucher__month"))
            .values("m").annotate(s=Sum("amount")).order_by()}
        months, d = [], start
        while d <= today:
            k = d.strftime("%Y-%m")
            months.append({"month": k, "billed": billed.get(k, 0), "collected": collected.get(k, 0)})
            d = (d + timedelta(days=32)).replace(day=1)

        since = today - timedelta(days=29)
        from attendance.services import counted

        att = {r["date"]: r for r in counted(AttendanceLog.objects.filter(date__gte=since)).values("date").annotate(
            total=Count("id"), present=Count("id", filter=Q(status__in=["PRESENT", "LATE", "HALF_DAY"]))).order_by()}
        days = []
        for i in range(30):
            day = since + timedelta(days=i)
            r = att.get(day)
            days.append({"date": day, "marked": r["total"] if r else 0,
                         "percent": round(100 * r["present"] / r["total"], 1) if r and r["total"] else None})
        return Response({"fees_by_month": months, "attendance_by_day": days})
