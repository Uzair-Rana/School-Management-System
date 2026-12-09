"""Public schema: single login page, invites, password reset, parent reply links, platform console."""
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from accounts import auth_views
from attendance.views import ParentReplyView
from platform_core import console_views as c
from platform_core.owner_views import PublicAgencyView
from platform_core.webhook_views import safepay_webhook

router = DefaultRouter(trailing_slash=False)
router.register("schools", c.SchoolViewSet, basename="console-school")
router.register("plans", c.PlanViewSet, basename="console-plan")
router.register("addons", c.AddOnViewSet, basename="console-addon")
router.register("coupons", c.CouponViewSet, basename="console-coupon")
router.register("invoices", c.InvoiceViewSet, basename="console-invoice")
router.register("team", c.TeamViewSet, basename="console-team")
router.register("announcements", c.AnnouncementViewSet, basename="console-announcement")

auth_patterns = [
    path("login", auth_views.LoginView.as_view()),
    path("refresh", auth_views.RefreshView.as_view()),
    path("invite/<str:token>", auth_views.InviteDetailView.as_view()),
    path("invite/<str:token>/accept", auth_views.AcceptInviteView.as_view()),
    path("password-reset/request", auth_views.PasswordResetRequestView.as_view()),
    path("password-reset/confirm", auth_views.PasswordResetConfirmView.as_view()),
]

console_patterns = [
    path("auth/login", c.ConsoleLoginView.as_view()),
    path("me", c.ConsoleMeView.as_view()),
    path("dashboard", c.DashboardView.as_view()),
    path("feature-catalog", c.FeatureCatalogView.as_view()),
    path("settings", c.SettingsView.as_view()),
    path("audit", c.AuditView.as_view()),
    path("", include(router.urls)),
]

urlpatterns = [
    path("api/health", lambda r: JsonResponse({"ok": True})),
    path("api/auth/", include(auth_patterns)),
    path("api/reply/<str:token>", ParentReplyView.as_view()),
    path("api/agencies/<slug:slug>", PublicAgencyView.as_view()),
    path("api/console/", include(console_patterns)),
    path("api/webhooks/safepay", safepay_webhook),
    path("django-admin/", admin.site.urls),
]
