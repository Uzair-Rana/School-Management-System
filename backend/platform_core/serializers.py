from django.db import transaction
from rest_framework import serializers

from accounts.models import User

from .models import (AddOn, Announcement, Coupon, Invoice, PlanFeature, PlanPriceHistory, PlatformAuditLog, School,
                     SchoolAddOn, SchoolNote, SchoolOverride, Subscription, SubscriptionPlan, UsageSnapshot)


class PlanSerializer(serializers.ModelSerializer):
    features = serializers.DictField(write_only=True, required=False)
    feature_map = serializers.SerializerMethodField()
    schools = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = SubscriptionPlan
        fields = ["id", "name", "code", "monthly_price", "yearly_price", "currency", "is_public", "is_retired",
                  "sort_order", "tagline", "color", "is_featured", "features", "feature_map", "schools"]

    def get_feature_map(self, obj):
        return obj.feature_map()

    @transaction.atomic
    def create(self, validated):
        features = validated.pop("features", {})
        plan = super().create(validated)
        self._save_features(plan, features)
        PlanPriceHistory.objects.create(plan=plan, monthly_price=plan.monthly_price, yearly_price=plan.yearly_price,
                                        changed_by=self.context["request"].user)
        return plan

    @transaction.atomic
    def update(self, plan, validated):
        features = validated.pop("features", None)
        old = (plan.monthly_price, plan.yearly_price)
        plan = super().update(plan, validated)
        if features is not None:
            self._save_features(plan, features)
        if old != (plan.monthly_price, plan.yearly_price):
            PlanPriceHistory.objects.create(plan=plan, monthly_price=plan.monthly_price,
                                            yearly_price=plan.yearly_price, changed_by=self.context["request"].user)
        return plan

    def _save_features(self, plan, features):
        for key, value in features.items():
            PlanFeature.objects.update_or_create(plan=plan, key=key, defaults={"value": value})


class PriceHistorySerializer(serializers.ModelSerializer):
    changed_by = serializers.CharField(source="changed_by.email", default=None)

    class Meta:
        model = PlanPriceHistory
        fields = ["monthly_price", "yearly_price", "changed_by", "changed_at"]


class AddOnSerializer(serializers.ModelSerializer):
    class Meta:
        model = AddOn
        fields = ["id", "code", "name", "price", "grants", "is_active"]


class SchoolAddOnSerializer(serializers.ModelSerializer):
    addon_code = serializers.CharField(source="addon.code", read_only=True)

    class Meta:
        model = SchoolAddOn
        fields = ["id", "addon", "addon_code", "starts_on", "ends_on"]


class CouponSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coupon
        fields = ["id", "code", "percent_off", "amount_off", "valid_from", "valid_until", "max_uses", "times_used"]
        read_only_fields = ["times_used"]


class InvoiceSerializer(serializers.ModelSerializer):
    school_name = serializers.CharField(source="school.name", read_only=True)
    plan_code = serializers.CharField(source="plan.code", read_only=True, default=None)

    class Meta:
        model = Invoice
        fields = ["id", "school", "school_name", "plan_code", "period", "period_start", "period_end", "amount",
                  "currency", "status", "method", "gateway_ref", "created_at", "paid_at"]


class OverrideSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchoolOverride
        fields = ["id", "custom_price", "discount_pct", "extra_features", "ends_on", "created_at"]


class NoteSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="author.email", read_only=True)

    class Meta:
        model = SchoolNote
        fields = ["id", "author", "text", "created_at"]


class AuditSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.email", default=None)
    school_name = serializers.CharField(source="school.name", default=None)

    class Meta:
        model = PlatformAuditLog
        fields = ["id", "actor", "school", "school_name", "action", "reason", "data", "at"]


class UsageSerializer(serializers.ModelSerializer):
    class Meta:
        model = UsageSnapshot
        fields = ["taken_at", "counts", "db_bytes", "storage_bytes", "whatsapp_sent", "api_requests",
                  "active_users", "devices_online"]


class SubscriptionSerializer(serializers.ModelSerializer):
    plan_code = serializers.CharField(source="plan.code")
    plan_name = serializers.CharField(source="plan.name")

    class Meta:
        model = Subscription
        fields = ["status", "plan", "plan_code", "plan_name", "period", "trial_ends_on", "pending_trial_days",
                  "current_period_end", "cancelled_on", "status_changed_at", "suspended_manually"]


class SchoolListSerializer(serializers.ModelSerializer):
    """One row of the subscribers table (blueprint 5.2)."""

    domain = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()
    subscription = SubscriptionSerializer(read_only=True)
    usage = serializers.SerializerMethodField()
    limits = serializers.SerializerMethodField()
    monthly_value = serializers.SerializerMethodField()
    total_paid = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True, default=0)
    days_left = serializers.SerializerMethodField()

    class Meta:
        model = School
        fields = ["id", "name", "slug", "url", "schema_name", "domain", "city", "owner_name", "owner_email",
                  "owner_phone",
                  "subscription", "days_left", "usage", "limits", "monthly_value", "total_paid",
                  "last_activity_at", "created_at"]

    def get_url(self, obj):
        from .services import agency_url

        return agency_url(obj)

    def get_domain(self, obj):
        d = next((d for d in obj.domains.all() if d.is_primary), None)
        return d.domain if d else None

    def get_usage(self, obj):
        snap = self.context.get("snapshots", {}).get(obj.id)
        if not snap:
            return None
        return {"counts": snap.counts, "storage_bytes": sum((snap.storage_bytes or {}).values()),
                "db_bytes": snap.db_bytes, "whatsapp_sent": snap.whatsapp_sent, "taken_at": snap.taken_at}

    def get_limits(self, obj):
        from core import entitlements

        e = entitlements.get(obj)
        return {k: e.get(k) for k in ("max_students", "max_admins", "max_teachers", "max_campuses", "storage_gb",
                                      "whatsapp_month")}

    def get_monthly_value(self, obj):
        from .services import monthly_value

        return monthly_value(obj.subscription) if hasattr(obj, "subscription") else 0

    def get_days_left(self, obj):
        from django.utils import timezone

        sub = getattr(obj, "subscription", None)
        if not sub:
            return None
        ref = sub.trial_ends_on if sub.status == "TRIAL" else sub.current_period_end
        return (ref - timezone.localdate()).days if ref else None


class SchoolCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    subdomain = serializers.CharField(max_length=42, required=False, allow_blank=True,
                                      help_text="Agency URL name; generated from the name when empty")
    city = serializers.CharField(max_length=80, required=False, allow_blank=True)
    owner_name = serializers.CharField(max_length=150)
    owner_email = serializers.EmailField()
    owner_phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    plan = serializers.PrimaryKeyRelatedField(queryset=SubscriptionPlan.objects.filter(is_retired=False))
    period = serializers.ChoiceField(choices=["MONTHLY", "YEARLY"], default="MONTHLY")
    trial_days = serializers.IntegerField(min_value=0, max_value=365, required=False, allow_null=True)


class StaffSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, min_length=10)

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "platform_role", "is_active", "last_login", "password"]
        read_only_fields = ["last_login"]

    def create(self, validated):
        password = validated.pop("password", None)
        return User.objects.create_user(password=password, **validated)

    def update(self, user, validated):
        password = validated.pop("password", None)
        user = super().update(user, validated)
        if password:
            user.set_password(password)
            user.token_version += 1
            user.save()
        return user


class AnnouncementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Announcement
        fields = ["id", "title", "body", "schools", "created_at"]
