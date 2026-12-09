"""The Owner's attendance method (online / biometric / both) and how it applies everywhere.

Run:  python manage.py test tests
"""
from datetime import datetime, time, timedelta

from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework.test import APIClient

from attendance.models import AttendanceLog

from .base import ApiTestCase


class AttendanceSettingsTest(ApiTestCase):
    def setup_school(self, plan="gold"):
        school, console, owner, admin = self.school_with_admin("att-school", plan=plan)
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        s1 = self.add_student(admin, ids, 1)
        s2 = self.add_student(admin, ids, 2, guardian="p2@mail.pk")
        admin.post("/api/teachers", {"email": "t@att.pk", "full_name": "T", "campus": ids["campus"],
                                     "assignments": [{"section": ids["section"], "subject": ids["maths"]}]},
                   format="json")
        self.accept("t@att.pk")
        teacher = self.school_client(schema, "t@att.pk")
        return school, console, owner, admin, teacher, ids, s1, s2

    def test_owner_sets_method_and_everything_follows(self):
        school, console, owner, admin, teacher, ids, s1, s2 = self.setup_school("gold")
        schema = school["schema_name"]

        # Default: online. Everyone can read the setting; only the Owner can change it.
        self.assertEqual(teacher.get("/api/attendance/settings").data["method"], "ONLINE")
        self.assertEqual(owner.get("/api/school").data["attendance"]["method"], "ONLINE")
        self.assertEqual(teacher.patch("/api/attendance/settings", {"method": "BIOMETRIC"}, format="json").status_code, 403)
        # Owner and Admin share the same settings: a change by one is what the other sees
        r = admin.patch("/api/attendance/settings", {"notify_late": True}, format="json")
        self.assertEqual((r.status_code, r.data["updated_by_name"]), (200, "Admin (admin)"), r.content)
        self.assertTrue(owner.get("/api/attendance/settings").data["notify_late"])
        owner.patch("/api/attendance/settings", {"notify_late": False}, format="json")
        self.assertFalse(admin.get("/api/attendance/settings").data["notify_late"])
        self.assertEqual(owner.patch("/api/attendance/settings", {"method": "NOPE"}, format="json").status_code, 400)
        self.assertEqual(owner.patch("/api/attendance/settings", {"working_days": []}, format="json").status_code, 400)

        # Devices: Owner registers one, gets its token once
        r = owner.post("/api/attendance/devices", {"name": "Main gate", "location": "Front"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        token = r.data["token"]
        self.assertEqual(teacher.post("/api/attendance/devices", {"name": "x"}, format="json").status_code, 403)
        self.assertEqual(len(admin.get("/api/attendance/devices").data["devices"]), 1)

        # Online: device punches are refused
        dev = APIClient()
        dev.credentials(HTTP_X_DEVICE_TOKEN=token, HTTP_X_SCHOOL=schema)
        today = timezone.localdate()
        punch = lambda pid, hh, mm: {"person_id": pid, "time": datetime.combine(today, time(hh, mm)).isoformat()}
        self.assertEqual(dev.post("/api/attendance/punches", {"punches": [punch("ADM-1", 7, 40)]},
                                  format="json").status_code, 409)

        # Owner switches to BIOMETRIC with time rules
        r = owner.patch("/api/attendance/settings", {"method": "BIOMETRIC", "school_starts_at": "07:45",
                                                     "late_after_minutes": 10, "half_day_after": "10:00",
                                                     "absent_after": "11:00",
                                                     "working_days": [0, 1, 2, 3, 4, 5, 6]}, format="json")
        self.assertEqual((r.status_code, r.data["method"]), (200, "BIOMETRIC"), r.content)
        self.assertEqual(teacher.get("/api/school").data["attendance"]["method"], "BIOMETRIC")

        # Teachers can no longer mark; the register is read-only
        sheet = teacher.get(f"/api/attendance/sheet?section={ids['section']}").data
        self.assertFalse(sheet["editable"])
        self.assertEqual(sheet["method"], "BIOMETRIC")
        r = teacher.post("/api/attendance/sheet", {"section": ids["section"], "entries": [
            {"enrollment": sheet["rows"][0]["enrollment"], "status": "PRESENT"}]}, format="json")
        self.assertEqual(r.status_code, 403)

        # Device punches become attendance by the time rules; repeats and unknown IDs are reported
        r = dev.post("/api/attendance/punches", {"punches": [punch("ADM-1", 8, 20), punch("ADM-1", 8, 25),
                                                             punch("NOBODY", 7, 30)]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["recorded"], r.data["duplicates"], r.data["unknown_ids"]), (1, 1, ["NOBODY"]))
        with schema_context(schema):
            log = AttendanceLog.objects.get(enrollment__student_id=s1["id"], date=today)
            self.assertEqual((log.status, log.source, log.check_in.strftime("%H:%M")), ("LATE", "BIOMETRIC", "08:20"))

            # Cut-off passes: the student with no punch is marked absent (and parents alerted)
            from attendance.services import close_biometric_day

            self.assertEqual(close_biometric_day(today, now=timezone.make_aware(datetime.combine(today, time(10, 0)))), 0)
            self.assertEqual(close_biometric_day(today, now=timezone.make_aware(datetime.combine(today, time(11, 5)))), 1)
            absent = AttendanceLog.objects.get(enrollment__student_id=s2["id"], date=today)
            self.assertEqual((absent.status, absent.alert_sent), ("ABSENT", True))
            # an older teacher record does not count under BIOMETRIC
            from academics.models import Enrollment

            AttendanceLog.objects.create(enrollment=Enrollment.objects.get(student_id=s2["id"]),
                                         date=today - timedelta(days=1), status="PRESENT", source="TEACHER")

        # Counts everywhere use device records only
        board = owner.get("/api/analytics/board").data
        self.assertEqual(board["attendance_method"], "BIOMETRIC")
        self.assertEqual(board["kpis"]["attendance_rate"], 50.0)  # 1 late (present) + 1 absent, teacher row ignored
        self.assertNotIn("attendance_by_source", {d["key"] for d in board["datasets"]})
        self.assertEqual(admin.get(f"/api/attendance/student/{s2['id']}").data["summary"]["total"], 1)

        # Teacher can request a correction of a device record (if the Owner allows it)
        r = teacher.post("/api/attendance/corrections", {"log": log.id, "new_status": "PRESENT", "reason": "Device queue"},
                         format="json")
        self.assertEqual(r.status_code, 201, r.content)
        owner.patch("/api/attendance/settings", {"teachers_can_correct": False}, format="json")
        r = teacher.post("/api/attendance/corrections", {"log": absent.id, "new_status": "LEAVE", "reason": "x"},
                         format="json")
        self.assertEqual(r.status_code, 403)

        # HYBRID: teachers mark again; both sources count; the board offers the source switch
        owner.patch("/api/attendance/settings", {"method": "HYBRID", "teachers_can_correct": True}, format="json")
        sheet = teacher.get(f"/api/attendance/sheet?section={ids['section']}").data
        self.assertTrue(sheet["editable"])
        self.assertEqual({r["source"] for r in sheet["rows"]}, {"BIOMETRIC"})
        board = owner.get("/api/analytics/board").data
        self.assertIn("attendance_by_source", {d["key"] for d in board["datasets"]})
        self.assertEqual(admin.get(f"/api/attendance/student/{s2['id']}").data["summary"]["total"], 2)

        # Removing the device stops its punches
        dev_id = owner.get("/api/attendance/devices").data["devices"][0]["id"]
        self.assertEqual(owner.delete(f"/api/attendance/devices/{dev_id}").status_code, 204)
        self.assertEqual(dev.post("/api/attendance/punches", {"punches": []}, format="json").status_code, 401)

    def test_basic_plan_is_online_only(self):
        school, console, owner, admin, teacher, ids, s1, s2 = self.setup_school("basic")
        r = owner.patch("/api/attendance/settings", {"method": "BIOMETRIC"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(owner.get("/api/attendance/settings").data["biometric_allowed"])
        self.assertEqual(owner.post("/api/attendance/devices", {"name": "Gate"}, format="json").status_code, 403)
        # Owner still controls the other settings on any plan
        r = owner.patch("/api/attendance/settings", {"notify_late": True, "school_starts_at": "08:00"}, format="json")
        self.assertEqual((r.status_code, r.data["school_starts_at"]), (200, "08:00:00"))
        # Owner edits fee settings and alert channels from Settings
        self.assertEqual(owner.patch("/api/fees/settings", {"late_fee_amount": "250"}, format="json").status_code, 200)
        pref = owner.get("/api/alert-preferences").data[0]
        self.assertEqual(owner.patch(f"/api/alert-preferences/{pref['id']}", {"channel": "EMAIL"},
                                     format="json").status_code, 200)


class AnnouncementTest(ApiTestCase):
    def test_owner_announcement_reaches_parents_teachers_students(self):
        from notifications.models import MessageLog

        school, console, owner, admin = self.school_with_admin("ann-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        r = admin.post("/api/students", {
            "full_name": "Older Kid", "admission_no": "OK-1", "admission_date": "2026-04-01",
            "section": ids["section"], "roll_number": "1", "email": "kid@student.pk",
            "guardians": [{"full_name": "Dad", "relation": "FATHER", "email": "dad@mail.pk", "phone": "03001112233"}],
        }, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        admin.post("/api/teachers", {"email": "t@ann.pk", "full_name": "T", "campus": ids["campus"],
                                     "assignments": [{"section": ids["section"], "subject": ids["maths"]}]},
                   format="json")
        for e in ("dad@mail.pk", "kid@student.pk", "t@ann.pk"):
            self.accept(e)

        self.assertEqual(owner.post("/api/notices", {"title": "x", "body": "y", "audiences": []},
                                    format="json").status_code, 400)
        r = owner.post("/api/notices", {"title": "Sports day", "body": "Friday 9 am", "audiences":
                                        ["PARENTS", "TEACHERS", "STUDENTS"], "channels": ["WHATSAPP", "EMAIL"]},
                       format="json")
        self.assertEqual(r.status_code, 201, r.content)
        n = owner.get("/api/notices").data["results"][0]
        self.assertEqual((n["recipient_count"], n["messages_sent"]), (3, 6))
        with schema_context(schema):
            self.assertEqual(MessageLog.objects.filter(template="notice").count(), 6)
        for e in ("dad@mail.pk", "kid@student.pk", "t@ann.pk"):
            self.assertEqual(self.school_client(schema, e).get("/api/notices").data["count"], 1, e)

        # Teachers-only notice is invisible to parents and students
        owner.post("/api/notices", {"title": "Staff meeting", "body": "1:30", "audiences": ["TEACHERS"]},
                   format="json")
        self.assertEqual(self.school_client(schema, "dad@mail.pk").get("/api/notices").data["count"], 1)
        self.assertEqual(self.school_client(schema, "t@ann.pk").get("/api/notices").data["count"], 2)

        # School hours: set by the Owner, visible to everyone through /api/school
        owner.patch("/api/attendance/settings", {"school_starts_at": "08:00", "school_ends_at": "14:00"}, format="json")
        info = self.school_client(schema, "dad@mail.pk").get("/api/school").json()["attendance"]
        self.assertEqual((info["school_starts_at"], info["school_ends_at"]), ("08:00:00", "14:00:00"))


class MessagePrivacyTest(ApiTestCase):
    def test_whatsapp_and_sms_privacy_rules(self):
        from notifications.models import MessageLog

        school, console, owner, admin = self.school_with_admin("priv-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        admin.post("/api/students", {
            "full_name": "Kid", "admission_no": "K-1", "admission_date": "2026-04-01", "section": ids["section"],
            "roll_number": "1", "email": "kid@student.pk",
            "guardians": [{"full_name": "Dad", "relation": "FATHER", "email": "dad@mail.pk", "phone": "03001112233"}],
        }, format="json")
        admin.post("/api/teachers", {"email": "t@priv.pk", "full_name": "T", "phone": "03009998887",
                                     "campus": ids["campus"]}, format="json")
        for e in ("dad@mail.pk", "kid@student.pk", "t@priv.pk"):
            self.accept(e)
        pols = {p["channel"]: p for p in owner.get("/api/channel-policies").data}
        self.assertEqual(set(pols), {"WHATSAPP", "SMS", "EMAIL"})
        dad_id = next(u["id"] for u in owner.get("/api/users?role=PARENT").data["results"])

        # Owner and Admin share message privacy; parents cannot touch it
        parent = self.school_client(schema, "dad@mail.pk")
        self.assertEqual(parent.patch(f"/api/channel-policies/{pols['WHATSAPP']['id']}", {"mode": "EVERYONE"},
                                      format="json").status_code, 403)
        r = admin.patch(f"/api/channel-policies/{pols['EMAIL']['id']}", {"enabled": False}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(next(p for p in owner.get("/api/channel-policies").data if p["channel"] == "EMAIL")["enabled"])
        owner.patch(f"/api/channel-policies/{pols['EMAIL']['id']}", {"enabled": True}, format="json")
        self.assertTrue(next(p for p in admin.get("/api/channel-policies").data if p["channel"] == "EMAIL")["enabled"])
        # WhatsApp: only teachers (like "only share with" on WhatsApp status)
        r = owner.patch(f"/api/channel-policies/{pols['WHATSAPP']['id']}", {"mode": "GROUPS", "groups": ["TEACHERS"]},
                        format="json")
        self.assertEqual((r.status_code, r.data["reach"]["TEACHERS"], r.data["reach"]["PARENTS"]), (200, 1, 0), r.content)
        self.assertEqual(owner.patch(f"/api/channel-policies/{pols['WHATSAPP']['id']}", {"groups": ["ALIENS"]},
                                     format="json").status_code, 400)

        owner.post("/api/notices", {"title": "A", "body": "b", "audiences": ["PARENTS", "TEACHERS", "STUDENTS"],
                                    "channels": ["WHATSAPP"]}, format="json")
        with schema_context(schema):
            wa = MessageLog.objects.filter(template="notice", channel="WHATSAPP")
            self.assertEqual(list(wa.values_list("to_number", flat=True)), ["03009998887"])  # the teacher only

        # SMS: everyone except Dad, and send every notice automatically (even the Admin's)
        r = owner.patch(f"/api/channel-policies/{pols['SMS']['id']}", {"mode": "EXCEPT", "people": [dad_id],
                                                                        "auto_send_notices": True}, format="json")
        self.assertEqual(r.data["people_detail"][0]["id"], dad_id)
        r = admin.post("/api/notices", {"title": "Holiday", "body": "Friday off",
                                        "audiences": ["PARENTS", "TEACHERS", "STUDENTS"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        n = admin.get("/api/notices").data["results"][0]
        self.assertEqual(n["channels"], ["SMS"])
        with schema_context(schema):
            sms = MessageLog.objects.filter(template="notice", channel="SMS").exclude(status="SKIPPED")
            self.assertEqual(list(sms.values_list("to_number", flat=True)), ["03009998887"])  # Dad excluded

            # An absence alert to Dad cannot go by WhatsApp (parents excluded) -> falls back to email
            from accounts.models import User
            from notifications.services import notify

            m = notify("absent_alert", {"student": "Kid"}, user=User.objects.get(email="dad@mail.pk"), channel="WHATSAPP")
            self.assertEqual(m.channel, "EMAIL")


class MultiChannelAlertTest(ApiTestCase):
    def test_alert_goes_out_on_every_chosen_channel(self):
        from notifications.models import MessageLog

        school, console, owner, admin = self.school_with_admin("multi-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        self.add_student(admin, ids, 1)  # guardian parent@mail.pk with phone 03001112233
        admin.post("/api/teachers", {"email": "t@multi.pk", "full_name": "T", "campus": ids["campus"],
                                     "assignments": [{"section": ids["section"], "subject": ids["maths"]}]},
                   format="json")
        self.accept("t@multi.pk")
        teacher = self.school_client(schema, "t@multi.pk")

        pref = next(p for p in owner.get("/api/alert-preferences").data if p["template"] == "absent_alert")
        self.assertEqual(pref["channels"], ["WHATSAPP"])
        url = f"/api/alert-preferences/{pref['id']}"
        self.assertEqual(teacher.patch(url, {"channels": ["SMS"]}, format="json").status_code, 403)
        # Admin switches the alert off -> it is off for the Owner too, and back on
        self.assertEqual(admin.patch(url, {"enabled": False}, format="json").status_code, 200)
        self.assertFalse(next(p for p in owner.get("/api/alert-preferences").data if p["template"] == "absent_alert")["enabled"])
        owner.patch(url, {"enabled": True}, format="json")
        self.assertTrue(next(p for p in admin.get("/api/alert-preferences").data if p["template"] == "absent_alert")["enabled"])
        self.assertEqual(owner.patch(url, {"channels": []}, format="json").status_code, 400)
        r = owner.patch(url, {"channels": ["WHATSAPP", "SMS", "PUSH", "SMS"]}, format="json")
        self.assertEqual((r.status_code, r.data["channels"]), (200, ["WHATSAPP", "SMS", "PUSH"]), r.content)

        sheet = teacher.get(f"/api/attendance/sheet?section={ids['section']}").data
        teacher.post("/api/attendance/sheet", {"section": ids["section"], "entries": [
            {"enrollment": sheet["rows"][0]["enrollment"], "status": "ABSENT"}]}, format="json")
        with schema_context(schema):
            sent = sorted(MessageLog.objects.filter(template="absent_alert").values_list("channel", flat=True))
            self.assertEqual(sent, ["PUSH", "SMS", "WHATSAPP"])

            # WhatsApp falling back to email does not send the same email twice
            from accounts.models import User
            from notifications.services import notify

            owner_pref_url = url
        owner.patch(owner_pref_url, {"channels": ["WHATSAPP", "EMAIL"]}, format="json")
        console.post(f"/api/console/schools/{school['id']}/overrides", {"extra_features": {"whatsapp_month": 0}},
                     format="json")
        with schema_context(schema):
            MessageLog.objects.all().delete()
            notify("absent_alert", {"student": "x"}, user=User.objects.get(email="parent@mail.pk"))
            self.assertEqual(list(MessageLog.objects.values_list("channel", flat=True)), ["EMAIL"])
