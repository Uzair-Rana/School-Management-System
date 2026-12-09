"""Timetable, who-takes-attendance rules, live updates across devices, and invite-only access.

Run:  python manage.py test tests
"""
from datetime import timedelta

from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework.test import APIClient

from notifications.models import MessageLog

from .base import PW, ApiTestCase


class TimetableAttendanceTest(ApiTestCase):
    def setup_school(self):
        school, console, owner, admin = self.school_with_admin("tt-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        r = admin.post("/api/students", {"full_name": "Kid", "admission_no": "K-1", "admission_date": "2026-04-01",
                                         "section": ids["section"], "roll_number": "1", "email": "kid@student.pk",
                                         "guardians": [{"full_name": "Dad", "relation": "FATHER", "email": "dad@mail.pk"}]},
                       format="json")
        assert r.status_code == 201, r.content
        teachers = {}
        for name in ("ali", "sara", "omar"):
            r = admin.post("/api/teachers", {"email": f"{name}@tt.pk", "full_name": name.title(), "phone": "03001234567",
                                             "campus": ids["campus"]}, format="json")
            assert r.status_code == 201, r.content
            teachers[name] = r.data["id"]
            self.accept(f"{name}@tt.pk", name.title())
        self.accept("kid@student.pk", "Kid")
        clients = {n: self.school_client(schema, f"{n}@tt.pk") for n in teachers}
        p1 = admin.post("/api/periods", {"number": 1, "name": "Period 1", "starts_at": "07:45", "ends_at": "08:30"},
                        format="json").data
        p2 = admin.post("/api/periods", {"number": 2, "name": "Period 2", "starts_at": "08:30", "ends_at": "09:15"},
                        format="json").data
        brk = admin.post("/api/periods", {"number": 3, "name": "Break", "starts_at": "09:15", "ends_at": "09:35",
                                          "is_break": True}, format="json").data
        return school, owner, admin, ids, teachers, clients, p1, p2, brk

    def test_timetable_rules_and_live_updates(self):
        school, owner, admin, ids, t, c, p1, p2, brk = self.setup_school()
        schema = school["schema_name"]
        today = timezone.localdate()
        wd = today.weekday()
        sec = ids["section"]

        # ---- the Admin builds the timetable; only registered teachers; no double booking
        def cell(weekday, period, teacher, subject=None, **extra):
            return admin.post("/api/timetable", {"section": sec, "weekday": weekday, "period": period["id"],
                                                 "subject": subject or ids["maths"], "teacher": teacher, **extra},
                              format="json")

        self.assertEqual(c["ali"].post("/api/timetable", {}, format="json").status_code, 403)  # teachers can't edit
        self.assertEqual(admin.post("/api/periods", {"number": 9, "name": "Bad", "starts_at": "10:00",
                                                     "ends_at": "09:00"}, format="json").status_code, 400)
        self.assertEqual(cell(wd, brk, t["ali"]).status_code, 400)  # a break has no lecture
        self.assertEqual(cell(wd, p1, t["ali"]).status_code, 201)
        self.assertEqual(cell(wd, p2, t["sara"], ids["english"]).status_code, 201)
        other = admin.post("/api/sections", {"class_level": ids["class"], "name": "B"}, format="json").data
        r = admin.post("/api/timetable", {"section": other["id"], "weekday": wd, "period": p1["id"],
                                          "subject": ids["maths"], "teacher": t["ali"]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("already teaches", str(r.data))
        # Edge case: a different teacher takes the first period on another weekday
        other_day = (wd + 3) % 7
        self.assertEqual(cell(other_day, p1, t["omar"]).status_code, 201)

        # Changes notify the class's students and the teachers involved
        with schema_context(schema):
            changes = MessageLog.objects.filter(template="timetable_change")
            self.assertTrue(changes.exists())
            notified = set(changes.values_list("to_number", flat=True))
        self.assertTrue({"kid@student.pk"} & notified or "03001234567" in notified)

        # Editing a cell notifies again (old and new teacher)
        entry = next(e for e in admin.get(f"/api/timetable?section={sec}").data if e["weekday"] == other_day)
        with schema_context(schema):
            before = MessageLog.objects.filter(template="timetable_change").count()
        r = admin.patch(f"/api/timetable/{entry['id']}", {"teacher": t["sara"], "room": "Lab 2"}, format="json")
        self.assertEqual((r.status_code, r.data["teacher_name"], r.data["room"]), (200, "Sara", "Lab 2"), r.content)
        with schema_context(schema):
            self.assertGreater(MessageLog.objects.filter(template="timetable_change").count(), before)
        admin.patch(f"/api/timetable/{entry['id']}", {"teacher": t["omar"]}, format="json")

        # Dashboard banners: a teacher sees their lectures; the student sees their class
        self.assertEqual([r["subject"] for r in c["ali"].get("/api/timetable/today").data["groups"][0]["rows"]],
                         ["Mathematics"])
        kid = self.school_client(schema, "kid@student.pk")
        rows = kid.get("/api/timetable/today").data["groups"][0]["rows"]
        self.assertEqual([r["with"] for r in rows], ["Ali", "Sara"])

        live0 = admin.get("/api/live").data["attendance"]
        entries = lambda: [{"enrollment": r["enrollment"], "status": "PRESENT"}  # noqa: E731
                           for r in admin.get(f"/api/attendance/sheet?section={sec}").data["rows"]]

        # ---- rule 1: class in-charge only
        owner.patch("/api/attendance/settings", {"taken_by": "INCHARGE"}, format="json")
        admin.patch(f"/api/sections/{sec}", {"incharge": t["omar"]}, format="json")
        r = c["ali"].post("/api/attendance/sheet", {"section": sec, "entries": entries()}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("in-charge", str(r.data))
        self.assertEqual([x["section"] for x in c["omar"].get("/api/attendance/my-sections").data], [sec])
        self.assertEqual(c["omar"].post("/api/attendance/sheet", {"section": sec, "entries": entries()},
                                        format="json").status_code, 200)

        # Live: the Admin's screen sees the attendance version move
        self.assertGreater(admin.get("/api/live").data["attendance"], live0)

        # Submitted: locked for everyone, the in-charge included
        r = c["omar"].post("/api/attendance/sheet", {"section": sec, "entries": entries()}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("already submitted", str(r.data))
        with schema_context(schema):
            from attendance.models import RegisterSubmission

            RegisterSubmission.objects.all().delete()  # start the next rule with a fresh register

        # ---- rule 2: the first-period teacher of that weekday
        owner.patch("/api/attendance/settings", {"taken_by": "FIRST_PERIOD"}, format="json")
        self.assertEqual(c["omar"].post("/api/attendance/sheet", {"section": sec, "entries": entries()},
                                        format="json").status_code, 403)  # Omar teaches period 1 on another day
        self.assertEqual(c["sara"].post("/api/attendance/sheet", {"section": sec, "entries": entries()},
                                        format="json").status_code, 403)  # Sara has period 2
        self.assertEqual(c["ali"].post("/api/attendance/sheet", {"section": sec, "entries": entries()},
                                       format="json").status_code, 200)
        with schema_context(schema):
            from academics.models import Section
            from academics.timetable import can_mark
            from accounts.models import User

            s = Section.objects.get(pk=sec)
            day_other = today + timedelta(days=(other_day - wd) % 7)
            self.assertIsNone(can_mark(User.objects.get(email="omar@tt.pk"), s, day_other))  # Omar's first period day
            self.assertIsNotNone(can_mark(User.objects.get(email="ali@tt.pk"), s, day_other))
            # A weekday with no timetable falls back to the class in-charge (Omar)
            empty = next(today + timedelta(days=k) for k in range(1, 8)
                         if (wd + k) % 7 not in (wd, other_day))
            self.assertIsNone(can_mark(User.objects.get(email="omar@tt.pk"), s, empty))

        # ---- rule 3: every period; only period 1 sets the daily record
        owner.patch("/api/attendance/settings", {"frequency": "EVERY_PERIOD"}, format="json")
        tasks = c["sara"].get("/api/attendance/my-sections").data
        self.assertEqual([(x["section"], x["period"]) for x in tasks], [(sec, p2["id"])])
        rows = [{"enrollment": e["enrollment"], "status": "ABSENT"} for e in entries()]
        self.assertEqual(c["sara"].post("/api/attendance/sheet", {"section": sec, "period": p1["id"], "entries": rows},
                                        format="json").status_code, 403)  # not Sara's lecture
        self.assertEqual(c["sara"].post("/api/attendance/sheet", {"section": sec, "period": p2["id"], "entries": rows},
                                        format="json").status_code, 200)
        sheet = admin.get(f"/api/attendance/sheet?section={sec}").data
        self.assertEqual(sheet["rows"][0]["status"], "PRESENT")  # daily record untouched by period 2
        p2_sheet = admin.get(f"/api/attendance/sheet?section={sec}&period={p2['id']}").data
        self.assertEqual(p2_sheet["rows"][0]["status"], "ABSENT")
        self.assertEqual(c["ali"].post("/api/attendance/sheet", {"section": sec, "period": p1["id"], "entries": rows},
                                       format="json").status_code, 200)
        self.assertEqual(admin.get(f"/api/attendance/sheet?section={sec}").data["rows"][0]["status"], "ABSENT")

        # Deleting a cell notifies and frees the slot
        entry = next(e for e in admin.get(f"/api/timetable?section={sec}").data if e["period"] == p2["id"]
                     and e["weekday"] == wd)
        self.assertEqual(admin.delete(f"/api/timetable/{entry['id']}").status_code, 204)
        self.assertGreater(admin.get("/api/live").data["timetable"], 0)


class InviteOnlyAccessTest(ApiTestCase):
    """Only emails the Admin added can log in, and only after accepting their own invite."""

    def test_only_accepted_invites_can_log_in(self):
        school, console, owner, admin = self.school_with_admin("acc-school")
        schema = school["schema_name"]
        anon = APIClient()
        login = lambda e, p=PW: anon.post("/api/auth/login", {"email": e, "password": p}, format="json")  # noqa: E731

        # Never added: no login, no password reset, nothing revealed
        self.assertEqual(login("stranger@mail.pk").status_code, 401)
        self.assertEqual(anon.post("/api/auth/password-reset/request", {"email": "stranger@mail.pk"},
                                   format="json").status_code, 200)
        with schema_context(schema):
            from accounts.models import PasswordResetOTP, User

            self.assertFalse(User.objects.filter(email="stranger@mail.pk").exists())

        # Added but not accepted: cannot log in, and a reset cannot be used to skip the invite
        admin.post("/api/users", {"email": "newparent@mail.pk", "role": "PARENT", "full_name": "New"}, format="json")
        self.assertEqual(login("newparent@mail.pk").status_code, 401)
        anon.post("/api/auth/password-reset/request", {"email": "newparent@mail.pk"}, format="json")
        with schema_context(schema):
            self.assertFalse(PasswordResetOTP.objects.filter(user__email="newparent@mail.pk").exists())
            self.assertFalse(User.objects.get(email="newparent@mail.pk").has_usable_password())

        # A made-up invite token gets nowhere
        self.assertEqual(anon.post(f"/api/auth/invite/{schema}.forged-token/accept", {"password": PW},
                                   format="json").status_code, 400)

        # Accepting their own invite is the only way in; the link then stops working
        self.accept("newparent@mail.pk")
        self.assertEqual(login("newparent@mail.pk").status_code, 200)
        self.assertEqual(anon.post(f"/api/auth/invite/{self.tokens['newparent@mail.pk']}/accept", {"password": PW},
                                   format="json").status_code, 400)

        # Removed: login stops and existing sessions end
        parent = self.school_client(schema, "newparent@mail.pk")
        uid = next(u["id"] for u in admin.get("/api/users?role=PARENT").data["results"] if u["email"] == "newparent@mail.pk")
        admin.post(f"/api/users/{uid}/disable")
        self.assertEqual(login("newparent@mail.pk").status_code, 401)
        self.assertEqual(parent.get("/api/me").status_code, 401)

        # No public sign-up endpoint exists
        self.assertEqual(anon.post("/api/auth/register", {"email": "x@x.pk"}, format="json").status_code, 404)
        self.assertEqual(anon.post("/api/users", {"email": "x@x.pk"}, format="json").status_code, 404)  # public site
        self.assertEqual(anon.post("/api/users", {"email": "x@x.pk"}, format="json", HTTP_X_SCHOOL=schema).status_code,
                         401)  # inside a school: only signed-in Owners / Admins add people


class RegisterAndHistoryTest(ApiTestCase):
    def test_register_sheet_lock_and_teaching_history(self):
        school, console, owner, admin = self.school_with_admin("reg-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        for n in (1, 2, 3):
            self.add_student(admin, ids, n, guardian=f"p{n}@mail.pk")
        r = admin.post("/api/teachers", {"email": "t@reg.pk", "full_name": "Tee", "campus": ids["campus"],
                                         "assignments": [{"section": ids["section"], "subject": ids["maths"]}]},
                       format="json")
        tid = r.data["id"]
        self.accept("t@reg.pk", "Tee")
        t = self.school_client(schema, "t@reg.pk")
        today = timezone.localdate()
        owner.patch("/api/attendance/settings", {"working_days": [0, 1, 2, 3, 4, 5, 6], "auto_timetable": False}, format="json")
        p1 = admin.post("/api/periods", {"number": 1, "name": "Period 1", "starts_at": "07:45", "ends_at": "08:30"},
                        format="json").data
        for wd in range(7):
            admin.post("/api/timetable", {"section": ids["section"], "weekday": wd, "period": p1["id"],
                                          "subject": ids["maths"], "teacher": tid, "notify": False}, format="json")

        # A yesterday record exists (marked earlier) and shows on the sheet, read-only
        with schema_context(schema):
            from academics.models import Enrollment
            from attendance.models import AttendanceLog

            e1 = Enrollment.objects.order_by("roll_number").first()
            AttendanceLog.objects.create(enrollment=e1, date=today - timedelta(days=1), status="ABSENT", source="TEACHER")

        reg = t.get(f"/api/attendance/register?section={ids['section']}&month={today:%Y-%m}").data
        self.assertEqual(reg["editable_date"], today.isoformat())
        self.assertEqual(len(reg["rows"]), 3)
        self.assertIn(today.isoformat(), reg["days"])
        if (today - timedelta(days=1)).month == today.month:
            self.assertEqual(reg["rows"][0]["cells"][(today - timedelta(days=1)).isoformat()]["s"], "ABSENT")

        # Past days can never be filled in from the sheet
        r = t.post("/api/attendance/sheet", {"section": ids["section"], "date": (today - timedelta(days=1)).isoformat(),
                                             "entries": [{"enrollment": e1.id, "status": "PRESENT"}]}, format="json")
        self.assertEqual(r.status_code, 400)

        # Submit today's column -> visible to the Admin, locked for the teacher
        entries = [{"enrollment": row["enrollment"], "status": s} for row, s in zip(reg["rows"], ["PRESENT", "ABSENT", "LATE"])]
        self.assertEqual(t.post("/api/attendance/sheet", {"section": ids["section"], "entries": entries},
                                format="json").status_code, 200)
        reg = t.get(f"/api/attendance/register?section={ids['section']}").data
        self.assertIsNone(reg["editable_date"])
        self.assertIn("Submitted", reg["not_editable_reason"])
        self.assertEqual(reg["submissions"][today.isoformat()]["present"], 2)
        self.assertEqual(reg["rows"][2]["cells"][today.isoformat()]["s"], "LATE")
        admin_reg = admin.get(f"/api/attendance/register?section={ids['section']}").data
        self.assertEqual(admin_reg["submissions"][today.isoformat()]["by"], "Tee")
        # The Admin's attendance page shows the submitted register (who, when, how many present)
        summary = admin.get("/api/attendance/summary").data
        self.assertEqual((summary["totals"]["registers_submitted"], summary["totals"]["registers_expected"]), (1, 1))
        row = next(r for r in summary["sections"] if r["section"] == ids["section"])
        self.assertEqual((row["submissions"][0]["by"], row["submissions"][0]["present"]), ("Tee", 2))
        self.assertFalse(t.get(f"/api/attendance/sheet?section={ids['section']}").data["editable"])
        self.assertEqual(t.post("/api/attendance/sheet", {"section": ids["section"], "entries": entries},
                                format="json").status_code, 403)

        # Teaching history: this week's lectures, today's register submitted
        h = t.get("/api/attendance/history").data
        today_row = next(d for d in h["days"] if d["date"] == today)
        self.assertEqual(today_row["lectures"][0]["subject"], "Mathematics")
        self.assertEqual(today_row["lectures"][0]["register"], "SUBMITTED")
        self.assertGreaterEqual(h["summary"]["registers_submitted"], 1)

        # History is a snapshot: editing the timetable later does not rewrite past days
        entry = next(e for e in admin.get(f"/api/timetable?section={ids['section']}").data if e["weekday"] == today.weekday())
        admin.patch(f"/api/timetable/{entry['id']}", {"subject": ids["english"], "notify": False}, format="json")
        h = t.get("/api/attendance/history").data
        self.assertEqual(next(d for d in h["days"] if d["date"] == today)["lectures"][0]["subject"], "Mathematics")
        last_week = t.get(f"/api/attendance/history?week={(today - timedelta(days=7)).isoformat()}").data
        self.assertEqual(len(last_week["days"]), 7)
        self.assertEqual(admin.get("/api/attendance/history").status_code, 403)  # teachers' own record
