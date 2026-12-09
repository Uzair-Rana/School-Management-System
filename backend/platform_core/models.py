"""Public schema: platform-wide data (blueprint section 11.1).

Deviation from the blueprint: platform staff are rows of ``accounts.User`` in the
public schema (``platform_role`` set) instead of a separate ``PlatformStaff``
model, because Django allows one AUTH_USER_MODEL. Each school schema has its
own copy of the same user table.
"""
from django.conf import settings
from django.db import models
from django_tenants.models import DomainMixin, TenantMixin

Staff = settings.AUTH_USER_MODEL


class SubscriptionPlan(models.Model):
    name = models.CharField(max_length=50, unique=True)
    code = models.SlugField(max_length=30, unique=True)
    monthly_price = models.DecimalField(max_digits=10, decimal_places=2)
    yearly_price = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="PKR")
    is_public = models.BooleanField(default=True)
    is_retired = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    # Shown on the plan cards Owners see.
    tagline = models.CharField(max_length=120, blank=True)
    color = models.CharField(max_length=20, default="indigo", help_text="Card accent: slate, silver, gold, diamond, indigo, emerald, rose")
    is_featured = models.BooleanField(default=False, help_text="Shows a 'Most popular' ribbon")

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.name

    def feature_map(self):
        return {f.key: f.value for f in self.features.all()}


class PlanFeature(models.Model):
    """Limits and on/off switches per plan, e.g. max_students=250, paper_vault=false."""

    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.CASCADE, related_name="features")
    key = models.CharField(max_length=50)
    value = models.JSONField(null=True, blank=True)  # null = unlimited

    class Meta:
        unique_together = [("plan", "key")]


class PlanPriceHistory(models.Model):
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.CASCADE, related_name="price_history")
    monthly_price = models.DecimalField(max_digits=10, decimal_places=2)
    yearly_price = models.DecimalField(max_digits=10, decimal_places=2)
    changed_by = models.ForeignKey(Staff, null=True, on_delete=models.SET_NULL)
    changed_at = models.DateTimeField(auto_now_add=True)


class School(TenantMixin):
    """An agency: one per Owner; owns a PostgreSQL schema.

    ``name`` is set by the Owner and shown everywhere, including the console.
    ``slug`` is the agency's unique URL name: app.yourdomain.pk/a/<slug> and <slug>.yourdomain.pk.
    """

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=42, unique=True, null=True, blank=True)
    city = models.CharField(max_length=80, blank=True)
    owner_name = models.CharField(max_length=150)
    owner_email = models.EmailField()
    owner_phone = models.CharField(max_length=20, blank=True)
    added_by = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(null=True, blank=True)
    # Wrapped (encrypted) per-school data key for the paper vault.
    vault_key_wrapped = models.TextField(blank=True)

    auto_create_schema = True

    def __str__(self):
        return self.name


class Domain(DomainMixin):
    """greenfield.yourdomain.pk"""


class Subscription(models.Model):
    class Status(models.TextChoices):
        INVITED = "INVITED"
        TRIAL = "TRIAL"
        ACTIVE = "ACTIVE"
        GRACE = "GRACE"
        READ_ONLY = "READ_ONLY"
        SUSPENDED = "SUSPENDED"
        CANCELLED = "CANCELLED"

    class Period(models.TextChoices):
        MONTHLY = "MONTHLY"
        YEARLY = "YEARLY"

    school = models.OneToOneField(School, on_delete=models.CASCADE, related_name="subscription")
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.INVITED)
    period = models.CharField(max_length=10, choices=Period.choices, blank=True)
    trial_ends_on = models.DateField(null=True, blank=True)
    trial_granted_by = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    current_period_end = models.DateField(null=True, blank=True)
    # Trial length granted when the Owner is added; the trial starts when the Owner accepts.
    pending_trial_days = models.PositiveIntegerField(null=True, blank=True)
    cancelled_on = models.DateField(null=True, blank=True)
    status_changed_at = models.DateTimeField(auto_now_add=True)
    suspended_manually = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.school} · {self.status}"


class SchoolOverride(models.Model):
    """Custom deal for one school: price, discount, higher limits or extra features."""

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="overrides")
    custom_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    discount_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    extra_features = models.JSONField(default=dict, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class AddOn(models.Model):
    code = models.CharField(max_length=40, unique=True)  # WA_BUNDLE_5000, STORAGE_10GB
    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    grants = models.JSONField(default=dict)  # {"whatsapp_month": 5000}
    is_active = models.BooleanField(default=True)


class SchoolAddOn(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="addons")
    addon = models.ForeignKey(AddOn, on_delete=models.PROTECT)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)


class Coupon(models.Model):
    code = models.CharField(max_length=30, unique=True)
    percent_off = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    amount_off = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    times_used = models.PositiveIntegerField(default=0)


class Invoice(models.Model):
    class Status(models.TextChoices):
        DUE = "DUE"
        PAID = "PAID"
        FAILED = "FAILED"
        VOID = "VOID"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="invoices")
    # Plan this invoice pays for; applied to the subscription only once paid.
    plan = models.ForeignKey(SubscriptionPlan, null=True, blank=True, on_delete=models.PROTECT)
    period = models.CharField(max_length=10, choices=Subscription.Period.choices, default="MONTHLY")
    period_start = models.DateField()
    period_end = models.DateField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="PKR")
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.DUE)
    method = models.CharField(max_length=20, blank=True)
    gateway_ref = models.CharField(max_length=100, blank=True)
    # Safepay tracker created at checkout; the webhook finds the invoice by it.
    gateway_tracker = models.CharField(max_length=100, blank=True, db_index=True)
    coupon = models.ForeignKey(Coupon, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class LoginDirectory(models.Model):
    """email -> school, for the single login page."""

    class Status(models.TextChoices):
        INVITED = "INVITED"
        ACTIVE = "ACTIVE"
        DISABLED = "DISABLED"

    email = models.EmailField(db_index=True)
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="directory")
    full_name = models.CharField(max_length=150, blank=True)
    role = models.CharField(max_length=20)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.INVITED)
    last_login = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("email", "school")]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)


class UsageSnapshot(models.Model):
    """Hourly, per school."""

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="usage")
    taken_at = models.DateTimeField(db_index=True)
    counts = models.JSONField(default=dict)  # {"students": 640, "teachers": 42, ...}
    db_bytes = models.BigIntegerField(default=0)
    storage_bytes = models.JSONField(default=dict)
    whatsapp_sent = models.PositiveIntegerField(default=0)
    api_requests = models.PositiveIntegerField(default=0)
    active_users = models.PositiveIntegerField(default=0)
    devices_online = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-taken_at"]


class PlatformSetting(models.Model):
    """Trial days, grace days, retention, maintenance... (overrides settings.PLATFORM_DEFAULTS)."""

    key = models.CharField(max_length=60, unique=True)
    value = models.JSONField()
    updated_by = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class SchoolNote(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name="+")
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Announcement(models.Model):
    title = models.CharField(max_length=150)
    body = models.TextField()
    schools = models.ManyToManyField(School, blank=True, help_text="Empty = all Owners")
    created_by = models.ForeignKey(Staff, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class PlatformAuditLog(models.Model):
    actor = models.ForeignKey(Staff, null=True, on_delete=models.SET_NULL, related_name="+")
    school = models.ForeignKey(School, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=50)  # CREATE_OWNER, GRANT_TRIAL, SUSPEND, LOGIN_AS ...
    reason = models.TextField(blank=True)
    data = models.JSONField(default=dict, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at"]
