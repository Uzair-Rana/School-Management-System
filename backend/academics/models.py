"""School schema: academic structure and the student lifecycle (blueprint 7.6, 11.2)."""
import uuid

from django.conf import settings
from django.db import models

User = settings.AUTH_USER_MODEL


class Campus(models.Model):
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return self.name


class ModuleVisibility(models.Model):
    class Level(models.TextChoices):
        PUBLIC = "PUBLIC"
        AUTH = "AUTH"
        RESTRICTED = "RESTRICTED"

    module = models.CharField(max_length=50, unique=True)  # admissions, results, notices, fee_structure
    level = models.CharField(max_length=20, choices=Level.choices, default=Level.RESTRICTED)
    allowed_roles = models.JSONField(default=list, blank=True)


class AcademicSession(models.Model):
    name = models.CharField(max_length=20, unique=True)  # "2026-2027"
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False)
    is_locked = models.BooleanField(default=False)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_current:
            AcademicSession.objects.exclude(pk=self.pk).filter(is_current=True).update(is_current=False)


class ClassLevel(models.Model):
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="classes")
    name = models.CharField(max_length=50)
    order = models.PositiveIntegerField(default=0, help_text="Used to find the next class on promotion")

    class Meta:
        ordering = ["campus", "order", "name"]
        unique_together = [("campus", "name")]

    def __str__(self):
        return self.name


class Section(models.Model):
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name="sections")
    name = models.CharField(max_length=20)
    shift = models.CharField(max_length=20, blank=True)  # MORNING, EVENING
    # Class in-charge (class teacher). Takes attendance when the Owner/Admin choose "class in-charge".
    incharge = models.ForeignKey("StaffProfile", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="incharge_of")

    class Meta:
        ordering = ["class_level", "name"]
        unique_together = [("class_level", "name")]

    def __str__(self):
        return f"{self.class_level.name}-{self.name}"


class Subject(models.Model):
    name = models.CharField(max_length=80, unique=True)
    code = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.name


class StaffProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="staff_profile")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT)
    base_salary = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    joined_on = models.DateField()
    qualifications = models.TextField(blank=True)
    # Timetable availability (part-time teachers etc.): weekdays off, and a daily lecture limit
    off_days = models.JSONField(default=list, blank=True, help_text="0 = Monday ... 6 = Sunday")
    max_per_day = models.PositiveSmallIntegerField(null=True, blank=True)

    def __str__(self):
        return str(self.user)


class TeacherAssignment(models.Model):
    """What the Admin assigns each teacher. Attendance permission is derived from this."""

    teacher = models.ForeignKey(StaffProfile, on_delete=models.CASCADE, related_name="assignments")
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE)
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="assignments")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    lessons_per_week = models.PositiveSmallIntegerField(null=True, blank=True,
                                                        help_text="Target lectures a week; empty = share evenly")

    class Meta:
        unique_together = [("teacher", "session", "section", "subject")]


class Student(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE"
        PASSED_OUT = "PASSED_OUT"
        TRANSFERRED = "TRANSFERRED"
        LEFT = "LEFT"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="student")
    full_name = models.CharField(max_length=150)
    admission_no = models.CharField(max_length=30, unique=True)
    # ID enrolled on the biometric device; the admission number is used when empty.
    biometric_id = models.CharField(max_length=30, blank=True, db_index=True)
    admission_date = models.DateField()
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    guardians = models.ManyToManyField(User, through="Guardianship", related_name="children")
    discipline_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.admission_no})"

    def current_enrollment(self):
        return self.enrollments.filter(session__is_current=True).select_related("section__class_level").first()


class Guardianship(models.Model):
    class Relation(models.TextChoices):
        FATHER = "FATHER"
        MOTHER = "MOTHER"
        GUARDIAN = "GUARDIAN"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="guardianships")
    guardian = models.ForeignKey(User, on_delete=models.CASCADE, related_name="guardianships")
    relation = models.CharField(max_length=20, choices=Relation.choices, default=Relation.GUARDIAN)
    receives_alerts = models.BooleanField(default=True)

    class Meta:
        unique_together = [("student", "guardian")]


class Enrollment(models.Model):
    """One row per student per session = the lifecycle. Promotion adds a new row and locks the old one."""

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE"
        PROMOTED = "PROMOTED"
        PASSED_OUT = "PASSED_OUT"
        TRANSFERRED = "TRANSFERRED"
        LEFT = "LEFT"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="enrollments")
    session = models.ForeignKey(AcademicSession, on_delete=models.PROTECT, related_name="enrollments")
    section = models.ForeignKey(Section, on_delete=models.PROTECT, related_name="enrollments")
    roll_number = models.CharField(max_length=30)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    is_locked = models.BooleanField(default=False)

    class Meta:
        unique_together = [("student", "session"), ("session", "section", "roll_number")]
        ordering = ["section", "roll_number"]

    def __str__(self):
        return f"{self.student.full_name} · {self.session} · {self.section}"


class Notice(models.Model):
    class Audience(models.TextChoices):
        ALL = "ALL"
        TEACHERS = "TEACHERS"
        PARENTS = "PARENTS"
        STUDENTS = "STUDENTS"

    title = models.CharField(max_length=150)
    body = models.TextField()
    audience = models.CharField(max_length=20, choices=Audience.choices, default=Audience.ALL)  # legacy
    # Who sees / receives it: any of PARENTS, TEACHERS, STUDENTS.
    audiences = models.JSONField(default=list, blank=True)
    sections = models.ManyToManyField(Section, blank=True, help_text="Empty = whole school")
    is_public = models.BooleanField(default=False, help_text="Shown on the public site")
    send_whatsapp = models.BooleanField(default=False)  # legacy
    # Extra delivery chosen by the Owner (in-app is always on): WHATSAPP, EMAIL, SMS.
    channels = models.JSONField(default=list, blank=True)
    recipient_count = models.PositiveIntegerField(default=0)
    messages_sent = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Period(models.Model):
    """The bell schedule: Period 1 07:45-08:30, Break, Period 2 ... Same for every class."""

    number = models.PositiveSmallIntegerField(unique=True, help_text="Order in the day; 1 is the first period")
    name = models.CharField(max_length=40)
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    is_break = models.BooleanField(default=False)
    days = models.JSONField(default=list, blank=True,
                            help_text="Weekdays this period runs (e.g. a short Friday); empty = every working day")

    class Meta:
        ordering = ["number"]

    def runs_on(self, weekday):
        return not self.days or int(weekday) in self.days

    def __str__(self):
        return self.name


class TimetableEntry(models.Model):
    """One cell of the timetable: this class, this weekday, this period -> subject + registered teacher."""

    WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="timetable")
    weekday = models.PositiveSmallIntegerField(help_text="0 = Monday ... 6 = Sunday")
    period = models.ForeignKey(Period, on_delete=models.CASCADE, related_name="entries")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    teacher = models.ForeignKey(StaffProfile, on_delete=models.PROTECT, related_name="timetable")
    room = models.CharField(max_length=40, blank=True)
    locked = models.BooleanField(default=False, help_text="Automatic filling and Rebuild never change it")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["weekday", "period__number"]
        unique_together = [("section", "weekday", "period")]

    def __str__(self):
        return f"{self.section} {self.WEEKDAYS[self.weekday]} {self.period}: {self.subject} ({self.teacher})"


class LiveVersion(models.Model):
    """A counter per topic (attendance, timetable, settings, notices). Every change bumps it; open
    dashboards poll /api/live and reload only what changed, so all devices stay up to date."""

    topic = models.CharField(max_length=30, unique=True)
    version = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class TeachingRecord(models.Model):
    """What a teacher was scheduled to teach on a given day - a snapshot of that day's timetable, so the
    teacher's history stays true even after the timetable is edited later."""

    date = models.DateField(db_index=True)
    teacher = models.ForeignKey(StaffProfile, on_delete=models.CASCADE, related_name="teaching_records")
    section = models.ForeignKey(Section, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    period = models.ForeignKey(Period, null=True, on_delete=models.SET_NULL)
    period_name = models.CharField(max_length=40)
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    room = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["date", "starts_at"]
        unique_together = [("date", "teacher", "period")]


class TeachingDay(models.Model):
    """Marks that a day's schedule has been snapshotted (even when nobody had lectures)."""

    date = models.DateField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Holiday(models.Model):
    """A day off for the whole agency. No attendance is due, registers are closed, and every screen shows it."""

    date = models.DateField(unique=True)
    name = models.CharField(max_length=120)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date}: {self.name}"
