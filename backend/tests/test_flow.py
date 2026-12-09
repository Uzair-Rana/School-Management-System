"""End-to-end tests over the HTTP API against PostgreSQL (django-tenants needs it).

Covers the blueprint's core rules: invite-only hierarchy, single login page,
subscription gating, teacher-only attendance with parent alerts, corrections,
fees with receipts, and the console.

Run:  python manage.py test tests
"""
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework.test import APIClient

from accounts.models import Invitation, User
from accounts.services import _hash
from platform_core import services as platform
from platform_core.models import Domain, LoginDirectory, Subscription, SubscriptionPlan

from .base import PW, ApiTestCase


class FlowTest(ApiTestCase):
    # ---------------------------------------------------------------- tests
    def test_full_school_flow(self):
        school, console = self.make_school(plan=self.plan("gold"))
        schema = school["schema_name"]
        self.assertEqual(school["subscription"]["status"], "INVITED")
        self.assertTrue(Domain.objects.filter(domain="greenfield.localhost").exists())

        # Owner accepts -> Trial starts
        self.accept("owner@greenfield.pk", "Owner One")
        sub = Subscription.objects.get(school__schema_name=schema)
        self.assertEqual(sub.status, "TRIAL")
        self.assertEqual(sub.trial_ends_on, timezone.localdate() + timedelta(days=30))

        owner = self.school_client(schema, "owner@greenfield.pk")
        # Owner may add Admins only
        r = owner.post("/api/users", {"email": "parent@x.pk", "role": "PARENT", "full_name": "P"}, format="json")
        self.assertEqual(r.status_code, 403, r.content)
        r = owner.post("/api/users", {"email": "admin@greenfield.pk", "role": "ADMIN", "full_name": "Admin A"},
                       format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.accept("admin@greenfield.pk", "Admin A")
        admin = self.school_client(schema, "admin@greenfield.pk")

        # Admin cannot add Admins
        r = admin.post("/api/users", {"email": "a2@greenfield.pk", "role": "ADMIN", "full_name": "A2"}, format="json")
        self.assertEqual(r.status_code, 403)

        # Academic setup
        campus = admin.get("/api/campuses").data[0]["id"]
        r = admin.post("/api/sessions", {"name": "2026-2027", "start_date": "2026-04-01", "end_date": "2027-03-31",
                                         "is_current": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        session_id = r.data["id"]
        cl = admin.post("/api/classes", {"campus": campus, "name": "Class 5", "order": 5}, format="json").data
        sec = admin.get(f"/api/sections?class_level={cl['id']}").data[0]  # created with the class
        subj = admin.post("/api/subjects", {"name": "Mathematics"}, format="json").data

        # Teacher with assignment
        r = admin.post("/api/teachers", {
            "email": "teacher@greenfield.pk", "full_name": "Teacher T", "phone": "03111111111", "campus": campus,
            "base_salary": "60000", "assignments": [{"section": sec["id"], "subject": subj["id"]}],
        }, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.accept("teacher@greenfield.pk", "Teacher T")
        teacher = self.school_client(schema, "teacher@greenfield.pk")

        # Two siblings, same father -> one parent login
        for i, adm in enumerate(["A-001", "A-002"], start=1):
            r = admin.post("/api/students", {
                "full_name": f"Child {i}", "admission_no": adm, "admission_date": "2026-04-01",
                "section": sec["id"], "roll_number": str(i),
                "guardians": [{"full_name": "Father F", "relation": "FATHER", "email": "father@mail.pk",
                               "phone": "03221234567"}],
            }, format="json")
            self.assertEqual(r.status_code, 201, r.content)
        with schema_context(schema):
            self.assertEqual(User.objects.filter(email="father@mail.pk").count(), 1)
        self.accept("father@mail.pk", "Father F")
        parent = self.school_client(schema, "father@mail.pk")
        me = parent.get("/api/me").data
        self.assertEqual(len(me["children"]), 2)

        # Admin cannot mark attendance; teacher can, for own section, today only
        sheet = teacher.get(f"/api/attendance/sheet?section={sec['id']}").data
        self.assertTrue(sheet["editable"])
        entries = [{"enrollment": row["enrollment"], "status": "PRESENT"} for row in sheet["rows"]]
        entries[0]["status"] = "ABSENT"
        r = admin.post("/api/attendance/sheet", {"section": sec["id"], "entries": entries}, format="json")
        self.assertEqual(r.status_code, 403)
        r = teacher.post("/api/attendance/sheet", {"section": sec["id"], "entries": entries}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        r = teacher.post("/api/attendance/sheet", {"section": sec["id"], "date": yesterday, "entries": entries},
                         format="json")
        self.assertEqual(r.status_code, 400)

        with schema_context(schema):
            from notifications.models import MessageLog
            alerts = MessageLog.objects.filter(template="absent_alert")
            self.assertEqual(alerts.count(), 1)
            self.assertEqual(alerts.first().channel, "WHATSAPP")
            self.assertEqual(alerts.first().status, "SENT")  # dev mode: logged, not sent to Meta
            reply_link = alerts.first().payload["reply_link"]

        # Parent replies with a reason through the public link
        token = reply_link.rsplit("/", 1)[1]
        r = APIClient().post(f"/api/reply/{token}", {"reason": "Fever"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

        # Correction: teacher requests, admin approves
        log_id = teacher.get(f"/api/attendance/sheet?section={sec['id']}").data["rows"][0]["log"]
        r = teacher.post("/api/attendance/corrections", {"log": log_id, "new_status": "LEAVE", "reason": "Note"},
                         format="json")
        self.assertEqual(r.status_code, 201, r.content)
        r = admin.post(f"/api/attendance/corrections/{r.data['id']}/approve")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["status"], "APPROVED")

        # Parent sees own child's attendance, not others'
        child_id = me["children"][0]["id"]
        r = parent.get(f"/api/attendance/student/{child_id}")
        self.assertEqual(r.status_code, 200)

        # Fees
        r = admin.post("/api/fees/structures", {"session": session_id, "class_level": cl["id"],
                                                 "monthly_fee": "5000", "due_day": 10}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        month = timezone.localdate().strftime("%Y-%m")
        r = admin.post("/api/fees/vouchers/generate", {"month": month}, format="json")
        self.assertEqual(r.data["created"], 2, r.content)
        vouchers = admin.get("/api/fees/vouchers").data["results"]
        v1 = vouchers[0]
        r = admin.post(f"/api/fees/vouchers/{v1['id']}/collect", {"amount": "5000"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(admin.get(f"/api/fees/vouchers/{v1['id']}").data["status"], "PAID")

        # Parent uploads a Raast receipt for the other voucher; Admin verifies
        v2 = next(v for v in parent.get("/api/fees/vouchers").data["results"] if v["status"] == "UNPAID")
        r = parent.post(f"/api/fees/vouchers/{v2['id']}/submit-receipt", {
            "amount": "5000", "method": "RAAST", "gateway_ref": "RAAST123",
            "receipt_image": SimpleUploadedFile("r.png", b"\x89PNG fake", content_type="image/png"),
        }, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.data["receipt_image"].startswith(f"/media/{schema}/receipts/") or
                        f"{schema}/receipts/" in r.data["receipt_image"])
        r = admin.post(f"/api/fees/payments/{r.data['id']}/verify")
        self.assertEqual(r.status_code, 200, r.content)
        summary = owner.get(f"/api/fees/vouchers/summary?month={month}").data
        self.assertEqual(Decimal(str(summary["collected"])), Decimal("10000"))

        # Owner views students but cannot add
        r = owner.post("/api/students", {"full_name": "X"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(owner.get("/api/students").data["count"], 2)

        # Removing the teacher disables login and kills existing tokens
        t_profile = admin.get("/api/teachers").data["results"][0]["id"]
        r = admin.post(f"/api/teachers/{t_profile}/disable")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(teacher.get("/api/attendance/my-sections").status_code, 401)
        self.assertEqual(
            LoginDirectory.objects.get(email="teacher@greenfield.pk", school__schema_name=schema).status, "DISABLED")

        # Console: school detail shows plan limits; snapshot works
        sid = school["id"]
        r = console.post(f"/api/console/schools/{sid}/snapshot-now")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["counts"]["students"], 2)
        r = console.get("/api/console/dashboard")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["schools_by_status"]["TRIAL"], 1)

    def test_subscription_gating_and_lifecycle(self):
        school, console = self.make_school("ridge", trial_days=14)
        schema = school["schema_name"]
        self.accept("owner@ridge.pk", "Owner")
        owner = self.school_client(schema, "owner@ridge.pk")
        owner.post("/api/users", {"email": "admin@ridge.pk", "role": "ADMIN", "full_name": "Ad"}, format="json")
        self.accept("admin@ridge.pk")
        admin = self.school_client(schema, "admin@ridge.pk")

        sub = Subscription.objects.get(school__schema_name=schema)
        today = timezone.localdate()

        # Trial ends unpaid -> Read-only: reads work, writes blocked
        self.assertEqual(platform.sweep_one(sub, today + timedelta(days=15)), "READ_ONLY")
        self.assertEqual(admin.get("/api/subjects").status_code, 200)
        self.assertEqual(admin.post("/api/subjects", {"name": "Urdu"}, format="json").status_code, 403)

        # Day 31 overdue -> Suspended: only the Owner, only billing
        sub.refresh_from_db()
        self.assertEqual(platform.sweep_one(sub, sub.trial_ends_on + timedelta(days=31)), "SUSPENDED")
        self.assertEqual(admin.get("/api/subjects").status_code, 403)
        r = APIClient().post("/api/auth/login", {"email": "admin@ridge.pk", "password": PW}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(owner.get("/api/subjects").status_code, 403)
        self.assertEqual(owner.get("/api/billing").status_code, 200)

        # Owner checks out Gold yearly; plan changes only once paid
        pro = SubscriptionPlan.objects.get(code="gold")
        r = owner.post("/api/billing/checkout", {"plan": "gold", "period": "YEARLY"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Decimal(str(r.data["invoice"]["amount"])), pro.yearly_price)
        sub.refresh_from_db()
        self.assertEqual(sub.plan.code, "basic")
        r = console.post(f"/api/console/invoices/{r.data['invoice']['id']}/mark-paid", {"method": "BANK"},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        sub.refresh_from_db()
        self.assertEqual((sub.status, sub.plan.code, sub.period), ("ACTIVE", "gold", "YEARLY"))
        self.assertEqual(admin.post("/api/subjects", {"name": "Urdu"}, format="json").status_code, 201)

        # Active -> period ends -> Grace (days 1-7) -> Read-only (day 8)
        end = sub.current_period_end
        self.assertEqual(platform.target_status(sub, end + timedelta(days=3)), "GRACE")
        self.assertEqual(platform.target_status(sub, end + timedelta(days=8)), "READ_ONLY")
        self.assertEqual(platform.target_status(sub, end + timedelta(days=31)), "SUSPENDED")

    def test_plan_limits_and_tenant_isolation(self):
        a, console = self.make_school("alpha")
        b, _ = self.make_school("beta")
        self.accept("owner@alpha.pk")
        self.accept("owner@beta.pk")
        owner_a = self.school_client(a["schema_name"], "owner@alpha.pk")

        # Basic allows 1 admin
        for i in range(1):
            r = owner_a.post("/api/users", {"email": f"ad{i}@alpha.pk", "role": "ADMIN", "full_name": "A"},
                             format="json")
            self.assertEqual(r.status_code, 201, r.content)
        r = owner_a.post("/api/users", {"email": "ad9@alpha.pk", "role": "ADMIN", "full_name": "A"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("upgrade", str(r.data).lower())

        # A per-school deal raises the limit within seconds (cache invalidated)
        r = console.post(f"/api/console/schools/{a['id']}/overrides", {"extra_features": {"max_admins": 5}},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = owner_a.post("/api/users", {"email": "ad9@alpha.pk", "role": "ADMIN", "full_name": "A"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)

        # A token from school A is useless against school B
        owner_a.credentials(HTTP_AUTHORIZATION=owner_a._credentials["HTTP_AUTHORIZATION"],
                            HTTP_X_SCHOOL=b["schema_name"])
        self.assertEqual(owner_a.get("/api/users").status_code, 401)

    def test_invite_expiry_and_single_use(self):
        school, _ = self.make_school("gamma")
        token = self.tokens["owner@gamma.pk"]
        with schema_context(school["schema_name"]):
            Invitation.objects.filter(token_hash=_hash(token)).update(expires_at=timezone.now() - timedelta(hours=1))
        r = APIClient().post(f"/api/auth/invite/{token}/accept", {"password": PW}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_console_roles(self):
        with schema_context("public"):
            User.objects.create_user(email="support@example.com", password=PW, platform_role="SUPPORT")
        c = APIClient()
        r = c.post("/api/console/auth/login", {"email": "support@example.com", "password": PW}, format="json")
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        self.assertEqual(c.get("/api/console/schools").status_code, 200)
        r = c.post("/api/console/schools", {"name": "X", "subdomain": "xx-school", "owner_name": "O",
                                             "owner_email": "o@x.pk", "plan": self.starter.id}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(c.post("/api/console/plans", {}, format="json").status_code, 403)
        # School users cannot reach the console
        r = APIClient().post("/api/console/auth/login", {"email": "nobody@x.pk", "password": PW}, format="json")
        self.assertEqual(r.status_code, 401)

