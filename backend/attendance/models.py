"""School schema: attendance (blueprint 7.1). Only teachers mark, only for their own sections."""
from django.conf import settings
from django.db import models

from academics.models import Enrollment

User = settings.AUTH_USER_MODEL


class AttendanceStatus(models.TextChoices):
    PRESENT = "PRESENT"
    LATE = "LATE"
    HALF_DAY = "HALF_DAY"
    ABSENT = "ABSENT"
    LEAVE = "LEAVE"


class AttendanceLog(models.Model):
    class Source(models.TextChoices):
        TEACHER = "TEACHER"
        BIOMETRIC = "BIOMETRIC"

    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="attendance")
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=10, choices=AttendanceStatus.choices)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.TEACHER)
    marked_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    marked_at = models.DateTimeField(auto_now=True)
    check_in = models.TimeField(null=True, blank=True)
    parent_reply = models.CharField(max_length=255, blank=True)
    alert_sent = models.BooleanField(default=False)

    class Meta:
        unique_together = [("enrollment", "date")]
        ordering = ["-date"]


class AttendanceCorrection(models.Model):
    """The day closes at midnight (school time). After that a teacher can only request a
    correction, which the Admin approves or rejects."""

    class Status(models.TextChoices):
        PENDING = "PENDING"
        APPROVED = "APPROVED"
        REJECTED = "REJECTED"

    log = models.ForeignKey(AttendanceLog, on_delete=models.CASCADE, related_name="corrections")
    new_status = models.CharField(max_length=10, choices=AttendanceStatus.choices)
    reason = models.CharField(max_length=255)
    requested_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    requested_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)


class AttendanceMethod(models.TextChoices):
    ONLINE = "ONLINE", "Online (teachers mark in the app)"
    BIOMETRIC = "BIOMETRIC", "Biometric devices"
    HYBRID = "HYBRID", "Both (device punches, teachers fill gaps)"


def _default_working_days():
    return [0, 1, 2, 3, 4, 5]  # Monday..Saturday (Python weekday numbers)


class AttendanceSettings(models.Model):
    """Singleton per agency, set by the Owner. Every attendance screen, count and rule reads it."""

    method = models.CharField(max_length=10, choices=AttendanceMethod.choices, default=AttendanceMethod.ONLINE)
    school_starts_at = models.TimeField(default="07:45")
    school_ends_at = models.TimeField(default="13:30")
    late_after_minutes = models.PositiveSmallIntegerField(default=10, help_text="Grace period after start time")
    half_day_after = models.TimeField(default="10:00", help_text="Arriving after this counts as half day")
    absent_after = models.TimeField(default="11:00", help_text="Biometric: no punch by this time = absent")
    working_days = models.JSONField(default=_default_working_days)
    notify_absent = models.BooleanField(default=True)
    notify_late = models.BooleanField(default=False)
    teachers_can_correct = models.BooleanField(
        default=True, help_text="Teachers may request corrections (biometric) / edit device records (both)")

    class Frequency(models.TextChoices):
        DAILY = "DAILY", "Once a day"
        EVERY_PERIOD = "EVERY_PERIOD", "Every period (lecture-wise)"

    class TakenBy(models.TextChoices):
        ASSIGNED = "ASSIGNED", "Any teacher of the class"
        INCHARGE = "INCHARGE", "Class in-charge only"
        FIRST_PERIOD = "FIRST_PERIOD", "Teacher of the first period (from the timetable)"

    frequency = models.CharField(max_length=15, choices=Frequency.choices, default=Frequency.DAILY)
    taken_by = models.CharField(max_length=15, choices=TakenBy.choices, default=TakenBy.ASSIGNED)
    auto_timetable = models.BooleanField(
        default=True, help_text="Fill empty timetable periods automatically from each class's subject teachers")
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def counted_sources(self):
        """Which attendance records count, for every total, rate and chart."""
        return {"ONLINE": ["TEACHER"], "BIOMETRIC": ["BIOMETRIC"], "HYBRID": ["TEACHER", "BIOMETRIC"]}[self.method]


class BiometricDevice(models.Model):
    """A fingerprint / face device at a gate. The desktop agent pushes its punches with the device token."""

    name = models.CharField(max_length=80)
    location = models.CharField(max_length=120, blank=True)
    campus_id = models.PositiveIntegerField(null=True, blank=True)
    token_hash = models.CharField(max_length=128, unique=True)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    punches_received = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)


class PeriodAttendance(models.Model):
    """Lecture-wise attendance (frequency EVERY_PERIOD). The first period of the day also sets the
    daily AttendanceLog, which every count, alert and dashboard uses."""

    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="period_attendance")
    date = models.DateField(db_index=True)
    period = models.ForeignKey("academics.Period", on_delete=models.CASCADE)
    status = models.CharField(max_length=10, choices=AttendanceStatus.choices)
    marked_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    marked_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("enrollment", "date", "period")]


class RegisterSubmission(models.Model):
    """A teacher submitted the register for a class on a day (and period, lecture-wise). Once submitted it
    is locked: the teacher can see it but changes go through a correction approved by the Admin."""

    section = models.ForeignKey("academics.Section", on_delete=models.CASCADE, related_name="register_submissions")
    date = models.DateField()
    period = models.ForeignKey("academics.Period", null=True, blank=True, on_delete=models.CASCADE)
    submitted_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    submitted_at = models.DateTimeField(auto_now_add=True)
    students = models.PositiveIntegerField(default=0)
    present = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["section", "date", "period"], nulls_distinct=False,
                                               name="one_register_submission")]


class StaffAbsence(models.Model):
    """A teacher is away on a day: from approved leave, or marked by the Admin. Their lectures need cover."""

    class Source(models.TextChoices):
        LEAVE = "LEAVE", "Approved leave"
        MANUAL = "MANUAL", "Marked by the Admin"

    date = models.DateField(db_index=True)
    teacher = models.ForeignKey("academics.StaffProfile", on_delete=models.CASCADE, related_name="absences")
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL)
    reason = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("date", "teacher")]


class Substitution(models.Model):
    """Cover: on this date, this timetable lecture is taken by another (free) teacher."""

    date = models.DateField(db_index=True)
    entry = models.ForeignKey("academics.TimetableEntry", on_delete=models.CASCADE, related_name="substitutions")
    substitute = models.ForeignKey("academics.StaffProfile", on_delete=models.CASCADE, related_name="covers")
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("date", "entry")]


class LeaveRequest(models.Model):
    """Leave applications and messages.
    STUDENT: a student / parent writes to a teacher (leave for the student, or a plain message).
    STAFF:   a teacher applies to the Admin for their own leave."""

    class Kind(models.TextChoices):
        STUDENT_LEAVE = "STUDENT_LEAVE", "Student leave"
        STUDENT_MESSAGE = "STUDENT_MESSAGE", "Message to teacher"
        STAFF_LEAVE = "STAFF_LEAVE", "Teacher leave"

    class Status(models.TextChoices):
        PENDING = "PENDING"
        APPROVED = "APPROVED"
        REJECTED = "REJECTED"
        ANSWERED = "ANSWERED"  # messages
        CANCELLED = "CANCELLED"

    class LeaveType(models.TextChoices):
        SICK = "SICK", "Sick"
        CASUAL = "CASUAL", "Casual"
        FAMILY = "FAMILY", "Family / urgent"
        OTHER = "OTHER", "Other"

    kind = models.CharField(max_length=16, choices=Kind.choices)
    applicant = models.ForeignKey(User, on_delete=models.CASCADE, related_name="leave_requests")
    student = models.ForeignKey("academics.Student", null=True, blank=True, on_delete=models.CASCADE)
    recipient = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="leave_inbox",
                                  help_text="The teacher (student requests); empty = Admins (staff leave)")
    leave_type = models.CharField(max_length=10, choices=LeaveType.choices, default=LeaveType.SICK)
    from_date = models.DateField(null=True, blank=True)
    to_date = models.DateField(null=True, blank=True)
    subject = models.CharField(max_length=150, blank=True)
    message = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    reply = models.TextField(blank=True)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
