"""Exam papers sent by teachers for composition (typing / printing): the Past Papers Vault.

A teacher either uploads pages (camera photos, gallery images, PDF, Word) or writes the paper in the
app's paper builder. Once sent, the paper is sealed: encrypted at rest and hidden from the teacher;
only the Admin (composition desk) can open, download and print it, and every access is logged.
"""
import uuid

from django.conf import settings
from django.db import models

from academics.models import AcademicSession, Section, StaffProfile, Subject

User = settings.AUTH_USER_MODEL


class Paper(models.Model):
    class Kind(models.TextChoices):
        UPLOAD = "UPLOAD", "Photos / files"
        COMPOSED = "COMPOSED", "Written in the app"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Sent for composition"
        IN_PROGRESS = "IN_PROGRESS", "Being composed"
        RETURNED = "RETURNED", "Returned for changes"
        READY = "READY", "Ready / printed"

    class ExamType(models.TextChoices):
        QUIZ = "QUIZ", "Quiz"
        MONTHLY = "MONTHLY", "Monthly test"
        MID_TERM = "MID_TERM", "Mid-term"
        FINAL = "FINAL", "Final term"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    teacher = models.ForeignKey(StaffProfile, on_delete=models.PROTECT, related_name="papers")
    session = models.ForeignKey(AcademicSession, on_delete=models.PROTECT)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    exam_type = models.CharField(max_length=10, choices=ExamType.choices, default=ExamType.MONTHLY)
    title = models.CharField(max_length=150, blank=True)
    exam_date = models.DateField(null=True, blank=True)
    total_marks = models.PositiveIntegerField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    # Written-in-app paper: JSON (sections and questions), encrypted.
    content_enc = models.TextField(blank=True)
    note_to_composer = models.TextField(blank=True)
    admin_note = models.TextField(blank=True, help_text="Why it was returned")
    # Final typed version uploaded by the composer, encrypted.
    composed_key = models.CharField(max_length=255, blank=True)
    composed_name = models.CharField(max_length=200, blank=True)
    composed_type = models.CharField(max_length=100, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    @property
    def editable_by_teacher(self):
        return self.status in (self.Status.DRAFT, self.Status.RETURNED)


class PaperPage(models.Model):
    """One uploaded page or file (photo, scan, PDF, Word), encrypted."""

    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="pages")
    order = models.PositiveSmallIntegerField(default=0)
    storage_key = models.CharField(max_length=255)
    original_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]


class PaperAccessLog(models.Model):
    class Action(models.TextChoices):
        VIEW = "VIEW"
        DOWNLOAD = "DOWNLOAD"
        PRINT = "PRINT"
        SUBMIT = "SUBMIT"
        START = "START"
        RETURN = "RETURN"
        UPLOAD_FINAL = "UPLOAD_FINAL"
        READY = "READY"

    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="access_log")
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=15, choices=Action.choices)
    detail = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at"]
