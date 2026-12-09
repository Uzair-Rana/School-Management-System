"""Timetable by weekday, cover for absent teachers, and leave applications / messages.

Run:  python manage.py test tests
"""
from datetime import timedelta

from django.utils import timezone
from django_tenants.utils import schema_context

from notifications.models import MessageLog

from .base import ApiTestCase


class CoverAndLeaveTest(ApiTestCase):
    def test_weekday_timetable_cover_and_leave(self):
        school, console, owner, admin = self.school_with_admin("cover-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        sec, maths, eng = ids["section"], ids["maths"], ids["english"]
        sec_b = admin.post("/api/sections", {"class_level": ids["class"], "name": "B"}, format="json").data["id"]
        r = admin.post("/api/students", {"full_name": "Kid", "admission_no": "K-1", "admission_date": "2026-04-01",
                                         "section": sec, "roll_number": "1",
                                         "guardians": [{"full_name": "Dad", "relation": "FATHER", "email": "dad@mail.pk"}]},
                       format="json")
        kid_id = r.data["id"]
        t = {}
        for name in ("ali", "sara", "omar"):
            t[name] = admin.post("/api/teachers", {"email": f"{name}@cv.pk", "full_name": name.title(),
                                                   "phone": "03001234567", "campus": ids["campus"]}, format="json").data["id"]
            self.accept(f"{name}@cv.pk", name.title())
        self.accept("dad@mail.pk", "Dad")
        c = {n: self.school_client(schema, f"{n}@cv.pk") for n in t}
        dad = self.school_client(schema, "dad@mail.pk")
        owner.patch("/api/attendance/settings", {"working_days": [0, 1, 2, 3, 4, 5, 6], "taken_by": "FIRST_PERIOD"},
                    format="json")
        p1 = admin.post("/api/periods", {"number": 1, "name": "Period 1", "starts_at": "07:45", "ends_at": "08:30"},
                        format="json").data

        # ---- 1. Weekday timetable: Ali maths Mon-Tue, Sara English Wed-Fri, in one save each
        admin.post("/api/timetable", {"section": sec_b, "weekday": 3, "period": p1["id"], "subject": maths,
                                      "teacher": t["ali"], "notify": False}, format="json")  # Ali busy Thu in 5-B
        r = admin.post("/api/timetable", {"section": sec, "weekday": 0, "period": p1["id"], "subject": maths,
                                          "teacher": t["ali"], "also_days": [1, 3], "notify": False}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["also_applied"], [1])
        self.assertEqual(r.data["also_skipped"][0]["weekday"], 3)  # clash on Thursday reported, not saved
        r = admin.post("/api/timetable", {"section": sec, "weekday": 2, "period": p1["id"], "subject": eng,
                                          "teacher": t["sara"], "also_days": [3, 4], "notify": False}, format="json")
        self.assertEqual(r.data["also_applied"], [3, 4])
        week = {e["weekday"]: (e["teacher_name"], e["subject_name"]) for e in admin.get(f"/api/timetable?section={sec}").data}
        self.assertEqual(week, {0: ("Ali", "Mathematics"), 1: ("Ali", "Mathematics"), 2: ("Sara", "English"),
                                3: ("Sara", "English"), 4: ("Sara", "English")})

        # Today's lecture for the cover scenario (whatever weekday the test runs on)
        today = timezone.localdate()
        wd = today.weekday()
        admin.post("/api/timetable", {"section": sec, "weekday": wd, "period": p1["id"], "subject": maths,
                                      "teacher": t["ali"], "notify": False}, format="json")
        entry = next(e for e in admin.get(f"/api/timetable?section={sec}").data if e["weekday"] == wd)

        # ---- 2. Ali is absent: the Admin is told, picks a free teacher, the cover teacher takes the class
        r = admin.post("/api/cover/absences", {"teacher": t["ali"], "date": today.isoformat(), "reason": "Fever"},
                       format="json")
        self.assertEqual(r.status_code, 201, r.content)
        with schema_context(schema):
            self.assertTrue(MessageLog.objects.filter(template="cover_needed").exists())
        board = admin.get("/api/cover").data
        self.assertEqual((board["uncovered"], board["absent"][0]["teacher"]), (1, "Ali"))
        free = admin.get(f"/api/cover/free-teachers?entry={entry['id']}").data
        self.assertNotIn(t["ali"], [x["id"] for x in free])
        self.assertIn(t["omar"], [x["id"] for x in free])
        self.assertEqual(c["omar"].post("/api/cover/substitutions", {}, format="json").status_code, 403)
        self.assertEqual(admin.post("/api/cover/substitutions", {"entry": entry["id"], "substitute": t["ali"]},
                                    format="json").status_code, 400)
        r = admin.post("/api/cover/substitutions", {"entry": entry["id"], "substitute": t["omar"], "note": "Chapter 4"},
                       format="json")
        self.assertEqual(r.status_code, 201, r.content)
        with schema_context(schema):
            self.assertTrue(MessageLog.objects.filter(template="cover_assigned").exists())
        self.assertEqual(admin.get("/api/cover").data["uncovered"], 0)

        # Omar covers: it is in his tasks and timetable, and he takes the register; Ali cannot
        self.assertIn(sec, [x["section"] for x in c["omar"].get("/api/attendance/my-sections").data])
        banner = c["omar"].get("/api/timetable/today").data["groups"][0]["rows"]
        self.assertTrue(any(r.get("cover") for r in banner))
        sheet = c["omar"].get(f"/api/attendance/sheet?section={sec}").data
        rows = [{"enrollment": x["enrollment"], "status": "PRESENT"} for x in sheet["rows"]]
        r = c["ali"].post("/api/attendance/sheet", {"section": sec, "entries": rows}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("absent", str(r.data))
        self.assertEqual(c["omar"].post("/api/attendance/sheet", {"section": sec, "entries": rows},
                                        format="json").status_code, 200)
        ali_banner = c["ali"].get("/api/timetable/today").data["groups"][0]["rows"]
        self.assertIn("covered by Omar", ali_banner[0]["with"])
        hist = c["ali"].get("/api/attendance/history").data
        self.assertEqual(next(d for d in hist["days"] if d["date"] == today)["lectures"][0]["register"], "COVERED")
        hist = c["omar"].get("/api/attendance/history").data
        self.assertEqual(next(d for d in hist["days"] if d["date"] == today)["lectures"][0]["register"], "SUBMITTED")

        # ---- 3. Teacher leave -> Admin approves -> absent on those days (and the Admin is told about cover)
        tomorrow = today + timedelta(days=1)
        r = c["sara"].post("/api/leave", {"kind": "STAFF_LEAVE", "leave_type": "CASUAL", "from_date": tomorrow.isoformat(),
                                          "to_date": (tomorrow + timedelta(days=1)).isoformat(), "message": "Wedding"},
                           format="json")
        self.assertEqual(r.status_code, 201, r.content)
        lid = r.data["id"]
        self.assertEqual(c["omar"].post(f"/api/leave/{lid}/decide", {"approve": True}, format="json").status_code, 403)
        self.assertEqual(admin.get("/api/leave?status=PENDING").data["count"], 1)
        r = admin.post(f"/api/leave/{lid}/decide", {"approve": True, "reply": "Enjoy"}, format="json")
        self.assertEqual(r.data["status"], "APPROVED")
        self.assertEqual(len(admin.get(f"/api/cover?date={tomorrow.isoformat()}").data["absent"]), 1)
        with schema_context(schema):
            self.assertTrue(MessageLog.objects.filter(template="leave_decision").exists())

        # ---- 4. Parent -> teacher: leave application (approved = Leave in the register) and a message
        self.assertEqual(admin.patch(f"/api/sections/{sec}", {"incharge": t["omar"]}, format="json").status_code, 200)
        teachers = dad.get(f"/api/leave/teachers?student={kid_id}").data
        self.assertTrue(teachers[0]["incharge"])
        r = dad.post("/api/leave", {"kind": "STUDENT_LEAVE", "student": kid_id, "from_date": tomorrow.isoformat(),
                                    "to_date": tomorrow.isoformat(), "subject": "Sick", "message": "Kid has flu"},
                     format="json")
        self.assertEqual((r.status_code, r.data["recipient_name"]), (201, "Omar"), r.content)
        sid = r.data["id"]
        self.assertEqual(c["omar"].get("/api/leave?box=inbox").data["count"], 1)
        self.assertEqual(c["sara"].post(f"/api/leave/{sid}/decide", {"approve": True}, format="json").status_code, 403)
        self.assertEqual(c["omar"].post(f"/api/leave/{sid}/decide", {"approve": True}, format="json").data["status"],
                         "APPROVED")
        with schema_context(schema):
            from attendance.models import AttendanceLog

            log = AttendanceLog.objects.get(enrollment__student_id=kid_id, date=tomorrow)
            self.assertEqual((log.status, log.alert_sent), ("LEAVE", True))
        r = dad.post("/api/leave", {"kind": "STUDENT_MESSAGE", "student": kid_id, "message": "Homework question"},
                     format="json")
        mid = r.data["id"]
        self.assertEqual(c["omar"].post(f"/api/leave/{mid}/decide", {}, format="json").status_code, 400)  # needs a reply
        r = c["omar"].post(f"/api/leave/{mid}/decide", {"reply": "Page 42"}, format="json")
        self.assertEqual((r.data["status"], r.data["reply"]), ("ANSWERED", "Page 42"))
        self.assertEqual(dad.get("/api/leave").data["count"], 2)

        # Not allowed: writing for someone else's child, or to a teacher outside the class
        other = admin.post("/api/students", {"full_name": "Other", "admission_no": "O-1", "admission_date": "2026-04-01",
                                             "section": sec_b, "roll_number": "1"}, format="json").data["id"]
        self.assertEqual(dad.post("/api/leave", {"kind": "STUDENT_MESSAGE", "student": other, "message": "x"},
                                  format="json").status_code, 403)
        with schema_context(schema):
            from accounts.models import User

            stranger = str(User.objects.get(email="admin@cover-school.pk").id)
        self.assertEqual(dad.post("/api/leave", {"kind": "STUDENT_MESSAGE", "student": kid_id, "message": "x",
                                                 "recipient": stranger}, format="json").status_code, 403)
