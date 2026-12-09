"""Exam papers: teachers send photos / files or write in the app; sealed, encrypted, composed by the Admin.

Run:  python manage.py test tests
"""
import os

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django_tenants.utils import schema_context

from notifications.models import MessageLog

from .base import ApiTestCase

PNG = b"\x89PNG\r\n\x1a\n" + b"page-one-pixels" * 50


class PapersTest(ApiTestCase):
    def test_upload_compose_seal_and_desk(self):
        school, console, owner, admin = self.school_with_admin("paper-school", plan="gold")
        schema = school["schema_name"]
        ids = self.academic_setup(admin)
        other = admin.post("/api/sections", {"class_level": ids["class"], "name": "B"}, format="json").data
        admin.post("/api/teachers", {"email": "t@paper.pk", "full_name": "T", "campus": ids["campus"],
                                     "assignments": [{"section": ids["section"], "subject": ids["maths"]}]}, format="json")
        self.accept("t@paper.pk")
        t = self.school_client(schema, "t@paper.pk")

        # Only classes the teacher teaches
        r = t.post("/api/papers", {"kind": "UPLOAD", "section": other["id"], "subject": ids["maths"],
                                   "exam_type": "MONTHLY"}, format="json")
        self.assertEqual(r.status_code, 403)
        r = t.post("/api/papers", {"kind": "UPLOAD", "section": ids["section"], "subject": ids["maths"],
                                   "exam_type": "MID_TERM", "title": "Algebra", "total_marks": 50,
                                   "duration_minutes": 90, "note_to_composer": "Two columns please"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        pid = r.data["id"]

        # Camera / gallery photos; other file types refused
        r = t.post(f"/api/papers/{pid}/pages", {"files": [SimpleUploadedFile("p1.png", PNG, content_type="image/png"),
                                                         SimpleUploadedFile("p2.png", PNG + b"2", content_type="image/png")]},
                   format="multipart")
        self.assertEqual((r.status_code, len(r.data["pages"])), (200, 2), r.content)
        bad = t.post(f"/api/papers/{pid}/pages", {"files": [SimpleUploadedFile("x.exe", b"MZ", content_type="application/x-msdownload")]},
                     format="multipart")
        self.assertEqual(bad.status_code, 400)
        page = r.data["pages"][0]
        self.assertEqual(t.get(f"/api/papers/{pid}/pages/{page['id']}/file").content, PNG)
        # Reorder pages
        r = t.post(f"/api/papers/{pid}/pages/order", {"ids": [r.data["pages"][1]["id"], page["id"]]}, format="json")
        self.assertEqual(r.data["pages"][0]["original_name"], "p2.png")

        # Encrypted on disk and never served as a plain file
        with schema_context(schema):
            from papers.models import PaperPage

            key = PaperPage.objects.get(pk=page["id"]).storage_key
        with open(os.path.join(settings.MEDIA_ROOT, key), "rb") as fh:
            self.assertNotIn(b"page-one-pixels", fh.read())
        self.assertEqual(admin.get(f"/api/files/{key}").status_code, 404)

        # The desk does not see drafts
        self.assertEqual(admin.get("/api/papers").data["count"], 0)

        # Send -> sealed for the teacher
        r = t.post(f"/api/papers/{pid}/submit")
        self.assertEqual((r.status_code, r.data["status"], r.data["sealed"]), (200, "SUBMITTED", True), r.content)
        d = t.get(f"/api/papers/{pid}").data
        self.assertNotIn("pages", d)
        self.assertEqual(t.get(f"/api/papers/{pid}/pages/{page['id']}/file").status_code, 403)
        self.assertEqual(t.patch(f"/api/papers/{pid}", {"title": "x"}, format="json").status_code, 403)
        self.assertEqual(t.delete(f"/api/papers/{pid}").status_code, 403)
        with schema_context(schema):
            self.assertTrue(MessageLog.objects.filter(template="paper_submitted").exists())

        # Composition desk: open (logged), start, return with a note
        d = admin.get(f"/api/papers/{pid}").data
        self.assertEqual(len(d["pages"]), 2)
        self.assertEqual(admin.get(f"/api/papers/{pid}/pages/{page['id']}/file?download=1").status_code, 200)
        self.assertEqual(t.post(f"/api/papers/{pid}/start").status_code, 403)  # teachers cannot
        self.assertEqual(admin.post(f"/api/papers/{pid}/start").data["status"], "IN_PROGRESS")
        self.assertEqual(admin.post(f"/api/papers/{pid}/return", {"note": ""}, format="json").status_code, 400)
        r = admin.post(f"/api/papers/{pid}/return", {"note": "Page 2 is blurry"}, format="json")
        self.assertEqual(r.data["status"], "RETURNED")

        # Returned: the teacher sees it again, fixes and re-sends
        d = t.get(f"/api/papers/{pid}").data
        self.assertEqual((d["admin_note"], len(d["pages"])), ("Page 2 is blurry", 2))
        t.post(f"/api/papers/{pid}/pages", {"files": [SimpleUploadedFile("p3.jpg", b"\xff\xd8 jpeg", content_type="image/jpeg")]},
               format="multipart")
        self.assertEqual(t.post(f"/api/papers/{pid}/submit").data["status"], "SUBMITTED")

        # Final typed version + ready
        docx = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        r = admin.post(f"/api/papers/{pid}/final", {"file": SimpleUploadedFile("algebra.docx", b"PK word", content_type=docx)},
                       format="multipart")
        self.assertEqual((r.status_code, r.data["composed_name"]), (200, "algebra.docx"), r.content)
        self.assertEqual(admin.get(f"/api/papers/{pid}/final/file").content, b"PK word")
        self.assertEqual(admin.post(f"/api/papers/{pid}/log", {"action": "PRINT"}, format="json").status_code, 200)
        self.assertEqual(admin.post(f"/api/papers/{pid}/ready").data["status"], "READY")
        with schema_context(schema):
            self.assertGreaterEqual(MessageLog.objects.filter(template="paper_status").count(), 3)
        actions = [a["action"] for a in admin.get(f"/api/papers/{pid}").data["access_log"]]
        for a in ("SUBMIT", "START", "RETURN", "UPLOAD_FINAL", "PRINT", "READY", "DOWNLOAD", "VIEW"):
            self.assertIn(a, actions)

        # ---- written in the app (paper builder)
        r = t.post("/api/papers", {"kind": "COMPOSED", "section": ids["section"], "subject": ids["maths"],
                                   "exam_type": "QUIZ", "title": "Quiz 1"}, format="json")
        qid = r.data["id"]
        self.assertEqual(t.post(f"/api/papers/{qid}/submit").status_code, 400)  # no questions yet
        content = {"sections": [
            {"title": "Section A: MCQs", "instructions": "Choose the correct answer.", "questions": [
                {"type": "MCQ", "text": "<b>2 + 2 = ?</b><script>steal()</script><img src=x onerror=alert(1)>",
                 "options": ["3", "4", "5", "6"], "marks": 1},
                {"type": "TRUE_FALSE", "text": "Zero is even.", "marks": 1}]},
            {"title": "Section B", "questions": [{"type": "LONG", "text": "Prove that the square root of two is irrational.", "marks": 8}]},
        ]}
        r = t.patch(f"/api/papers/{qid}", {"content": content}, format="json")
        self.assertEqual((r.status_code, r.data["total_marks"]), (200, 10), r.content)
        self.assertEqual(t.patch(f"/api/papers/{qid}", {"content": {"sections": [{"questions": [{"type": "ESSAY!"}]}]}},
                                 format="json").status_code, 400)
        with schema_context(schema):
            from papers.models import Paper

            self.assertNotIn("irrational", Paper.objects.get(pk=qid).content_enc)
        t.post(f"/api/papers/{qid}/submit")
        self.assertIsNone(t.get(f"/api/papers/{qid}").data.get("content"))
        c = admin.get(f"/api/papers/{qid}").data["content"]
        self.assertEqual(c["sections"][1]["questions"][0]["marks"], 8)
        self.assertEqual(c["sections"][0]["questions"][0]["text"], "<b>2 + 2 = ?</b>")  # script and img stripped

        # Plan feature: switched off -> the section is locked
        console.post(f"/api/console/schools/{school['id']}/overrides", {"extra_features": {"paper_vault": False}},
                     format="json")
        self.assertEqual(t.get("/api/papers").status_code, 403)
