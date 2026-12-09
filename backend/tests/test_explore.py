"""Explore: the agency class-wise, section-wise and teacher-wise (Owner and Admin only).

Run:  python manage.py test tests
"""
from django.utils import timezone

from .base import ApiTestCase


class ExploreTest(ApiTestCase):
    def test_class_section_teacher_views_agree(self):
        school, console, owner, admin = self.school_with_admin("exp-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        sec = ids["section"]
        for n in (1, 2, 3):
            self.add_student(admin, ids, n, guardian=f"p{n}@mail.pk")
        tid = admin.post("/api/teachers", {"email": "t@exp.pk", "full_name": "Tee", "campus": ids["campus"],
                                           "assignments": [{"section": sec, "subject": ids["maths"]}]},
                         format="json").data["id"]
        self.accept("t@exp.pk", "Tee")
        admin.patch(f"/api/sections/{sec}", {"incharge": tid}, format="json")
        owner.patch("/api/attendance/settings", {"working_days": [0, 1, 2, 3, 4, 5, 6], "auto_timetable": False},
                    format="json")
        p1 = admin.post("/api/periods", {"number": 1, "name": "Period 1", "starts_at": "08:00", "ends_at": "08:45"},
                        format="json").data["id"]
        admin.post("/api/timetable", {"section": sec, "weekday": 0, "period": p1, "subject": ids["maths"],
                                      "teacher": tid, "notify": False}, format="json")
        t = self.school_client(schema, "t@exp.pk")
        sheet = t.get(f"/api/attendance/sheet?section={sec}").data
        statuses = ["PRESENT", "ABSENT", "LATE"]
        r = t.post("/api/attendance/sheet", {"section": sec, "entries": [
            {"enrollment": row["enrollment"], "status": statuses[i]} for i, row in enumerate(sheet["rows"])]},
            format="json")
        self.assertEqual(r.status_code, 200, r.content)
        month = timezone.localdate().strftime("%Y-%m")

        # ---- class-wise
        c = admin.get(f"/api/explore/classes?month={month}").data
        row = next(s for cl in c["classes"] for s in cl["sections"] if s["id"] == sec)
        self.assertEqual((row["students"], row["attendance"]["marked"], row["attendance"]["pct"]), (3, 3, 66.7))
        self.assertEqual((row["today"]["present"], row["incharge_name"], row["lectures_week"]), (2, "Tee", 1))
        # ---- section-wise (same numbers, per student)
        s = owner.get(f"/api/explore/sections/{sec}?month={month}").data
        self.assertEqual((s["stats"]["students"], s["stats"]["attendance"]["pct"]), (3, 66.7))
        self.assertEqual(s["stats"]["registers_submitted"], 1)
        self.assertEqual(sorted(x["attendance"]["absent"] for x in s["students"]), [0, 0, 1])
        self.assertEqual(s["subjects"][0]["teacher"], "Tee")
        # ---- teacher-wise
        tw = admin.get(f"/api/explore/teachers?month={month}").data["teachers"]
        me = next(x for x in tw if x["id"] == tid)
        self.assertEqual((me["lectures_week"], me["registers_submitted"], me["incharge_of"]), (1, 1, [s["label"]]))
        td = owner.get(f"/api/explore/teachers/{tid}?month={month}").data
        self.assertEqual((td["stats"]["students_taught"], td["sections"][0]["attendance_pct"]), (3, 66.7))
        self.assertEqual(len(td["timetable"]), 1)
        # ---- only the Owner and the Admin
        self.assertEqual(t.get("/api/explore/classes").status_code, 403)
        self.assertEqual(t.get(f"/api/explore/teachers/{tid}").status_code, 403)
