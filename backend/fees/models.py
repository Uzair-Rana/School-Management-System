"""School schema: fees and payments (blueprint 7.5).

Parents pay the school directly, into the school's own merchant account.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum

from academics.models import AcademicSession, ClassLevel, Enrollment, Student
from core.storage import receipts_path

User = settings.AUTH_USER_MODEL


class FeeStructure(models.Model):
    """Monthly fee per class for a session."""

    session = models.ForeignKey(AcademicSession, on_delete=models.PROTECT)
    class_level = models.ForeignKey(ClassLevel, on_delete=models.PROTECT)
    monthly_fee = models.DecimalField(max_digits=10, decimal_places=2)
    due_day = models.PositiveSmallIntegerField(default=10)

    class Meta:
        unique_together = [("session", "class_level")]


class FeeConcession(models.Model):
    """Sibling discount or scholarship for one student."""

    class Kind(models.TextChoices):
        SIBLING = "SIBLING"
        SCHOLARSHIP = "SCHOLARSHIP"
        OTHER = "OTHER"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="concessions")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    percent_off = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    amount_off = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    valid_until = models.DateField(null=True, blank=True)


class FeeSettings(models.Model):
    """Singleton: reminder ladder and late-fee rules, all editable by the Admin."""

    remind_days_before = models.PositiveSmallIntegerField(default=3)
    overdue_notice_day = models.PositiveSmallIntegerField(default=3)
    late_fee_day = models.PositiveSmallIntegerField(default=10)
    late_fee_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("500"))
    call_list_day = models.PositiveSmallIntegerField(default=15)
    merchant_raast_iban = models.CharField(max_length=40, blank=True)
    merchant_jazzcash_id = models.CharField(max_length=40, blank=True)
    merchant_easypaisa_id = models.CharField(max_length=40, blank=True)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True, null=True)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class FeeVoucher(models.Model):
    class Status(models.TextChoices):
        UNPAID = "UNPAID"
        PARTIAL = "PARTIAL"
        PAID = "PAID"

    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="vouchers")
    month = models.DateField(help_text="First day of the billed month")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    late_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    due_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UNPAID)
    reminders_sent = models.JSONField(default=list, blank=True)  # before, overdue, late_fee, call_list
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("enrollment", "month")]
        ordering = ["-month"]

    @property
    def total(self):
        return self.amount - self.discount + self.late_fee

    @property
    def paid(self):
        return self.payments.filter(verified=True).aggregate(s=Sum("amount"))["s"] or Decimal("0")

    @property
    def balance(self):
        return self.total - self.paid

    def refresh_status(self):
        paid = self.paid
        if paid >= self.total:
            self.status = self.Status.PAID
        elif paid > 0:
            self.status = self.Status.PARTIAL
        else:
            self.status = self.Status.UNPAID
        self.save(update_fields=["status"])


class FeePayment(models.Model):
    class Method(models.TextChoices):
        JAZZCASH = "JAZZCASH"
        EASYPAISA = "EASYPAISA"
        RAAST = "RAAST"
        CARD = "CARD"
        CASH = "CASH"
        BANK = "BANK"

    voucher = models.ForeignKey(FeeVoucher, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method.choices)
    gateway_ref = models.CharField(max_length=100, blank=True)
    receipt_image = models.FileField(upload_to=receipts_path, blank=True)
    receipt_no = models.CharField(max_length=30, unique=True)
    # Cash and gateway-confirmed payments are verified at once; uploaded receipts wait for the Admin.
    verified = models.BooleanField(default=False)
    rejected = models.BooleanField(default=False)
    verified_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    submitted_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    paid_at = models.DateTimeField()

    class Meta:
        ordering = ["-paid_at"]
