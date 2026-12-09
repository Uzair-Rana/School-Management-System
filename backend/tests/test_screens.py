"""One test per screen group: every endpoint the web app calls, the way a user drives it.

Run:  python manage.py test tests
"""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework.test import APIClient

from accounts.models import User
from notifications.models import MessageLog
from platform_core.models import Invoice, PlanPriceHistory, Subscription, SubscriptionPlan

from .base import PW, ApiTestCase


class AdminScreensTest(ApiTestCase):
    def test_classes_teachers_students_notices(self):
        school, console, owner, admin = self.school_with_admin("alpha", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)

        # Classes & subjects screen: reference lists are plain arrays (dropdowns are never cut off)
        classes = admin.get("/api/classes").data
        self.assertIsInstance(classes, list)
        self.assertEqual(classes[0]["sections"][0]["name"], "A")
        self.assertEqual(len(admin.get("/api/subjects").data), 2)
        self.assertEqual(admin.delete(f"/api/subjects/{ids['english']}").status_code, 204)
        year = timezone.localdate().year
        nxt = admin.post("/api/sessions", {"name": f"{year + 1}-{year + 2}", "start_date": f"{year + 1}-01-01",
                                           "end_date": f"{year + 1}-12-31"}, format="json").data
        self.assertFalse(nxt["is_current"])

        # Campuses: Owner adds; Gold allows two, so a third is refused
        self.assertEqual(admin.post("/api/campuses", {"name": "B"}, format="json").status_code, 403)
        self.assertEqual(owner.post("/api/campuses", {"name": "City Campus"}, format="json").status_code, 201)
        r = owner.post("/api/campuses", {"name": "Third Campus"}, format="json")
        self.assertEqual(r.status_code, 403, r.content)
        self.assertIn("upgrade", str(r.data).lower())

        # Teachers screen
        r = admin.post("/api/teachers", {"email": "t@alpha.pk", "full_name": "Teacher", "campus": ids["campus"],
                                         "base_salary": "50000"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        tid = r.data["id"]
        r = admin.put(f"/api/teachers/{tid}/assignments", {"assignments": [
            {"section": ids["section"], "subject": ids["maths"]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.data["assignments"]), 1)
        self.assertEqual(admin.post(f"/api/teachers/{tid}/disable").data["status"], "DISABLED")
        self.assertEqual(admin.get("/api/teachers").data["count"], 0)
        self.assertEqual(admin.get("/api/teachers?include_disabled=1").data["count"], 1)
        self.assertEqual(admin.post(f"/api/teachers/{tid}/restore").data["status"], "INVITED")
        self.assertEqual(owner.get("/api/teachers").data["count"], 1)  # Owner views

        # CSV import of 60 students (more than one page)
        lines = ["full_name,admission_no,class,section,roll_number,guardian_name,guardian_email,guardian_phone"]
        for i in range(60):
            g = f"parent{i // 2}@mail.pk"  # every two students share a parent: siblings
            lines.append(f"Kid {i},C-{i:03d},Class 5,{'A' if i < 30 else 'B'},{i % 30 + 1},Parent {i // 2},{g},0300{i:07d}")
        f = SimpleUploadedFile("s.csv", "\n".join(lines).encode(), content_type="text/csv")
        r = admin.post("/api/students/import", {"file": f, "campus": ids["campus"]}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["created"], r.data["errors"]), (60, []))
        self.assertEqual(admin.get("/api/students/import-template").status_code, 200)
        with schema_context(schema):
            self.assertEqual(User.objects.filter(role="PARENT").count(), 30)

        page1 = admin.get("/api/students").data
        self.assertEqual((page1["count"], len(page1["results"])), (60, 50))
        self.assertEqual(len(admin.get("/api/students?page=2").data["results"]), 10)
        self.assertEqual(len(admin.get("/api/students?page_size=500").data["results"]), 60)
        self.assertEqual(admin.get(f"/api/students?section={ids['section']}").data["count"], 30)
        self.assertEqual(admin.get("/api/students?q=Kid 1").data["count"], 11)  # Kid 1, Kid 10..19

        # Student detail, add guardian
        sid = page1["results"][0]["id"]
        d = admin.get(f"/api/students/{sid}").data
        self.assertEqual(len(d["guardians"]), 1)
        r = admin.post(f"/api/students/{sid}/guardians", {"full_name": "Mum", "relation": "MOTHER",
                                                          "email": "mum@mail.pk"}, format="json")
        self.assertEqual(len(r.data["guardians"]), 2)

        # Promote a whole section (30 students) into the next session
        sec_b = next(s for s in admin.get("/api/sections").data if s["name"] == "B")["id"]
        r = admin.post("/api/students/promote", {"from_section": ids["section"], "to_session": nxt["id"],
                                                 "to_section": sec_b, "outcome": "PROMOTED"}, format="json")
        self.assertEqual(r.data["moved"], 30, r.content)

        # Remove a student: status LEFT, hidden from the active list
        r = admin.post(f"/api/students/{page1['results'][-1]['id']}/remove", {"outcome": "LEFT"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(admin.get("/api/students?status=LEFT").data["count"], 1)

        # Notices: only the Owner can send by WhatsApp; parents get it, teachers do not see a parents-only notice
        r = admin.post("/api/notices", {"title": "Holiday", "body": "Closed Friday", "audiences": ["PARENTS"],
                                        "channels": ["WHATSAPP"]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(owner.post("/api/notices/preview", {"audiences": ["PARENTS"]}, format="json").data["recipients"], 31)  # 30 fathers + one mother
        r = owner.post("/api/notices", {"title": "Holiday", "body": "Closed Friday", "audiences": ["PARENTS"],
                                        "channels": ["WHATSAPP"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        with schema_context(schema):
            self.assertGreaterEqual(MessageLog.objects.filter(template="notice").count(), 30)
        self.tokens_parent = self.tokens["parent0@mail.pk"]
        self.accept("parent0@mail.pk")
        parent = self.school_client(schema, "parent0@mail.pk")
        self.assertEqual(parent.get("/api/notices").data["count"], 1)
        self.assertEqual(len(parent.get("/api/me").data["children"]), 2)
        self.assertEqual(parent.post("/api/notices", {"title": "x", "body": "y"}, format="json").status_code, 403)

        # Users screen (Admin manages parents), audit log, visibility
        parents = admin.get("/api/users?role=PARENT").data
        self.assertEqual(parents["count"], 31)
        uid = next(u["id"] for u in parents["results"] if u["status"] == "INVITED")
        self.assertEqual(admin.post(f"/api/users/{uid}/resend-invite").status_code, 200)
        self.assertEqual(admin.post(f"/api/users/{uid}/disable").data["status"], "DISABLED")
        self.assertEqual(admin.post(f"/api/users/{uid}/restore").data["status"], "INVITED")
        self.assertGreater(owner.get("/api/audit").data["count"], 60)
        self.assertEqual(admin.get("/api/visibility").status_code, 200)


class FeesScreensTest(ApiTestCase):
    def test_fees_end_to_end(self):
        school, console, owner, admin = self.school_with_admin("beta", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        s1 = self.add_student(admin, ids, 1, guardian="p1@mail.pk")
        self.add_student(admin, ids, 2, guardian="p2@mail.pk")

        r = admin.post("/api/fees/structures", {"session": ids["session"], "class_level": ids["class"],
                                                 "monthly_fee": "6000", "due_day": 10}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIsInstance(admin.get("/api/fees/structures").data, list)
        r = admin.post("/api/fees/concessions", {"student": s1["id"], "kind": "SIBLING", "percent_off": "10"},
                       format="json")
        self.assertEqual(r.status_code, 201, r.content)
        # Fee rules are shared by the Owner and the Admin; parents can only read them
        r = admin.patch("/api/fees/settings", {"late_fee_amount": "250"}, format="json")
        self.assertEqual((r.status_code, r.data["late_fee_amount"]), (200, "250.00"))
        self.assertEqual(owner.get("/api/fees/settings").data["updated_by_name"], "Admin (admin)")
        r = owner.patch("/api/fees/settings", {"late_fee_amount": "300", "merchant_raast_iban": "PK11TEST"},
                        format="json")
        self.assertEqual(r.data["merchant_raast_iban"], "PK11TEST")
        self.assertEqual(admin.get("/api/fees/settings").data["late_fee_amount"], "300.00")

        month = timezone.localdate().replace(day=1)
        r = admin.post("/api/fees/vouchers/generate", {"month": month.strftime("%Y-%m")}, format="json")
        self.assertEqual(r.data["created"], 2)
        r = admin.post("/api/fees/vouchers/generate", {"month": month.strftime("%Y-%m")}, format="json")
        self.assertEqual(r.data["created"], 0)  # safe to re-run
        v1 = admin.get(f"/api/fees/vouchers?student={s1['id']}").data["results"][0]
        self.assertEqual(Decimal(v1["total"]), Decimal("5400"))  # 10% concession

        # Partial cash, then over-payment refused
        r = admin.post(f"/api/fees/vouchers/{v1['id']}/collect", {"amount": "2000"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(admin.get(f"/api/fees/vouchers/{v1['id']}").data["status"], "PARTIAL")
        r = admin.post(f"/api/fees/vouchers/{v1['id']}/collect", {"amount": "9999"}, format="json")
        self.assertEqual(r.status_code, 400)

        # Parent 2 cannot pay parent 1's child; can pay own, Admin rejects then parent resubmits
        self.accept("p1@mail.pk")
        self.accept("p2@mail.pk")
        p1 = self.school_client(schema, "p1@mail.pk")
        p2 = self.school_client(schema, "p2@mail.pk")
        self.assertEqual(p2.post(f"/api/fees/vouchers/{v1['id']}/submit-receipt",
                                 {"amount": "100", "method": "RAAST", "gateway_ref": "x"}).status_code, 404)
        self.assertEqual(p2.get("/api/fees/vouchers").data["count"], 1)
        v2 = p2.get("/api/fees/vouchers").data["results"][0]
        r = p2.post(f"/api/fees/vouchers/{v2['id']}/submit-receipt", {
            "amount": "6000", "method": "JAZZCASH", "gateway_ref": "JC1",
            "receipt_image": SimpleUploadedFile("r.jpg", b"\xff\xd8 fake", content_type="image/jpeg")},
            format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        pay_id, receipt = r.data["id"], r.data["receipt_image"]
        pending = admin.get("/api/fees/payments?pending=1").data
        self.assertEqual(pending["count"], 1)

        # Receipt file: Admin and uploader can open it; another parent cannot
        path = receipt.split("/media/", 1)[1]
        self.assertEqual(admin.get(f"/api/files/{path}").status_code, 200)
        self.assertEqual(p2.get(f"/api/files/{path}").status_code, 200)
        self.assertEqual(p1.get(f"/api/files/{path}").status_code, 404)
        self.assertEqual(admin.get("/api/files/s_other/receipts/x.jpg").status_code, 404)

        self.assertEqual(admin.post(f"/api/fees/payments/{pay_id}/reject").data["rejected"], True)
        self.assertEqual(admin.post(f"/api/fees/payments/{pay_id}/verify").status_code, 400)  # already reviewed
        r = p2.post(f"/api/fees/vouchers/{v2['id']}/submit-receipt",
                    {"amount": "6000", "method": "RAAST", "gateway_ref": "R2"}, format="multipart")
        admin.post(f"/api/fees/payments/{r.data['id']}/verify")
        self.assertEqual(admin.get(f"/api/fees/vouchers/{v2['id']}").data["status"], "PAID")

        # Summary for Owner; parents may not see totals
        s = owner.get(f"/api/fees/vouchers/summary?month={month:%Y-%m}").data
        self.assertEqual((Decimal(str(s["billed"])), Decimal(str(s["collected"]))), (Decimal("11400"), Decimal("8000")))
        self.assertEqual(p1.get("/api/fees/vouchers/summary").status_code, 403)
        self.assertEqual(owner.post(f"/api/fees/vouchers/{v1['id']}/collect", {"amount": "1"}).status_code, 403)

        # Reminder ladder: before due -> overdue -> late fee -> call list
        from fees.services import run_reminder_ladder

        due = date_of(v1["due_date"])
        with schema_context(schema):
            self.assertEqual(run_reminder_ladder(due - timedelta(days=2))["before"], 1)
            self.assertEqual(run_reminder_ladder(due + timedelta(days=4))["overdue"], 1)
            self.assertEqual(run_reminder_ladder(due + timedelta(days=11))["late_fee"], 1)
            self.assertEqual(run_reminder_ladder(due + timedelta(days=16))["call_list"], 1)
            self.assertEqual(run_reminder_ladder(due + timedelta(days=17)), {"before": 0, "overdue": 0,
                                                                              "late_fee": 0, "call_list": 0})
        v1 = admin.get(f"/api/fees/vouchers/{v1['id']}").data
        self.assertEqual(Decimal(v1["late_fee"]), Decimal("300"))
        self.assertEqual(admin.get("/api/fees/vouchers?call_list=1").data["count"], 1)
        self.assertEqual(admin.get("/api/fees/vouchers?status=PARTIAL").data["count"], 1)
        # Student filter by fee status
        self.assertEqual(admin.get("/api/students?fee_status=PAID").data["count"], 1)


def date_of(s):
    from datetime import date

    return date.fromisoformat(s)


class AttendanceAndMessagesTest(ApiTestCase):
    def test_attendance_screens_and_alert_channels(self):
        school, console, owner, admin = self.school_with_admin("gamma")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        sec_b = admin.post("/api/sections", {"class_level": ids["class"], "name": "B"}, format="json").data["id"]
        a = self.add_student(admin, ids, 1, guardian="pa@mail.pk")
        self.add_student(admin, ids, 2, guardian="pb@mail.pk", section=sec_b)
        admin.post("/api/teachers", {"email": "t@gamma.pk", "full_name": "T", "campus": ids["campus"],
                                     "assignments": [{"section": ids["section"], "subject": ids["maths"]}]},
                   format="json")
        self.accept("t@gamma.pk")
        teacher = self.school_client(schema, "t@gamma.pk")

        # Teacher sees only assigned section; other section refused
        self.assertEqual([s["section"] for s in teacher.get("/api/attendance/my-sections").data], [ids["section"]])
        self.assertEqual(teacher.get(f"/api/attendance/sheet?section={sec_b}").status_code, 403)
        self.assertEqual(admin.get(f"/api/attendance/sheet?section={sec_b}").status_code, 200)

        # Messages screen: switch absence alerts to free push, then mark absent
        prefs = admin.get("/api/alert-preferences").data
        absent = next(p for p in prefs if p["template"] == "absent_alert")
        # Owner and Admin share alert settings; teachers cannot change them
        self.assertEqual(teacher.patch(f"/api/alert-preferences/{absent['id']}", {"channel": "PUSH"},
                                       format="json").status_code, 403)
        self.assertEqual(owner.patch(f"/api/alert-preferences/{absent['id']}", {"channel": "PUSH"},
                                     format="json").status_code, 200)
        sheet = teacher.get(f"/api/attendance/sheet?section={ids['section']}").data
        teacher.post("/api/attendance/sheet", {"section": ids["section"], "entries": [
            {"enrollment": sheet["rows"][0]["enrollment"], "status": "ABSENT"}]}, format="json")
        with schema_context(schema):
            self.assertEqual(MessageLog.objects.get(template="absent_alert").channel, "PUSH")

        # Submitted registers are locked: a second submit is refused (and sends no second alert)
        r = teacher.post("/api/attendance/sheet", {"section": ids["section"], "entries": [
            {"enrollment": sheet["rows"][0]["enrollment"], "status": "PRESENT"}]}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("already submitted", str(r.data))
        with schema_context(schema):
            self.assertEqual(MessageLog.objects.filter(template="absent_alert").count(), 1)

        # Summary and per-student views; parent cannot open another family's child
        s = owner.get("/api/attendance/summary").data
        self.assertEqual((s["totals"]["students"], s["totals"]["ABSENT"]), (2, 1))
        self.accept("pb@mail.pk")
        pb = self.school_client(schema, "pb@mail.pk")
        self.assertEqual(pb.get(f"/api/attendance/student/{a['id']}").status_code, 404)
        self.assertEqual(admin.get(f"/api/attendance/student/{a['id']}").data["summary"]["ABSENT"], 1)
        self.assertEqual(pb.get("/api/attendance/summary").status_code, 403)

        # Correction rejected by Admin; teacher sees it in their list
        log = teacher.get(f"/api/attendance/sheet?section={ids['section']}").data["rows"][0]["log"]
        c = teacher.post("/api/attendance/corrections", {"log": log, "new_status": "PRESENT", "reason": "late"},
                         format="json").data
        self.assertEqual(teacher.post("/api/attendance/corrections", {"log": log, "new_status": "LEAVE",
                                                                       "reason": "again"},
                                      format="json").status_code, 400)  # one pending at a time
        self.assertEqual(teacher.post(f"/api/attendance/corrections/{c['id']}/approve").status_code, 403)
        self.assertEqual(admin.post(f"/api/attendance/corrections/{c['id']}/reject").data["status"], "REJECTED")
        self.assertEqual(teacher.get("/api/attendance/corrections").data["results"][0]["status"], "REJECTED")

        # WhatsApp allowance used up -> falls back to email
        console.post(f"/api/console/schools/{school['id']}/overrides", {"extra_features": {"whatsapp_month": 0}},
                     format="json")
        owner.patch(f"/api/alert-preferences/{absent['id']}", {"channel": "WHATSAPP"}, format="json")
        with schema_context(schema):
            from notifications.services import notify

            msg = notify("absent_alert", {"student": "x"}, phone="03001234567", email="pa@mail.pk")
            self.assertEqual(msg.channel, "EMAIL")
        usage = admin.get("/api/messages/usage").data
        self.assertEqual(usage["whatsapp_allowance"], 0)

        # Message log hides invite links and codes
        with schema_context(schema):
            MessageLog.objects.create(to_number="x@mail.pk", channel="EMAIL", template="invite",
                                      payload={"name": "X", "link": "http://secret/invite/tok"})
        logs = owner.get("/api/messages?template=invite&page_size=200").data["results"]
        self.assertEqual(logs[0]["payload"], {"name": "X", "link": "[hidden]"})


class AuthScreensTest(ApiTestCase):
    def test_login_invite_profile_password(self):
        school, console, owner, admin = self.school_with_admin("delta")
        schema = school["schema_name"]
        anon = APIClient()

        self.assertEqual(anon.post("/api/auth/login", {"email": "admin@delta.pk", "password": "wrong"},
                                   format="json").status_code, 401)
        # Invite detail page
        admin.post("/api/users", {"email": "p@mail.pk", "role": "PARENT", "full_name": "P"}, format="json")
        r = anon.get(f"/api/auth/invite/{self.tokens['p@mail.pk']}")
        self.assertEqual((r.status_code, r.data["role"]), (200, "PARENT"))
        self.assertEqual(anon.post(f"/api/auth/invite/{self.tokens['p@mail.pk']}/accept", {"password": "123"},
                                   format="json").status_code, 400)  # weak password
        self.accept("p@mail.pk")
        self.assertEqual(anon.post(f"/api/auth/invite/{self.tokens['p@mail.pk']}/accept", {"password": PW},
                                   format="json").status_code, 400)  # single use

        # Same person in two schools -> school chooser
        school2, _, owner2, admin2 = self.school_with_admin("epsilon")
        admin2.post("/api/users", {"email": "p@mail.pk", "role": "PARENT", "full_name": "P"}, format="json")
        self.accept("p@mail.pk")
        r = anon.post("/api/auth/login", {"email": "p@mail.pk", "password": PW}, format="json")
        self.assertEqual(len(r.data["choose_school"]), 2)
        r = anon.post("/api/auth/login", {"email": "p@mail.pk", "password": PW, "school": school2["schema_name"]},
                      format="json")
        self.assertEqual(r.data["school"]["schema"], school2["schema_name"])

        # Profile and token refresh
        r = admin.patch("/api/me", {"full_name": "New Name", "whatsapp_number": "03009998887"}, format="json")
        self.assertEqual(r.data["full_name"], "New Name")
        login = anon.post("/api/auth/login", {"email": "admin@delta.pk", "password": PW}, format="json").data
        self.assertEqual(anon.post("/api/auth/refresh", {"refresh": login["refresh"]}, format="json").status_code, 200)

        # Change password signs out everywhere
        r = admin.post("/api/me/password", {"current_password": PW, "new_password": "An0ther-pass-2026"},
                       format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(admin.get("/api/me").status_code, 401)
        self.assertEqual(anon.post("/api/auth/refresh", {"refresh": login["refresh"]}, format="json").status_code, 401)

        # Password reset by email code (code never stored in the message log)
        from django.core.cache import cache

        cache.clear()
        with mock.patch("accounts.services.secrets.randbelow", return_value=123456):
            self.assertEqual(anon.post("/api/auth/password-reset/request", {"email": "admin@delta.pk"},
                                       format="json").status_code, 200)
        with schema_context(schema):
            self.assertFalse(MessageLog.objects.filter(payload__has_key="code").exists())
        self.assertEqual(anon.post("/api/auth/password-reset/confirm", {"email": "admin@delta.pk", "code": "000000",
                                                                         "new_password": "Reset-pass-2026"},
                                   format="json").status_code, 400)
        self.assertEqual(anon.post("/api/auth/password-reset/confirm", {"email": "admin@delta.pk", "code": "123456",
                                                                         "new_password": "Reset-pass-2026"},
                                   format="json").status_code, 200)
        self.school_client(schema, "admin@delta.pk", "Reset-pass-2026")

        # School info endpoint drives banners and feature switches
        info = owner.get("/api/school").data
        self.assertEqual(info["subscription_status"], "TRIAL")
        self.assertIn("max_students", info["features"])


class ConsoleScreensTest(ApiTestCase):
    def test_console_every_action(self):
        school, console = self.make_school("zeta", trial_days=0)
        sid = school["id"]
        base = f"/api/console/schools/{sid}"

        # Subscribers list: filters, CSV export, detail
        self.assertEqual(console.get("/api/console/schools?q=zeta").data["count"], 1)
        self.assertEqual(console.get("/api/console/schools?status=ACTIVE").data["count"], 0)
        r = console.get("/api/console/schools?export=csv")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "text/csv"))
        self.assertIn(b"zeta", r.content)
        self.assertEqual(console.get("/api/console/schools?near_limit=1").status_code, 200)
        self.assertEqual(console.get(base).data["subscription"]["status"], "INVITED")

        # Owner accepts with no trial -> read-only until paid; grant trial fixes it
        self.accept("owner@zeta.pk")
        sub = Subscription.objects.get(school_id=sid)
        self.assertEqual(sub.status, "READ_ONLY")
        self.assertEqual(console.post(f"{base}/grant-trial", {"days": 14}, format="json").data["subscription"]["status"],
                         "TRIAL")
        self.assertEqual(console.post(f"{base}/extend-trial", {"days": 7}, format="json").status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.trial_ends_on, timezone.localdate() + timedelta(days=21))
        self.assertEqual(console.get("/api/console/schools?trial_ending_days=30").data["count"], 1)
        self.assertEqual(console.post(f"{base}/end-trial").data["subscription"]["status"], "READ_ONLY")

        # Record a manual payment, change plan, suspend (reason required), reactivate, cancel
        r = console.post(f"{base}/record-payment", {"period": "YEARLY", "method": "BANK", "reference": "TT1"},
                         format="json")
        self.assertEqual(r.data["subscription"]["status"], "ACTIVE")
        self.assertEqual(Invoice.objects.get(school_id=sid).status, "PAID")
        pro = SubscriptionPlan.objects.get(code="gold")
        self.assertEqual(console.post(f"{base}/change-plan", {"plan": pro.id}, format="json")
                         .data["subscription"]["plan_code"], "gold")
        self.assertEqual(console.post(f"{base}/suspend", {}, format="json").status_code, 400)
        self.assertEqual(console.post(f"{base}/suspend", {"reason": "Fraud check"}, format="json")
                         .data["subscription"]["status"], "SUSPENDED")
        self.assertEqual(console.post(f"{base}/reactivate").data["subscription"]["status"], "ACTIVE")

        # Members, notes, activity, usage, deal, add-on, resend invite
        self.assertEqual(console.get(f"{base}/members").data["staff"][0]["role"], "OWNER")
        console.post(f"{base}/notes", {"text": "Called owner"}, format="json")
        self.assertEqual(console.get(f"{base}/notes").data[0]["text"], "Called owner")
        self.assertGreater(len(console.get(f"{base}/activity").data), 5)
        console.post(f"{base}/snapshot-now")
        self.assertEqual(len(console.get(f"{base}/usage").data), 1)
        deal = console.post(f"{base}/overrides", {"discount_pct": "25"}, format="json").data
        self.assertEqual(console.delete(f"{base}/overrides?id={deal[0]['id']}").data, [])
        addon = console.get("/api/console/addons").data[0]
        r = console.post(f"{base}/addons", {"addon": addon["id"], "starts_on": timezone.localdate().isoformat()},
                         format="json")
        self.assertEqual(len(r.data), 1)
        self.assertEqual(console.post(f"{base}/resend-owner-invite").status_code, 400)  # already accepted

        # Log in as Owner: reason required, token works in the school
        self.assertEqual(console.post(f"{base}/login-as", {"reason": ""}, format="json").status_code, 400)
        r = console.post(f"{base}/login-as", {"reason": "Support ticket 42"}, format="json")
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}", HTTP_X_SCHOOL=school["schema_name"])
        self.assertEqual(c.get("/api/billing").status_code, 200)

        # Disable a member from the console
        self.assertEqual(console.post(f"{base}/disable-member", {"email": "owner@zeta.pk", "reason": "test"},
                                      format="json").status_code, 200)
        self.assertEqual(c.get("/api/billing").status_code, 401)

        # Bulk actions, dashboard, invoices, plans, coupons, settings, team, audit
        self.assertEqual(console.post("/api/console/schools/bulk", {"ids": [sid], "action": "announce",
                                                                    "title": "Hi", "body": "News"},
                                      format="json").data["updated"], 1)
        self.assertEqual(console.post("/api/console/schools/bulk", {"ids": [sid], "action": "nope"},
                                      format="json").status_code, 400)
        d = console.get("/api/console/dashboard").data
        self.assertGreater(d["revenue"]["mrr"], 0)
        self.assertEqual(console.get("/api/console/invoices?status=PAID").data["count"], 1)

        r = console.post("/api/console/plans", {"name": "Academy", "code": "academy", "monthly_price": "9000",
                                                "yearly_price": "86400", "features": {"max_students": 150}},
                         format="json")
        self.assertEqual(r.status_code, 201, r.content)
        r = console.patch(f"/api/console/plans/{r.data['id']}", {"monthly_price": "9500",
                                                                  "features": {"payroll": True}}, format="json")
        self.assertEqual(r.data["feature_map"], {"max_students": 150, "payroll": True})
        self.assertEqual(PlanPriceHistory.objects.filter(plan__code="academy").count(), 2)
        self.assertEqual(len(console.get(f"/api/console/plans/{r.data['id']}/history").data), 2)
        r = console.delete(f"/api/console/plans/{pro.id}")  # has a school -> retired, not deleted
        self.assertTrue(SubscriptionPlan.objects.get(pk=pro.id).is_retired)

        r = console.post("/api/console/coupons", {"code": "LAUNCH20", "percent_off": "20", "max_uses": 1},
                         format="json")
        self.assertEqual(r.status_code, 201, r.content)

        self.assertEqual(console.put("/api/console/settings", {"bogus": 1}, format="json").status_code, 400)
        r = console.put("/api/console/settings", {"trial_days": 45, "banner": "Maintenance Sunday"}, format="json")
        self.assertEqual(r.data["trial_days"], 45)
        other, _ = self.make_school("eta", trial_days=None)
        self.assertEqual(Subscription.objects.get(school_id=other["id"]).pending_trial_days, 45)

        r = console.post("/api/console/team", {"email": "sales@example.com", "full_name": "S",
                                               "platform_role": "SALES", "password": "Sales-pass-2026"},
                         format="json")
        self.assertEqual(r.status_code, 201, r.content)
        sales = APIClient()
        t = sales.post("/api/console/auth/login", {"email": "sales@example.com", "password": "Sales-pass-2026"},
                       format="json").data["access"]
        sales.credentials(HTTP_AUTHORIZATION=f"Bearer {t}")
        self.assertEqual(sales.post("/api/console/team", {"email": "x@example.com"}, format="json").status_code, 403)
        self.assertEqual(sales.post(f"/api/console/schools/{other['id']}/grant-trial", {"days": 5},
                                    format="json").status_code, 200)
        self.assertEqual(sales.post(f"/api/console/schools/{other['id']}/login-as", {"reason": "nope nope"},
                                    format="json").status_code, 403)
        self.assertEqual(console.delete(f"/api/console/team/{r.data['id']}").status_code, 204)
        self.assertGreater(len(console.get("/api/console/audit").data), 10)

    def test_coupon_checkout(self):
        school, console, owner, admin = self.school_with_admin("theta")
        console.post("/api/console/coupons", {"code": "HALF", "percent_off": "50", "max_uses": 1}, format="json")
        r = owner.post("/api/billing/checkout", {"plan": "basic", "period": "MONTHLY", "coupon": "half"},
                       format="json")
        self.assertEqual(Decimal(str(r.data["invoice"]["amount"])), self.starter.monthly_price / 2)
        console.post(f"/api/console/invoices/{r.data['invoice']['id']}/mark-paid", {}, format="json")
        r = owner.post("/api/billing/checkout", {"coupon": "HALF"}, format="json")
        self.assertEqual(r.status_code, 400)  # used up
        self.assertEqual(owner.post("/api/billing/checkout", {"coupon": "NOPE"}, format="json").status_code, 400)
        # Invoice void
        inv = owner.post("/api/billing/checkout", {"period": "YEARLY"}, format="json").data["invoice"]
        self.assertEqual(console.post(f"/api/console/invoices/{inv['id']}/void").data["status"], "VOID")
        self.assertEqual(admin.get("/api/billing").status_code, 403)  # only the Owner pays


