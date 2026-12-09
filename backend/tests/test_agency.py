"""Agencies (owner-named, unique URL) and plan-based feature gating.

Run:  python manage.py test tests
"""
from django.core.files.uploadedfile import SimpleUploadedFile
from django_tenants.utils import schema_context
from rest_framework.test import APIClient

from notifications.models import MessageLog
from platform_core.models import Domain, PlatformAuditLog, School

from .base import ApiTestCase


class AgencyTest(ApiTestCase):
    def test_owner_names_agency_and_console_sees_it(self):
        school, console, owner, admin = self.school_with_admin("al-huda")
        self.assertEqual(school["slug"], "al-huda")
        self.assertTrue(school["url"].endswith("/a/al-huda"))

        # Public agency page resolves the URL name to the agency
        anon = APIClient()
        r = anon.get("/api/agencies/al-huda")
        self.assertEqual((r.status_code, r.data["name"]), (200, "Greenfield School"))
        self.assertEqual(anon.get("/api/agencies/nobody-here").status_code, 404)

        # Owner renames the agency; Admin cannot
        self.assertEqual(admin.patch("/api/agency", {"name": "Hack"}, format="json").status_code, 403)
        r = owner.patch("/api/agency", {"name": "Al-Huda Academy", "city": "Multan"}, format="json")
        self.assertEqual((r.status_code, r.data["name"]), (200, "Al-Huda Academy"), r.content)
        self.assertEqual(owner.patch("/api/agency", {"name": "x"}, format="json").status_code, 400)

        # ...and the console shows the new name at once, with an audit entry
        row = console.get("/api/console/schools?q=al-huda").data["results"][0]
        self.assertEqual((row["name"], row["city"]), ("Al-Huda Academy", "Multan"))
        self.assertTrue(PlatformAuditLog.objects.filter(action="RENAME_AGENCY", school_id=school["id"]).exists())
        self.assertEqual(admin.get("/api/school").data["name"], "Al-Huda Academy")
        self.assertEqual(anon.get("/api/agencies/al-huda").data["name"], "Al-Huda Academy")

        # Agency created from a name gets a URL name automatically; duplicates are refused
        r = console.post("/api/console/schools", {"name": "Bright Future Academy", "owner_name": "O",
                                                   "owner_email": "o@bf.pk", "plan": self.starter.id},
                         format="json")
        self.assertEqual((r.status_code, r.data["slug"]), (201, "bright-future-academy"), r.content)
        r = console.post("/api/console/schools", {"name": "X", "subdomain": "al-huda", "owner_name": "O",
                                                   "owner_email": "o2@x.pk", "plan": self.starter.id}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_basic_plan_locks_features_until_upgrade(self):
        school, console, owner, admin = self.school_with_admin("basic-school")  # Basic plan
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        st = self.add_student(admin, ids, 1, guardian="parent@mail.pk")
        admin.post("/api/fees/structures", {"session": ids["session"], "class_level": ids["class"],
                                            "monthly_fee": "3000"}, format="json")
        admin.post("/api/fees/vouchers/generate", {}, format="json")
        self.accept("parent@mail.pk")
        parent = self.school_client(schema, "parent@mail.pk")
        voucher = parent.get("/api/fees/vouchers").data["results"][0]

        # Plan cards: four packages, Basic is current, Gold featured
        cards = owner.get("/api/plans").data
        self.assertEqual([p["name"] for p in cards["plans"]], ["Basic", "Silver", "Gold", "Diamond"])
        self.assertEqual(cards["current"], "basic")
        self.assertTrue(next(p for p in cards["plans"] if p["code"] == "gold")["is_featured"])
        self.assertEqual(admin.get("/api/plans").status_code, 200)
        self.assertEqual(parent.get("/api/plans").status_code, 403)

        # Locked on Basic, each with an upgrade message naming the cheapest plan that has it
        csv = SimpleUploadedFile("s.csv", b"full_name,admission_no,class,section,roll_number\nA,Z1,C,A,9\n")
        r = admin.post("/api/students/import", {"file": csv}, format="multipart")
        self.assertEqual(r.status_code, 403)
        self.assertIn("Silver", str(r.data))
        r = parent.post(f"/api/fees/vouchers/{voucher['id']}/submit-receipt",
                        {"amount": "3000", "method": "RAAST", "gateway_ref": "R1"}, format="multipart")
        self.assertEqual(r.status_code, 403)
        self.assertIn("Gold", str(r.data))
        self.assertEqual(owner.get("/api/audit").status_code, 403)
        self.assertEqual(owner.get("/api/analytics").status_code, 403)
        self.assertEqual(admin.get("/api/students?export=csv").status_code, 403)
        self.assertEqual(owner.patch("/api/agency", {"slug": "my-own-url"}, format="json").status_code, 403)
        self.assertFalse(owner.get("/api/school").data["features"]["whatsapp_alerts"])

        # WhatsApp alerts are not in Basic: absence alert goes by email
        admin.post("/api/teachers", {"email": "t@b.pk", "full_name": "T", "campus": ids["campus"],
                                     "assignments": [{"section": ids["section"], "subject": ids["maths"]}]},
                   format="json")
        self.accept("t@b.pk")
        teacher = self.school_client(schema, "t@b.pk")
        sheet = teacher.get(f"/api/attendance/sheet?section={ids['section']}").data
        teacher.post("/api/attendance/sheet", {"section": ids["section"], "entries": [
            {"enrollment": sheet["rows"][0]["enrollment"], "status": "ABSENT"}]}, format="json")
        with schema_context(schema):
            self.assertEqual(MessageLog.objects.get(template="absent_alert").channel, "EMAIL")

        # A per-agency deal can switch one feature on
        console.post(f"/api/console/schools/{school['id']}/overrides", {"extra_features": {"csv_import": True}},
                     format="json")
        csv.seek(0)
        self.assertEqual(admin.post("/api/students/import", {"file": csv}, format="multipart").status_code, 200)

        # Upgrade to Gold: pay -> everything unlocks
        inv = owner.post("/api/billing/checkout", {"plan": "gold"}, format="json").data["invoice"]
        self.assertEqual(inv["plan"], "Gold")
        console.post(f"/api/console/invoices/{inv['id']}/mark-paid", {}, format="json")
        self.assertEqual(owner.get("/api/plans").data["current"], "gold")
        self.assertEqual(owner.get("/api/audit").status_code, 200)
        a = owner.get("/api/analytics").data
        self.assertEqual(len(a["attendance_by_day"]), 30)
        self.assertTrue(a["fees_by_month"])
        r = admin.get("/api/students?export=csv")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Student 1", r.content.decode("utf-8-sig"))
        self.assertEqual(admin.get("/api/fees/vouchers?export=csv").status_code, 200)
        r = parent.post(f"/api/fees/vouchers/{voucher['id']}/submit-receipt",
                        {"amount": "3000", "method": "RAAST", "gateway_ref": "R1"}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(parent.get("/api/students?export=csv").status_code, 403)  # parents never export

        # Custom agency URL: changes the link and the subdomain; the old URL stops working
        r = owner.patch("/api/agency", {"slug": "basic-academy"}, format="json")
        self.assertEqual((r.status_code, r.data["slug"]), (200, "basic-academy"), r.content)
        self.assertTrue(r.data["url"].endswith("/a/basic-academy"))
        self.assertEqual(APIClient().get("/api/agencies/basic-school").status_code, 404)
        self.assertEqual(APIClient().get("/api/agencies/basic-academy").status_code, 200)
        self.assertTrue(Domain.objects.filter(domain="basic-academy.localhost", is_primary=True).exists())
        self.assertEqual(School.objects.get(pk=school["id"]).schema_name, schema)  # data stays put
        self.assertEqual(owner.patch("/api/agency", {"slug": "admin"}, format="json").status_code, 400)  # reserved
        self.assertEqual(st["full_name"], "Student 1")

    def test_console_feature_catalog_and_plan_cards_fields(self):
        _, console = self.make_school("cat")
        cat = console.get("/api/console/feature-catalog").data
        keys = {f["key"] for f in cat}
        self.assertTrue({"max_students", "whatsapp_alerts", "online_fees", "custom_branding"} <= keys)
        r = console.post("/api/console/plans", {"name": "Platinum", "code": "platinum", "monthly_price": "120000",
                                                "yearly_price": "1152000", "tagline": "Top tier", "color": "rose",
                                                "is_featured": False, "sort_order": 5,
                                                "features": {"max_students": None, "whatsapp_alerts": True}},
                         format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.data["tagline"], r.data["color"]), ("Top tier", "rose"))


class BoardTest(ApiTestCase):
    def test_analytics_board_plans_and_attendance_source(self):
        from attendance.models import AttendanceLog

        school, console, owner, admin = self.school_with_admin("board-school")  # Basic
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        self.add_student(admin, ids, 1)
        self.add_student(admin, ids, 2, guardian="p2@mail.pk")
        admin.post("/api/fees/structures", {"session": ids["session"], "class_level": ids["class"],
                                            "monthly_fee": "4000"}, format="json")
        admin.post("/api/fees/vouchers/generate", {}, format="json")
        with schema_context(schema):
            from academics.models import Enrollment
            from django.utils import timezone

            e1, e2 = Enrollment.objects.order_by("roll_number")
            today = timezone.localdate()
            from attendance.models import AttendanceSettings
            AttendanceSettings.objects.update_or_create(pk=1, defaults={"method": "HYBRID"})  # both sources count
            AttendanceLog.objects.create(enrollment=e1, date=today, status="PRESENT", source="BIOMETRIC")
            AttendanceLog.objects.create(enrollment=e2, date=today, status="ABSENT", source="TEACHER")

        # Owner and Admin only
        self.accept("parent@mail.pk")
        parent = self.school_client(schema, "parent@mail.pk")
        self.assertEqual(parent.get("/api/analytics/board").status_code, 403)
        self.assertEqual(admin.get("/api/analytics/board").status_code, 200)

        b = owner.get("/api/analytics/board").data
        ds = {d["key"]: d for d in b["datasets"]}
        self.assertEqual(b["kpis"]["students"], 2)
        self.assertEqual(b["kpis"]["attendance_rate"], 50.0)
        self.assertEqual(b["kpis"]["biometric_share"], 50.0)
        self.assertEqual(b["kpis"]["billed"], 8000.0)
        # Basic: core charts have data, advanced ones are locked without data
        self.assertTrue(ds["fees_trend"]["data"]["series"])
        self.assertEqual([i["value"] for i in ds["attendance_by_source"]["data"]["items"]], [1, 1])
        self.assertTrue(ds["attendance_heatmap"]["locked"])
        self.assertIsNone(ds["attendance_heatmap"]["data"])

        # Source filter: online only -> the absent student; biometric only -> the present one
        self.assertEqual(owner.get("/api/analytics/board?source=TEACHER").data["kpis"]["attendance_rate"], 0.0)
        self.assertEqual(owner.get("/api/analytics/board?source=BIOMETRIC").data["kpis"]["attendance_rate"], 100.0)
        self.assertEqual(owner.get("/api/analytics/board?source=NOPE").status_code, 400)

        # Gold unlocks the advanced charts
        console.post(f"/api/console/schools/{school['id']}/change-plan", {"plan": self.plan("gold").id},
                     format="json")
        ds = {d["key"]: d for d in owner.get("/api/analytics/board").data["datasets"]}
        self.assertFalse(ds["attendance_heatmap"]["locked"])
        self.assertIn("checkin_times", ds)
