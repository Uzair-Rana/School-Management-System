"""Create the public tenant, its domains, default plans and add-ons, and the first Super Admin.

    python manage.py bootstrap_platform --email you@example.com --password '...'

Safe to run again: existing rows are left as they are.
"""
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context

from accounts.models import PlatformRole, User
from platform_core.models import AddOn, Domain, PlanFeature, School, SubscriptionPlan

# Starting packages; every price, limit and feature is editable in the console (Plans & pricing).
# Yearly = 12 months less 20%.
_OFF = {"whatsapp_alerts": False, "csv_import": False, "fee_reminders": False, "online_fees": False,
        "analytics_full": False, "audit_log": False, "data_export": False, "custom_branding": False,
        "priority_support": False, "paper_vault": False, "payroll": False, "export_api": False}
PLANS = [
    {
        "code": "basic", "name": "Basic", "tagline": "For small schools getting started",
        "color": "slate", "monthly_price": Decimal("9000"), "yearly_price": Decimal("86400"), "sort_order": 1,
        "features": {**_OFF, "max_students": 150, "max_admins": 1, "max_teachers": 15, "max_campuses": 1,
                     "storage_gb": 2, "whatsapp_month": 500, "biometric_devices": 0},
    },
    {
        "code": "silver", "name": "Silver", "tagline": "WhatsApp alerts and automatic fee reminders",
        "color": "silver", "monthly_price": Decimal("18000"), "yearly_price": Decimal("172800"), "sort_order": 2,
        "features": {**_OFF, "max_students": 400, "max_admins": 2, "max_teachers": 40, "max_campuses": 1,
                     "storage_gb": 5, "whatsapp_month": 2000, "biometric_devices": 1,
                     "whatsapp_alerts": True, "csv_import": True, "fee_reminders": True},
    },
    {
        "code": "gold", "name": "Gold", "tagline": "Online fees, analytics and your own agency URL",
        "color": "gold", "is_featured": True, "monthly_price": Decimal("36000"), "yearly_price": Decimal("345600"),
        "sort_order": 3,
        "features": {**_OFF, "max_students": 1000, "max_admins": 5, "max_teachers": 100, "max_campuses": 2,
                     "storage_gb": 15, "whatsapp_month": 5000, "biometric_devices": 3,
                     "whatsapp_alerts": True, "csv_import": True, "fee_reminders": True, "online_fees": True,
                     "analytics_full": True, "audit_log": True, "data_export": True, "custom_branding": True,
                     "paper_vault": True, "payroll": True},
    },
    {
        "code": "diamond", "name": "Diamond", "tagline": "Unlimited, multi-campus, priority support",
        "color": "diamond", "monthly_price": Decimal("75000"), "yearly_price": Decimal("720000"), "sort_order": 4,
        "features": {key: True for key in _OFF} | {
            "max_students": None, "max_admins": None, "max_teachers": None, "max_campuses": 10,
            "storage_gb": 50, "whatsapp_month": 20000, "biometric_devices": None},
    },
]

ADDONS = [
    {"code": "WA_BUNDLE_5000", "name": "5,000 WhatsApp messages", "price": Decimal("9000"),
     "grants": {"whatsapp_month": 5000}},
    {"code": "STORAGE_10GB", "name": "Extra 10 GB storage", "price": Decimal("2500"), "grants": {"storage_gb": 10}},
    {"code": "EXTRA_CAMPUS", "name": "Extra campus", "price": Decimal("8000"), "grants": {"max_campuses": 1}},
]


class Command(BaseCommand):
    help = "Bootstrap the public tenant, default plans and the first Super Admin."

    def add_arguments(self, parser):
        parser.add_argument("--email")
        parser.add_argument("--password")
        parser.add_argument("--domains", default="",
                            help="Extra comma-separated hostnames for the public schema (e.g. api.example.pk)")

    def handle(self, *args, **opts):
        with schema_context("public"):
            public, created = School.objects.get_or_create(
                schema_name="public",
                defaults={"name": "Platform", "owner_name": "Platform", "owner_email": "platform@localhost"},
            )
            hosts = {"localhost", "127.0.0.1", settings.BASE_DOMAIN, f"app.{settings.BASE_DOMAIN}",
                     f"admin.{settings.BASE_DOMAIN}", f"api.{settings.BASE_DOMAIN}"}
            hosts |= {h.strip() for h in opts["domains"].split(",") if h.strip()}
            for i, host in enumerate(sorted(hosts)):
                Domain.objects.get_or_create(domain=host, defaults={"tenant": public, "is_primary": i == 0})
            self.stdout.write(f"Public tenant {'created' if created else 'exists'}; domains: {', '.join(sorted(hosts))}")

            for spec in PLANS:
                p = {k: v for k, v in spec.items() if k != "features"}
                features = spec["features"]
                plan, made = SubscriptionPlan.objects.get_or_create(code=p["code"], defaults=p)
                if made:
                    for k, v in features.items():
                        PlanFeature.objects.create(plan=plan, key=k, value=v)
                self.stdout.write(f"Plan {plan.name}: {'created' if made else 'exists'}")
            for a in ADDONS:
                AddOn.objects.get_or_create(code=a["code"], defaults=dict(a))

            if opts["email"]:
                email = opts["email"].strip().lower()
                user = User.objects.filter(email=email).first()
                if user is None:
                    User.objects.create_superuser(email=email, password=opts["password"],
                                                  platform_role=PlatformRole.SUPER_ADMIN, full_name="Super Admin")
                    self.stdout.write(self.style.SUCCESS(f"Super Admin {email} created"))
                else:
                    self.stdout.write(f"User {email} exists")
