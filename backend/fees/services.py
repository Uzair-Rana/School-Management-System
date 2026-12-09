import secrets
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from academics.models import Enrollment, Guardianship
from academics.services import current_session
from core.audit import audit

from .models import FeeConcession, FeePayment, FeeSettings, FeeStructure, FeeVoucher


def first_of_month(d):
    return d.replace(day=1)


def concession_amount(student, base, on_date):
    total = Decimal("0")
    for c in FeeConcession.objects.filter(student=student).filter(Q(valid_until__isnull=True) |
                                                                  Q(valid_until__gte=on_date)):
        total += (base * c.percent_off / Decimal("100")) + c.amount_off
    return min(total, base).quantize(Decimal("0.01"))


@transaction.atomic
def generate_vouchers(admin, month: date):
    """One voucher per active enrollment in the current session for ``month``. Safe to re-run."""
    month = first_of_month(month)
    session = current_session()
    structures = {s.class_level_id: s for s in FeeStructure.objects.filter(session=session)}
    created, skipped_no_structure = 0, 0
    for e in Enrollment.objects.filter(session=session, status="ACTIVE").select_related("student", "section"):
        st = structures.get(e.section.class_level_id)
        if st is None:
            skipped_no_structure += 1
            continue
        due_day = min(st.due_day, 28)
        _, was_created = FeeVoucher.objects.get_or_create(
            enrollment=e, month=month,
            defaults={
                "amount": st.monthly_fee,
                "discount": concession_amount(e.student, st.monthly_fee, month),
                "due_date": month.replace(day=due_day),
            },
        )
        created += was_created
    audit(admin, "GENERATE_VOUCHERS", month.isoformat(), created=created)
    return {"created": created, "skipped_no_fee_structure": skipped_no_structure}


def _receipt_no():
    return f"R-{timezone.localdate():%Y%m}-{secrets.token_hex(3).upper()}"


def send_receipt(payment):
    from notifications.services import notify

    v = payment.voucher
    student = v.enrollment.student
    for g in Guardianship.objects.filter(student=student, receives_alerts=True).select_related("guardian"):
        notify("fee_receipt", {
            "student": student.full_name, "amount": f"{payment.amount:,.0f}", "month": v.month.strftime("%b %Y"),
            "receipt_no": payment.receipt_no, "balance": f"{v.balance:,.0f}",
        }, user=g.guardian)


@transaction.atomic
def collect(admin, voucher, *, amount, method="CASH", gateway_ref=""):
    """Cash counter (or a confirmed bank / gateway payment entered by the Admin)."""
    amount = Decimal(str(amount))
    if amount <= 0:
        raise ValidationError({"amount": "Enter an amount above zero."})
    if amount > voucher.balance:
        raise ValidationError({"amount": f"The balance is only Rs {voucher.balance}."})
    p = FeePayment.objects.create(
        voucher=voucher, amount=amount, method=method, gateway_ref=gateway_ref, receipt_no=_receipt_no(),
        verified=True, verified_by=admin, submitted_by=admin, paid_at=timezone.now(),
    )
    voucher.refresh_status()
    audit(admin, "COLLECT_FEE", voucher.enrollment.student.admission_no, amount=str(amount), method=method)
    transaction.on_commit(lambda: send_receipt(p))
    return p


def parent_can_pay(user, voucher):
    if user.role == "PARENT":
        return Guardianship.objects.filter(guardian=user, student=voucher.enrollment.student).exists()
    if user.role == "STUDENT":
        return voucher.enrollment.student.user_id == user.id
    return False


@transaction.atomic
def submit_receipt(user, voucher, *, amount, method, gateway_ref="", receipt_image=None):
    """Parent pays by Raast / JazzCash / Easypaisa / bank and uploads proof; the Admin verifies."""
    if not parent_can_pay(user, voucher):
        raise PermissionDenied("You can only pay your own children's fees.")
    amount = Decimal(str(amount))
    if amount <= 0 or amount > voucher.balance:
        raise ValidationError({"amount": f"Enter an amount between 1 and {voucher.balance}."})
    if method == "CASH":
        raise ValidationError({"method": "Cash is paid at the school counter."})
    if not (gateway_ref or receipt_image):
        raise ValidationError({"gateway_ref": "Enter the transaction ID or upload the receipt."})
    p = FeePayment.objects.create(
        voucher=voucher, amount=amount, method=method, gateway_ref=gateway_ref, receipt_image=receipt_image or "",
        receipt_no=_receipt_no(), verified=False, submitted_by=user, paid_at=timezone.now(),
    )
    audit(user, "SUBMIT_FEE_RECEIPT", voucher.enrollment.student.admission_no, amount=str(amount), method=method)
    return p


@transaction.atomic
def verify_payment(admin, payment, approve):
    if payment.verified or payment.rejected:
        raise ValidationError("This payment has already been reviewed.")
    if approve:
        if payment.amount > payment.voucher.balance:
            raise ValidationError({"amount": "This payment is more than the remaining balance."})
        payment.verified = True
    else:
        payment.rejected = True
    payment.verified_by = admin
    payment.save(update_fields=["verified", "rejected", "verified_by"])
    payment.voucher.refresh_status()
    audit(admin, "VERIFY_FEE" if approve else "REJECT_FEE", payment.receipt_no)
    if approve:
        transaction.on_commit(lambda: send_receipt(payment))
    return payment


def run_reminder_ladder(today=None):
    """3 days before due, overdue notice on +3, late fee on +10, call list on +15 (all editable)."""
    from notifications.services import notify

    today = today or timezone.localdate()
    cfg = FeeSettings.get()
    stats = {"before": 0, "overdue": 0, "late_fee": 0, "call_list": 0}
    vouchers = FeeVoucher.objects.filter(status__in=["UNPAID", "PARTIAL"]).select_related("enrollment__student")
    for v in vouchers:
        sent = list(v.reminders_sent or [])
        student = v.enrollment.student
        guardians = [g.guardian for g in Guardianship.objects.filter(student=student, receives_alerts=True)
                     .select_related("guardian")]
        payload = {"student": student.full_name, "month": v.month.strftime("%b %Y"), "due_date": v.due_date.strftime("%d %b"),
                   "amount": f"{v.balance:,.0f}", "late_fee": f"{v.late_fee:,.0f}"}
        step = None
        if "before" not in sent and v.due_date - timedelta(days=cfg.remind_days_before) <= today < v.due_date:
            step, template = "before", "fee_due"
        elif "overdue" not in sent and today >= v.due_date + timedelta(days=cfg.overdue_notice_day) and \
                today < v.due_date + timedelta(days=cfg.late_fee_day):
            step, template = "overdue", "fee_overdue"
        elif "late_fee" not in sent and today >= v.due_date + timedelta(days=cfg.late_fee_day):
            v.late_fee = cfg.late_fee_amount
            payload["late_fee"] = f"{v.late_fee:,.0f}"
            payload["amount"] = f"{v.balance:,.0f}"  # balance now includes the late fee
            step, template = "late_fee", "fee_overdue"
        elif "call_list" not in sent and today >= v.due_date + timedelta(days=cfg.call_list_day):
            step, template = "call_list", None
        if step is None:
            continue
        if template:
            for g in guardians:
                notify(template, payload, user=g)
        sent.append(step)
        v.reminders_sent = sent
        v.save(update_fields=["reminders_sent", "late_fee"])
        stats[step] += 1
    return stats


def summary(month=None):
    qs = FeeVoucher.objects.all()
    if month:
        qs = qs.filter(month=first_of_month(month))
    billed = Decimal("0")
    for v in qs.only("amount", "discount", "late_fee"):
        billed += v.total
    collected = FeePayment.objects.filter(voucher__in=qs, verified=True).aggregate(s=Sum("amount"))["s"] or Decimal("0")
    today = timezone.localdate()
    return {
        "month": month.isoformat() if month else None,
        "vouchers": qs.count(),
        "billed": billed, "collected": collected, "pending": billed - collected,
        "paid": qs.filter(status="PAID").count(), "partial": qs.filter(status="PARTIAL").count(),
        "unpaid": qs.filter(status="UNPAID").count(),
        "defaulters": qs.filter(status__in=["UNPAID", "PARTIAL"], due_date__lt=today).count(),
        "awaiting_verification": FeePayment.objects.filter(verified=False, rejected=False).count(),
    }
