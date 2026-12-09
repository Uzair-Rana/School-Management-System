"""Holidays (synced everywhere) and class setup: sections, subject teachers, timetable auto-fill.

Run:  python manage.py test tests
"""
from collections import Counter

from django.db.models import Count
from django.utils import timezone
from django_tenants.utils import schema_context

from .base import ApiTestCase


class HolidayAndClassSetupTest(ApiTestCase):
    def test_class_setup_autofill_and_holidays(self):
        school, console, owner, admin = self.school_with_admin("hol-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        owner.patch("/api/attendance/settings", {"working_days": [0, 1, 2, 3, 4, 5, 6]}, format="json")

        # ---- a new class comes with its sections, so it is ready for the timetable at once
        r = admin.post("/api/classes", {"campus": ids["campus"], "name": "Class 9", "order": 9, "sections": "A, B"},
                       format="json")
        self.assertEqual(r.status_code, 201, r.content)
        nine = {s["name"]: s["id"] for s in admin.get(f"/api/sections?class_level={r.data['id']}").data}
        self.assertEqual(set(nine), {"A", "B"})
        r = admin.post("/api/classes", {"campus": ids["campus"], "name": "Class 10", "order": 10}, format="json")
        self.assertEqual([s["name"] for s in admin.get(f"/api/sections?class_level={r.data['id']}").data], ["A"])

        # ---- subject teachers per class
        t = {}
        for name in ("ali", "sara"):
            t[name] = admin.post("/api/teachers", {"email": f"{name}@hol.pk", "full_name": name.title(),
                                                   "campus": ids["campus"]}, format="json").data["id"]
            self.accept(f"{name}@hol.pk", name.title())
        teacher = self.school_client(schema, "ali@hol.pk")
        url = f"/api/sections/{nine['A']}/teachers"
        self.assertEqual(teacher.put(url, {"pairs": []}, format="json").status_code, 403)
        self.assertEqual(admin.put(url, {"pairs": [{"subject": ids["maths"], "teacher": t["ali"]},
                                                   {"subject": ids["maths"], "teacher": t["sara"]}]},
                                   format="json").status_code, 400)  # one subject listed twice
        r = admin.put(url, {"pairs": [{"subject": ids["maths"], "teacher": t["ali"]},
                                      {"subject": ids["english"], "teacher": t["sara"]}]}, format="json")
        self.assertEqual([x["teacher_name"] for x in r.data], ["Sara", "Ali"])  # English, Mathematics

        # ---- auto-fill the timetable from subject teachers (needs the bell schedule)
        self.assertEqual(admin.post("/api/timetable/autofill", {"section": nine["A"]}, format="json").status_code, 400)
        for n in (1, 2):
            admin.post("/api/periods", {"number": n, "name": f"Period {n}", "starts_at": f"0{7 + n}:00",
                                        "ends_at": f"0{7 + n}:45"}, format="json")
        # Dynamic: adding the bell schedule filled 9-A by itself (7 days x 2 periods), subjects spread evenly
        week = admin.get(f"/api/timetable?section={nine['A']}").data
        self.assertEqual(len(week), 14)
        self.assertEqual(sorted(Counter(e["subject_name"] for e in week).values()), [7, 7])
        self.assertEqual(admin.post("/api/timetable/autofill", {"section": nine["A"]}, format="json").data["filled"], 0)
        # Class 9-B gets the same teachers: filled at once, never double booking them
        admin.put(f"/api/sections/{nine['B']}/teachers", {"pairs": [{"subject": ids["maths"], "teacher": t["ali"]},
                                                                    {"subject": ids["english"], "teacher": t["sara"]}]},
                  format="json")
        self.assertEqual(len(admin.get(f"/api/timetable?section={nine['B']}").data), 14)
        with schema_context(schema):
            from academics.models import TimetableEntry

            clashes = TimetableEntry.objects.values("teacher", "weekday", "period").annotate(n=Count("id")).filter(n__gt=1)
            self.assertFalse(clashes.exists())

        # ---- holiday today: synced everywhere
        today = timezone.localdate()
        admin.post("/api/students", {"full_name": "Kid", "admission_no": "K-1", "admission_date": "2026-04-01",
                                     "section": nine["A"], "roll_number": "1",
                                     "guardians": [{"full_name": "Dad", "relation": "FATHER", "email": "dad@mail.pk"}]},
                   format="json")
        admin.patch(f"/api/sections/{nine['A']}", {"incharge": t["ali"]}, format="json")
        self.assertEqual(teacher.post("/api/holidays", {"from_date": today.isoformat(), "name": "x"},
                                      format="json").status_code, 403)
        self.assertEqual(admin.post("/api/holidays", {"from_date": today.isoformat()}, format="json").status_code, 400)
        live0 = admin.get("/api/live").data["settings"]
        r = admin.post("/api/holidays", {"from_date": today.isoformat(), "to_date": today.isoformat(),
                                         "name": "Iqbal Day", "announce": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertGreater(admin.get("/api/live").data["settings"], live0)
        self.assertEqual(teacher.get("/api/attendance/my-sections").data, [])
        r = teacher.post("/api/attendance/sheet", {"section": nine["A"], "entries": []}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("holiday", str(r.data))
        reg = teacher.get(f"/api/attendance/register?section={nine['A']}").data
        self.assertIsNone(reg["editable_date"])
        self.assertIn("holiday", reg["not_editable_reason"])
        self.assertNotIn(today.isoformat(), reg["days"])
        self.assertEqual(teacher.get("/api/timetable/today").data["holiday"], "Iqbal Day")
        summary = admin.get("/api/attendance/summary").data
        self.assertEqual((summary["holiday"], summary["totals"]["registers_expected"]), ("Iqbal Day", 0))
        self.accept("dad@mail.pk", "Dad")
        dad = self.school_client(schema, "dad@mail.pk")
        self.assertEqual(dad.get("/api/school").data["attendance"]["holiday_today"], "Iqbal Day")
        self.assertEqual(dad.get("/api/notices").data["results"][0]["title"], "Holiday: Iqbal Day")
        hist = teacher.get("/api/attendance/history").data
        self.assertEqual(next(d for d in hist["days"] if d["date"] == today)["holiday"], "Iqbal Day")

        # ---- remove it: school day again
        self.assertEqual(admin.post("/api/holidays/remove", {"name": "Iqbal Day"}, format="json").data["removed"], 1)
        self.assertTrue(teacher.get(f"/api/attendance/register?section={nine['A']}").data["editable_date"])


class WeekEditorTest(ApiTestCase):
    def test_save_whole_week_split_between_teachers(self):
        school, console, owner, admin = self.school_with_admin("week-school", plan="gold")
        ids = self.academic_setup(admin)
        sec = ids["section"]
        sec_b = admin.post("/api/sections", {"class_level": ids["class"], "name": "B"}, format="json").data["id"]
        t = {}
        for name in ("ali", "sara"):
            t[name] = admin.post("/api/teachers", {"email": f"{name}@wk.pk", "full_name": name.title(),
                                                   "campus": ids["campus"]}, format="json").data["id"]
            self.accept(f"{name}@wk.pk", name.title())
        p1 = admin.post("/api/periods", {"number": 1, "name": "Period 1", "starts_at": "08:00", "ends_at": "08:45"},
                        format="json").data["id"]
        brk = admin.post("/api/periods", {"number": 2, "name": "Break", "starts_at": "08:45", "ends_at": "09:00",
                                          "is_break": True}, format="json").data["id"]
        # Ali: Maths Mon-Tue; Sara: English Wed-Fri — one save
        cells = [{"weekday": d, "period": p1, "subject": ids["maths"], "teacher": t["ali"]} for d in (0, 1)] + \
                [{"weekday": d, "period": p1, "subject": ids["english"], "teacher": t["sara"]} for d in (2, 3, 4)]
        r = admin.post("/api/timetable/week", {"section": sec, "cells": cells}, format="json")
        self.assertEqual((r.status_code, r.data["changed"]), (200, 5), r.content)
        week = {e["weekday"]: e["teacher_name"] for e in admin.get(f"/api/timetable?section={sec}").data}
        self.assertEqual(week, {0: "Ali", 1: "Ali", 2: "Sara", 3: "Sara", 4: "Sara"})
        # 5-B: Ali on Monday clashes, and a break cell -> nothing saved, both reported
        r = admin.post("/api/timetable/week", {"section": sec_b, "cells": [
            {"weekday": 0, "period": p1, "subject": ids["maths"], "teacher": t["ali"]},
            {"weekday": 1, "period": brk, "subject": ids["maths"], "teacher": t["sara"]},
            {"weekday": 5, "period": p1, "subject": ids["maths"], "teacher": t["sara"]}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.data["cells"]), {f"0-{p1}", f"1-{brk}"})
        self.assertEqual(admin.get(f"/api/timetable?section={sec_b}").data, [])
        # Removing cells: leave only Monday
        r = admin.post("/api/timetable/week", {"section": sec, "cells": cells[:1]}, format="json")
        self.assertEqual(r.data["changed"], 4)
        self.assertEqual(len(admin.get(f"/api/timetable?section={sec}").data), 1)



class DynamicTimetableTest(ApiTestCase):
    def test_timetable_follows_setup_changes(self):
        school, console, owner, admin = self.school_with_admin("dyn-school", plan="gold")
        ids = self.academic_setup(admin)
        sec = ids["section"]
        owner.patch("/api/attendance/settings", {"working_days": [0, 1, 2, 3, 4]}, format="json")
        t = {}
        for name in ("ali", "sara", "omar"):
            t[name] = admin.post("/api/teachers", {"email": f"{name}@dyn.pk", "full_name": name.title(),
                                                   "campus": ids["campus"]}, format="json").data["id"]
            self.accept(f"{name}@dyn.pk", name.title())
        admin.post("/api/periods", {"number": 1, "name": "Period 1", "starts_at": "08:00", "ends_at": "08:45"},
                   format="json")
        week = lambda: admin.get(f"/api/timetable?section={sec}").data  # noqa: E731
        self.assertEqual(week(), [])  # no subject teachers yet: nothing to place

        # 1. Subject teachers saved -> the week fills (5 days x 1 period)
        admin.put(f"/api/sections/{sec}/teachers", {"pairs": [{"subject": ids["maths"], "teacher": t["ali"]},
                                                              {"subject": ids["english"], "teacher": t["sara"]}]},
                  format="json")
        self.assertEqual(len(week()), 5)
        # 2. A new period -> filled for the class
        admin.post("/api/periods", {"number": 2, "name": "Period 2", "starts_at": "08:45", "ends_at": "09:30"},
                   format="json")
        self.assertEqual(len(week()), 10)
        # 3. Saturday becomes a working day -> filled
        owner.patch("/api/attendance/settings", {"working_days": [0, 1, 2, 3, 4, 5]}, format="json")
        self.assertEqual(len(week()), 12)
        # 4. English moves from Sara to Omar -> her lectures in this class move to him
        admin.put(f"/api/sections/{sec}/teachers", {"pairs": [{"subject": ids["maths"], "teacher": t["ali"]},
                                                              {"subject": ids["english"], "teacher": t["omar"]}]},
                  format="json")
        names = {e["teacher_name"] for e in week() if e["subject_name"] == "English"}
        self.assertEqual(names, {"Omar"})
        # 5. Automatic filling off -> a new period stays empty until the Admin fills it
        owner.patch("/api/attendance/settings", {"auto_timetable": False}, format="json")
        admin.post("/api/periods", {"number": 3, "name": "Period 3", "starts_at": "09:30", "ends_at": "10:15"},
                   format="json")
        self.assertEqual(len(week()), 12)
        r = admin.post("/api/timetable/autofill", {"all": True}, format="json")
        self.assertEqual((r.data["filled"], len(week())), (6, 18))


class TimetableOptionsTest(ApiTestCase):
    def test_targets_short_days_availability_lock_and_copy(self):
        school, console, owner, admin = self.school_with_admin("opt-school", plan="gold")
        ids = self.academic_setup(admin)
        sec = ids["section"]
        sec_b = admin.post("/api/sections", {"class_level": ids["class"], "name": "B"}, format="json").data["id"]
        owner.patch("/api/attendance/settings", {"working_days": [0, 1, 2, 3, 4]}, format="json")
        t = {}
        for name in ("ali", "sara", "omar", "hina"):
            t[name] = admin.post("/api/teachers", {"email": f"{name}@opt.pk", "full_name": name.title(),
                                                   "campus": ids["campus"]}, format="json").data["id"]
            self.accept(f"{name}@opt.pk", name.title())
        p = [admin.post("/api/periods", {"number": n, "name": f"Period {n}", "starts_at": f"0{7 + n}:00",
                                         "ends_at": f"0{7 + n}:45"}, format="json").data["id"] for n in (1, 2)]
        week = lambda s=sec: admin.get(f"/api/timetable?section={s}").data  # noqa: E731

        # 1. Teacher availability: Ali is off on Fridays and teaches at most 1 lecture a day
        r = admin.put("/api/timetable/availability", {"teacher": t["ali"], "off_days": [4], "max_per_day": 1},
                      format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(next(x for x in r.data["teachers"] if x["id"] == t["ali"])["off_days"], [4])
        # 2. Lessons per week: Maths (Ali) 4, English (Sara) the rest -> 10 slots
        admin.put(f"/api/sections/{sec}/teachers", {"pairs": [
            {"subject": ids["maths"], "teacher": t["ali"], "lessons_per_week": 4},
            {"subject": ids["english"], "teacher": t["sara"]}]}, format="json")
        w = week()
        self.assertEqual(len(w), 10)
        maths = [e for e in w if e["subject_name"] == "Mathematics"]
        self.assertEqual(len(maths), 4)
        self.assertNotIn(4, [e["weekday"] for e in maths])                     # never on his day off
        self.assertEqual(len({e["weekday"] for e in maths}), 4)                # never twice a day
        # manual edits obey availability too
        fri = next(e for e in w if e["weekday"] == 4)
        r = admin.patch(f"/api/timetable/{fri['id']}", {"section": sec, "weekday": 4, "period": fri["period"],
                                                        "subject": ids["maths"], "teacher": t["ali"]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("off on Fridays", str(r.data))

        # 3. Short Friday: Period 2 stops running on Fridays -> its Friday lectures go away
        admin.patch(f"/api/periods/{p[1]}", {"days": [0, 1, 2, 3]}, format="json")
        self.assertEqual(len(week()), 9)
        self.assertFalse(any(e["weekday"] == 4 and e["period"] == p[1] for e in week()))

        # 4. Lock a lecture; Rebuild keeps it
        mon1 = next(e for e in week() if e["weekday"] == 0 and e["period"] == p[0])
        cells = [{"weekday": e["weekday"], "period": e["period"], "subject": e["subject"], "teacher": e["teacher"],
                  "locked": e["id"] == mon1["id"]} for e in week()]
        self.assertEqual(admin.post("/api/timetable/week", {"section": sec, "cells": cells}, format="json").status_code, 200)
        admin.post("/api/timetable/autofill", {"section": sec, "overwrite": True}, format="json")
        kept = next(e for e in week() if e["weekday"] == 0 and e["period"] == p[0])
        self.assertEqual((kept["id"], kept["locked"]), (mon1["id"], True))

        # 5. Copy 5-A's pattern to 5-B, taught by 5-B's own teachers
        self.assertEqual(admin.post("/api/timetable/copy", {"from_section": sec, "section": sec_b},
                                    format="json").status_code, 400)  # 5-B has no subject teachers yet
        owner.patch("/api/attendance/settings", {"auto_timetable": False}, format="json")
        admin.put(f"/api/sections/{sec_b}/teachers", {"pairs": [{"subject": ids["maths"], "teacher": t["omar"]},
                                                                {"subject": ids["english"], "teacher": t["hina"]}]},
                  format="json")
        r = admin.post("/api/timetable/copy", {"from_section": sec, "section": sec_b}, format="json")
        self.assertEqual((r.data["placed"], r.data["skipped"]), (9, []))
        pattern = lambda s: sorted((e["weekday"], e["period"], e["subject_name"]) for e in week(s))  # noqa: E731
        self.assertEqual(pattern(sec_b), pattern(sec))
        self.assertEqual({e["teacher_name"] for e in week(sec_b)}, {"Omar", "Hina"})

        # 6. Deleting a period removes its lectures everywhere
        self.assertEqual(admin.delete(f"/api/periods/{p[1]}").status_code, 204)
        self.assertFalse(any(e["period"] == p[1] for e in week() + week(sec_b)))


class SectionRenameTest(ApiTestCase):
    def test_rename_section_everywhere(self):
        school, console, owner, admin = self.school_with_admin("ren-school", plan="gold")
        ids = self.academic_setup(admin)
        sec = ids["section"]
        self.add_student(admin, ids, 1, guardian="p1@mail.pk")
        b = admin.post("/api/sections", {"class_level": ids["class"], "name": "B"}, format="json").data["id"]
        teacher = admin.post("/api/teachers", {"email": "t@ren.pk", "full_name": "Tee", "campus": ids["campus"]},
                             format="json").data["id"]
        self.accept("t@ren.pk", "Tee")
        p1 = admin.post("/api/periods", {"number": 1, "name": "Period 1", "starts_at": "08:00", "ends_at": "08:45"},
                        format="json").data["id"]
        admin.post("/api/timetable", {"section": sec, "weekday": 0, "period": p1, "subject": ids["maths"],
                                      "teacher": teacher, "notify": False}, format="json")
        label = admin.get(f"/api/sections/{sec}").data["label"]
        cls = label.rsplit("-", 1)[0]

        live0 = admin.get("/api/live").data["timetable"]
        r = admin.patch(f"/api/sections/{sec}", {"name": "  Blue  "}, format="json")
        self.assertEqual((r.status_code, r.data["name"], r.data["label"]), (200, "Blue", f"{cls}-Blue"), r.content)
        self.assertGreater(admin.get("/api/live").data["timetable"], live0)  # open screens refresh
        self.assertEqual(admin.get(f"/api/timetable?section={sec}").data[0]["section_label"], f"{cls}-Blue")
        self.assertEqual(admin.patch(f"/api/sections/{b}", {"name": "blue"}, format="json").status_code, 400)  # duplicate
        self.assertEqual(admin.patch(f"/api/sections/{b}", {"name": "   "}, format="json").status_code, 400)
        teacher_client = self.school_client(school["schema_name"], "t@ren.pk")
        self.assertEqual(teacher_client.patch(f"/api/sections/{b}", {"name": "X"}, format="json").status_code, 403)
        # a section with students cannot be deleted; an empty one can
        self.assertEqual(admin.delete(f"/api/sections/{sec}").status_code, 400)
        self.assertEqual(admin.delete(f"/api/sections/{b}").status_code, 204)
