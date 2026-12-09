"""Platform operations: adding Owners, trials, payments and the subscription lifecycle.

Status rules (blueprint 4.2; day counts come from platform settings):

    Invited   --Owner accepts-->            Trial (or Active if already paid)
    Trial     --pays-->                     Active
    Trial     --trial ends unpaid-->        Read-only
    Active    --period ends unpaid-->       Grace       (overdue 1..grace_days)
    Grace     --day grace_days+1-->         Read-only   (until read_only_until_day)
    Read-only --day read_only_until_day+1-> Suspended
    any       --pays-->                     Active
    Cancelled --retention_days-->           ready for export and deletion
"""
import re
from datetime import timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django_tenants.utils import schema_context

from core import entitlements, platform_settings
from core.audit import platform_audit

from .models import Domain, Invoice, School, Subscription, SubscriptionPlan

S = Subscription.Status
RESERVED_SUBDOMAINS = {"www", "app", "admin", "api", "public", "static", "media", "mail"}


def _set_status(sub, status, actor=None, reason=""):
    if sub.status == status:
        return
    old = sub.status
    sub.status = status
    sub.status_changed_at = timezone.now()
    sub.save()
    entitlements.invalidate(sub.school_id)
    platform_audit(actor, f"STATUS_{status}", sub.school, reason=reason, previous=old)


def slugify_name(name):
    """'Al-Huda Academy, Lahore' -> 'al-huda-academy-lahore' (a valid agency URL name)."""
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:42].strip("-")
    if not s or not s[0].isalpha():
        s = ("a-" + s)[:42].strip("-")
    return s


def validate_subdomain(sub, exclude_school=None):
    sub = (sub or "").strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,40}[a-z0-9]", sub) or sub in RESERVED_SUBDOMAINS:
        raise ValidationError({"subdomain": "Use 3-42 letters, digits or hyphens, starting with a letter."})
    taken = Domain.objects.filter(domain=f"{sub}.{settings.BASE_DOMAIN}")
    slug_taken = School.objects.filter(slug=sub)
    if exclude_school is not None:
        taken = taken.exclude(tenant=exclude_school)
        slug_taken = slug_taken.exclude(pk=exclude_school.pk)
    if taken.exists() or slug_taken.exists():
        raise ValidationError({"subdomain": "This URL name is already used by another agency."})
    return sub


def agency_url(school):
    return f"{settings.FRONTEND_URL}/a/{school.slug}" if school.slug else None


def rename_agency(school, *, actor, name=None, city=None, owner_phone=None, by_platform=False):
    """The Owner (or the console) changes the agency's details. Everyone sees the new name at once."""
    changes = {}
    with schema_context("public"):
        school = School.objects.get(pk=school.pk)
        if name is not None:
            name = name.strip()
            if len(name) < 3:
                raise ValidationError({"name": "The agency name needs at least 3 characters."})
            if name != school.name:
                changes["name"] = [school.name, name]
                school.name = name
        if city is not None and city != school.city:
            changes["city"] = [school.city, city]
            school.city = city
        if owner_phone is not None and owner_phone != school.owner_phone:
            changes["owner_phone"] = [school.owner_phone, owner_phone]
            school.owner_phone = owner_phone
        if changes:
            school.save(update_fields=list(changes))
            platform_audit(actor if by_platform else None, "RENAME_AGENCY" if "name" in changes else "EDIT_AGENCY",
                           school, by=getattr(actor, "email", ""), changes=changes)
    return school


def change_agency_slug(school, slug, *, actor, by_platform=False):
    """New unique URL name: updates /a/<slug> and the <slug>.BASE_DOMAIN domain."""
    with schema_context("public"):
        school = School.objects.get(pk=school.pk)
        slug = validate_subdomain(slug, exclude_school=school)
        if slug == school.slug:
            return school
        old = school.slug
        school.slug = slug
        school.save(update_fields=["slug"])
        primary = Domain.objects.filter(tenant=school, is_primary=True).first()
        if primary:
            primary.domain = f"{slug}.{settings.BASE_DOMAIN}"
            primary.save(update_fields=["domain"])
        else:
            Domain.objects.create(domain=f"{slug}.{settings.BASE_DOMAIN}", tenant=school, is_primary=True)
        platform_audit(actor if by_platform else None, "CHANGE_AGENCY_URL", school,
                       by=getattr(actor, "email", ""), previous=old, slug=slug)
    return school


def create_school(*, actor, name, owner_name, subdomain="", owner_email, owner_phone="", city="",
                  plan: SubscriptionPlan, trial_days=None, period="MONTHLY"):
    """Add an Owner: creates the school schema, its domain, the subscription and the Owner invite."""
    from accounts.models import Role
    from accounts.services import invite_user

    sub = validate_subdomain(subdomain or slugify_name(name))
    schema_name = "s_" + sub.replace("-", "_")
    if School.objects.filter(schema_name=schema_name).exists():
        raise ValidationError({"subdomain": "This URL name is already used by another agency."})
    if trial_days is None:
        trial_days = int(platform_settings.get("trial_days") or 30)

    with schema_context("public"):
        school = School(
            schema_name=schema_name, slug=sub, name=name, city=city, owner_name=owner_name,
            owner_email=owner_email.strip().lower(), owner_phone=owner_phone,
            added_by=actor if getattr(actor, "pk", None) else None,
        )
        school.save()  # creates and migrates the schema
        Domain.objects.create(domain=f"{sub}.{settings.BASE_DOMAIN}", tenant=school, is_primary=True)
        Subscription.objects.create(
            school=school, plan=plan, status=S.INVITED, period=period,
            pending_trial_days=trial_days or None,
            trial_granted_by=actor if trial_days and getattr(actor, "pk", None) else None,
        )

    with schema_context(schema_name):
        from academics.models import Campus

        Campus.objects.get_or_create(name="Main Campus")
        invite_user(None, email=owner_email, role=Role.OWNER, full_name=owner_name, phone=owner_phone, system=True)

    platform_audit(actor, "CREATE_OWNER", school, owner=owner_email, plan=plan.code, trial_days=trial_days)
    return school


def owner_accepted(school):
    """Invited -> Trial (or Active if a payment was already recorded)."""
    with schema_context("public"):
        sub = Subscription.objects.get(school_id=school.id)
        if sub.status != S.INVITED:
            return
        today = timezone.localdate()
        if sub.current_period_end and sub.current_period_end >= today:
            _set_status(sub, S.ACTIVE, reason="Owner accepted, already paid")
        elif sub.pending_trial_days:
            sub.trial_ends_on = today + timedelta(days=sub.pending_trial_days)
            sub.pending_trial_days = None
            sub.save()
            _set_status(sub, S.TRIAL, reason="Owner accepted")
        else:
            _set_status(sub, S.READ_ONLY, reason="Owner accepted, no trial and unpaid")


# ---------------------------------------------------------------- trials

def grant_trial(sub, days, actor):
    today = timezone.localdate()
    if sub.status == S.INVITED:
        sub.pending_trial_days = days
        sub.trial_granted_by = actor
        sub.save()
    else:
        sub.trial_ends_on = today + timedelta(days=days)
        sub.trial_granted_by = actor
        sub.save()
        _set_status(sub, S.TRIAL, actor, reason=f"Trial granted: {days} days")
    platform_audit(actor, "GRANT_TRIAL", sub.school, days=days)


def extend_trial(sub, days, actor):
    if sub.status != S.TRIAL or not sub.trial_ends_on:
        return grant_trial(sub, days, actor)
    sub.trial_ends_on = sub.trial_ends_on + timedelta(days=days)
    sub.save()
    entitlements.invalidate(sub.school_id)
    platform_audit(actor, "EXTEND_TRIAL", sub.school, days=days, ends=sub.trial_ends_on.isoformat())


def end_trial(sub, actor):
    if sub.status != S.TRIAL:
        raise ValidationError("This school is not in trial.")
    sub.trial_ends_on = timezone.localdate() - timedelta(days=1)
    sub.save()
    platform_audit(actor, "END_TRIAL", sub.school)
    sweep_one(sub)


# ---------------------------------------------------------------- billing

def price_for(sub, period=None, plan=None):
    """Price of the next period after any active per-school deal."""
    period = period or sub.period or "MONTHLY"
    plan = plan or sub.plan
    price = plan.yearly_price if period == "YEARLY" else plan.monthly_price
    today = timezone.localdate()
    deal = sub.school.overrides.filter(ends_on__isnull=True).first() or \
        sub.school.overrides.filter(ends_on__gte=today).first()
    if deal:
        if deal.custom_price is not None:
            price = deal.custom_price
        if deal.discount_pct:
            price = price * (Decimal("100") - deal.discount_pct) / Decimal("100")
    return price.quantize(Decimal("0.01"))


def monthly_value(sub):
    if sub.status not in (S.ACTIVE, S.GRACE):
        return Decimal("0")
    price = price_for(sub)
    return (price / 12 if sub.period == "YEARLY" else price).quantize(Decimal("0.01"))


def apply_coupon(amount, coupon):
    if coupon is None:
        return amount
    today = timezone.localdate()
    if (coupon.valid_until and coupon.valid_until < today) or (coupon.valid_from and coupon.valid_from > today):
        raise ValidationError({"coupon": "This coupon has expired."})
    if coupon.max_uses is not None and coupon.times_used >= coupon.max_uses:
        raise ValidationError({"coupon": "This coupon has been used up."})
    if coupon.percent_off:
        amount = amount * (Decimal("100") - coupon.percent_off) / Decimal("100")
    if coupon.amount_off:
        amount = amount - coupon.amount_off
    return max(amount, Decimal("0")).quantize(Decimal("0.01"))


def open_invoice(sub, period=None, coupon=None, plan=None):
    """Create (or reuse) the DUE invoice for the next period, for ``plan`` (default: current plan)."""
    period = period or sub.period or "MONTHLY"
    plan = plan or sub.plan
    existing = Invoice.objects.filter(school=sub.school, status=Invoice.Status.DUE, period=period,
                                      plan=plan, coupon=coupon).first()
    if existing:
        return existing
    today = timezone.localdate()
    start = max(today, (sub.current_period_end + timedelta(days=1)) if sub.current_period_end else today)
    end = start + (relativedelta(years=1) if period == "YEARLY" else relativedelta(months=1)) - timedelta(days=1)
    amount = apply_coupon(price_for(sub, period, plan), coupon)
    return Invoice.objects.create(
        school=sub.school, plan=plan, period=period, period_start=start, period_end=end,
        amount=amount, currency=sub.plan.currency, coupon=coupon,
    )


@transaction.atomic
def mark_invoice_paid(invoice, *, method, gateway_ref="", actor=None):
    """Webhook or manual payment: activate the plan for the invoice's period."""
    if invoice.status == Invoice.Status.PAID:
        return invoice
    invoice.status = Invoice.Status.PAID
    invoice.method = method
    invoice.gateway_ref = gateway_ref
    invoice.paid_at = timezone.now()
    invoice.recorded_by = actor if getattr(actor, "pk", None) else None
    invoice.save()
    if invoice.coupon_id:
        invoice.coupon.times_used += 1
        invoice.coupon.save(update_fields=["times_used"])

    sub = Subscription.objects.select_for_update().get(school=invoice.school)
    if invoice.plan_id and invoice.plan_id != sub.plan_id:
        sub.plan_id = invoice.plan_id
        entitlements.invalidate(sub.school_id)
    sub.period = invoice.period
    sub.current_period_end = max(invoice.period_end, sub.current_period_end or invoice.period_end)
    sub.suspended_manually = False
    sub.save()
    if sub.status not in (S.INVITED, S.CANCELLED):
        _set_status(sub, S.ACTIVE, actor, reason=f"Payment {invoice.amount} via {method}")
    platform_audit(actor, "PAYMENT", invoice.school, invoice=invoice.pk, amount=str(invoice.amount), method=method)
    return invoice


def change_plan(sub, plan, actor, period=None):
    old = sub.plan.code
    sub.plan = plan
    if period:
        sub.period = period
    sub.save()
    entitlements.invalidate(sub.school_id)
    platform_audit(actor, "CHANGE_PLAN", sub.school, previous=old, plan=plan.code)


def suspend(sub, actor, reason):
    sub.suspended_manually = True
    sub.save()
    _set_status(sub, S.SUSPENDED, actor, reason=reason)


def reactivate(sub, actor, reason=""):
    sub.suspended_manually = False
    sub.save()
    today = timezone.localdate()
    if sub.current_period_end and sub.current_period_end >= today:
        _set_status(sub, S.ACTIVE, actor, reason=reason or "Reactivated")
    elif sub.trial_ends_on and sub.trial_ends_on >= today:
        _set_status(sub, S.TRIAL, actor, reason=reason or "Reactivated")
    else:
        # Reactivated without payment: start the grace window from today (overdue day 1).
        sub.current_period_end = today - timedelta(days=1)
        sub.save()
        _set_status(sub, S.GRACE, actor, reason=reason or "Reactivated without payment")


def cancel(sub, actor, reason=""):
    sub.cancelled_on = timezone.localdate()
    sub.save()
    _set_status(sub, S.CANCELLED, actor, reason=reason)


# ---------------------------------------------------------------- daily sweep

def target_status(sub, today=None):
    today = today or timezone.localdate()
    if sub.status in (S.INVITED, S.CANCELLED) or sub.suspended_manually:
        return sub.status
    grace_days = int(platform_settings.get("grace_days"))
    read_only_until = int(platform_settings.get("read_only_until_day"))

    paid_until = sub.current_period_end
    if paid_until and paid_until >= today:
        return S.ACTIVE
    if sub.status == S.TRIAL and sub.trial_ends_on and sub.trial_ends_on >= today:
        return S.TRIAL

    # Overdue: counted from the end of the paid period, or from the end of the trial.
    if paid_until:
        overdue = (today - paid_until).days
        if overdue <= grace_days:
            return S.GRACE
    else:
        ref = sub.trial_ends_on or today
        overdue = (today - ref).days
        if overdue <= 0:
            return sub.status
        # Trial ends unpaid -> Read-only directly (no grace).
    if overdue <= read_only_until:
        return S.READ_ONLY
    return S.SUSPENDED


def sweep_one(sub, today=None):
    status = target_status(sub, today)
    if status != sub.status:
        _set_status(sub, status, reason="Automatic (billing dates)")
    return status


def sweep_all(today=None):
    changed = 0
    for sub in Subscription.objects.select_related("school", "plan").exclude(status__in=[S.INVITED]):
        before = sub.status
        if sweep_one(sub, today) != before:
            changed += 1
    return changed


def schools_due_for_purge(today=None):
    today = today or timezone.localdate()
    days = int(platform_settings.get("retention_days"))
    return School.objects.filter(
        subscription__status=S.CANCELLED, subscription__cancelled_on__lte=today - timedelta(days=days)
    )
