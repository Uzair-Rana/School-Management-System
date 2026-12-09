"""School schema API (selected by the X-School header or the school's subdomain)."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from accounts import auth_views
from accounts import views as acc
from academics import views as ac
from academics import explore_views
from attendance import cover_views
from attendance import views as att
from core.files import ProtectedFileView
from core.live_views import LiveView
from fees import views as fees
from notifications import views as notif
from papers import views as papers
from platform_core import owner_views as owner
from platform_core.analytics import BoardView

router = DefaultRouter(trailing_slash=False)
router.register("users", acc.UserViewSet, basename="user")
router.register("campuses", ac.CampusViewSet, basename="campus")
router.register("sessions", ac.SessionViewSet, basename="session")
router.register("classes", ac.ClassLevelViewSet, basename="class")
router.register("sections", ac.SectionViewSet, basename="section")
router.register("subjects", ac.SubjectViewSet, basename="subject")
router.register("periods", ac.PeriodViewSet, basename="period")
router.register("timetable", ac.TimetableViewSet, basename="timetable")
router.register("holidays", ac.HolidayViewSet, basename="holiday")
router.register("teachers", ac.TeacherViewSet, basename="teacher")
router.register("students", ac.StudentViewSet, basename="student")
router.register("notices", ac.NoticeViewSet, basename="notice")
router.register("visibility", ac.ModuleVisibilityViewSet, basename="visibility")
router.register("fees/structures", fees.FeeStructureViewSet, basename="fee-structure")
router.register("fees/concessions", fees.ConcessionViewSet, basename="fee-concession")
router.register("fees/vouchers", fees.VoucherViewSet, basename="fee-voucher")
router.register("fees/payments", fees.PaymentViewSet, basename="fee-payment")
router.register("messages", notif.MessageLogViewSet, basename="message")
router.register("alert-preferences", notif.AlertPreferenceViewSet, basename="alert-preference")
router.register("channel-policies", notif.ChannelPolicyViewSet, basename="channel-policy")
router.register("papers", papers.PaperViewSet, basename="paper")
router.register("leave", cover_views.LeaveViewSet, basename="leave")

urlpatterns = [
    path("api/auth/refresh", auth_views.RefreshView.as_view()),
    path("api/me", acc.MeView.as_view()),
    path("api/me/password", acc.ChangePasswordView.as_view()),
    path("api/school", owner.SchoolInfoView.as_view()),
    path("api/live", LiveView.as_view()),
    path("api/agency", owner.AgencyView.as_view()),
    path("api/plans", owner.PlansView.as_view()),
    path("api/analytics", owner.AnalyticsView.as_view()),
    path("api/analytics/board", BoardView.as_view()),
    path("api/billing", owner.BillingView.as_view()),
    path("api/billing/checkout", owner.CheckoutView.as_view()),
    path("api/audit", acc.AuditLogView.as_view()),
    path("api/attendance/my-sections", att.MySectionsView.as_view()),
    path("api/attendance/sheet", att.SheetView.as_view()),
    path("api/attendance/summary", att.SummaryView.as_view()),
    path("api/attendance/student/<uuid:student_id>", att.StudentAttendanceView.as_view()),
    path("api/attendance/corrections", att.CorrectionListView.as_view()),
    path("api/attendance/corrections/<int:pk>/<str:decision>", att.CorrectionDecisionView.as_view()),
    path("api/attendance/settings", att.AttendanceSettingsView.as_view()),
    path("api/attendance/register", att.RegisterView.as_view()),
    path("api/attendance/history", att.HistoryView.as_view()),
    path("api/explore/classes", explore_views.ClassesView.as_view()),
    path("api/explore/sections/<int:pk>", explore_views.SectionView.as_view()),
    path("api/explore/teachers", explore_views.TeachersView.as_view()),
    path("api/explore/teachers/<int:pk>", explore_views.TeacherView.as_view()),
    path("api/cover", cover_views.CoverBoardView.as_view()),
    path("api/cover/absences", cover_views.AbsenceView.as_view()),
    path("api/cover/absences/<int:pk>", cover_views.AbsenceView.as_view()),
    path("api/cover/free-teachers", cover_views.FreeTeachersView.as_view()),
    path("api/cover/substitutions", cover_views.SubstitutionView.as_view()),
    path("api/cover/substitutions/<int:pk>", cover_views.SubstitutionView.as_view()),
    path("api/attendance/devices", att.DeviceListView.as_view()),
    path("api/attendance/devices/<int:pk>", att.DeviceDetailView.as_view()),
    path("api/attendance/punches", att.PunchView.as_view()),
    path("api/fees/settings", fees.FeeSettingsView.as_view()),
    path("api/files/<path:path>", ProtectedFileView.as_view()),
    path("api/", include(router.urls)),
]
