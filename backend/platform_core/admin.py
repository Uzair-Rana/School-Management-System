from django.contrib import admin

from . import models

for m in (models.SubscriptionPlan, models.PlanFeature, models.School, models.Domain, models.Subscription,
          models.SchoolOverride, models.AddOn, models.Coupon, models.Invoice, models.LoginDirectory,
          models.PlatformSetting, models.PlatformAuditLog):
    admin.site.register(m)
