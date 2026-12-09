"""Admin-only operations on teachers and students (blueprint 3.3, 7.6)."""
import csv
import io
from datetime import date

from django.core.exceptions import ValidationError
from django.db import connection, transaction

from accounts.models import Role
from accounts.services import get_or_invite_parent, invite_user
from core import entitlements
from core.audit import audit, current_school

from .models import (AcademicSession, Enrollment, Guardianship, Notice, Section, StaffProfile, Student,
                     TeacherAssignment)


def current_session():
    s = AcademicSession.objects.filter(is_current=True).first()
    if s is None:
        raise ValidationError({"session": "Set a current academic session first."})
    return s


@transaction.atomic
def create_teacher(admin, *, email, full_name, phone="", whatsapp_number="", campus, base_salary=0,
                   joined_on=None, assignments=()):
    user, _ = invite_user(admin, email=email, role=Role.TEACHER, full_name=full_name, phone=phone,
                          whatsapp_number=whatsapp_number, campus_id=campus.id)
    profile = StaffProfile.objects.create(user=user, campus=campus, base_salary=base_salary,
                                          joined_on=joined_on or date.today())
    set_assignments(admin, profile, assignments)
    return profile


def set_assignments(admin, profile, assignments):
    """``assignments``: [{"section": Section, "subject": Subject}] for the current session."""
    session = current_session()
    TeacherAssignment.objects.filter(teacher=profile, session=session).delete()
    for a in assignments:
        TeacherAssignment.objects.create(teacher=profile, session=session, section=a["section"], subject=a["subject"])
    audit(admin, "ASSIGN_TEACHER", profile.user.email, count=len(assignments))
    if assignments:
        from .timetable import schedule_fill

        schedule_fill([a["section"].id for a in assignments])


@transaction.atomic
def create_student(admin, *, full_name, admission_no, admission_date, section, roll_number,
                   date_of_birth=None, gender="", email="", guardians=()):
    """``guardians``: [{"full_name", "relation", "email", "phone"}]. Each guardian email becomes a
    Parent login linked to the child; an existing parent login is reused (sibling switcher)."""
    if connection.schema_name != "public":
        entitlements.check_limit(current_school(), "max_students", Student.objects.filter(status="ACTIVE").count())
    if Student.objects.filter(admission_no=admission_no).exists():
        raise ValidationError({"admission_no": "This admission number already exists."})
    session = current_session()
    if Enrollment.objects.filter(session=session, section=section, roll_number=roll_number).exists():
        raise ValidationError({"roll_number": "This roll number is already used in this section."})

    student_user = None
    if email:
        student_user, _ = invite_user(admin, email=email, role=Role.STUDENT, full_name=full_name)
    student = Student.objects.create(
        user=student_user, full_name=full_name, admission_no=admission_no, admission_date=admission_date,
        date_of_birth=date_of_birth, gender=gender,
    )
    Enrollment.objects.create(student=student, session=session, section=section, roll_number=roll_number)
    for g in guardians:
        add_guardian(admin, student, **g)
    audit(admin, "ADD_STUDENT", student.admission_no, name=full_name)
    return student


def add_guardian(admin, student, *, full_name, email, relation="GUARDIAN", phone="", receives_alerts=True):
    parent, _ = get_or_invite_parent(admin, email=email, full_name=full_name, phone=phone)
    Guardianship.objects.update_or_create(
        student=student, guardian=parent, defaults={"relation": relation, "receives_alerts": receives_alerts}
    )
    return parent


@transaction.atomic
def promote(admin, *, enrollments, to_session, to_section=None, outcome="PROMOTED"):
    """Every session is a separate, locked snapshot, so promotion never overwrites last year.

    outcome: PROMOTED (new enrollment in to_section), PASSED_OUT, TRANSFERRED or LEFT.
    """
    moved = 0
    for e in enrollments:
        if e.is_locked:
            continue
        e.status = outcome
        e.is_locked = True
        e.save(update_fields=["status", "is_locked"])
        if outcome == "PROMOTED":
            if to_section is None:
                raise ValidationError({"to_section": "Choose the class to promote into."})
            Enrollment.objects.get_or_create(
                student=e.student, session=to_session,
                defaults={"section": to_section, "roll_number": e.roll_number},
            )
        else:
            e.student.status = {"PASSED_OUT": "PASSED_OUT", "TRANSFERRED": "TRANSFERRED"}.get(outcome, "LEFT")
            e.student.save(update_fields=["status"])
        moved += 1
    audit(admin, f"PROMOTE_{outcome}", str(to_session), count=moved)
    return moved


CSV_COLUMNS = [
    "full_name", "admission_no", "admission_date", "class", "section", "roll_number", "date_of_birth",
    "gender", "student_email", "guardian_name", "guardian_relation", "guardian_email", "guardian_phone",
]


def import_students_csv(admin, file_obj, campus):
    """Bulk add for onboarding. Each row is its own transaction; returns created count and row errors."""
    from .models import ClassLevel

    text = file_obj.read().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    missing = {"full_name", "admission_no", "class", "section", "roll_number"} - set(reader.fieldnames or [])
    if missing:
        raise ValidationError({"file": f"Missing columns: {', '.join(sorted(missing))}"})
    created, errors = 0, []
    for i, row in enumerate(reader, start=2):
        row = {k: (v or "").strip() for k, v in row.items() if k}
        try:
            with transaction.atomic():
                cl, _ = ClassLevel.objects.get_or_create(campus=campus, name=row["class"])
                section, _ = Section.objects.get_or_create(class_level=cl, name=row["section"])
                guardians = []
                if row.get("guardian_email"):
                    guardians.append({
                        "full_name": row.get("guardian_name") or "Guardian",
                        "relation": (row.get("guardian_relation") or "GUARDIAN").upper(),
                        "email": row["guardian_email"], "phone": row.get("guardian_phone", ""),
                    })
                create_student(
                    admin, full_name=row["full_name"], admission_no=row["admission_no"],
                    admission_date=row.get("admission_date") or date.today(), section=section,
                    roll_number=row["roll_number"], date_of_birth=row.get("date_of_birth") or None,
                    gender=row.get("gender", ""), email=row.get("student_email", ""), guardians=guardians,
                )
                created += 1
        except entitlements.LimitReached as e:
            errors.append({"row": i, "error": str(e)})
            break
        except ValidationError as e:
            errors.append({"row": i, "error": "; ".join(e.messages)})
        except Exception as e:  # bad dates etc.
            errors.append({"row": i, "error": str(e)})
    return {"created": created, "errors": errors}


def teacher_section_ids(user, session=None):
    """Sections the teacher is assigned to in the current session."""
    session = session or AcademicSession.objects.filter(is_current=True).first()
    if session is None or not hasattr(user, "staff_profile"):
        return set()
    return set(TeacherAssignment.objects.filter(teacher=user.staff_profile, session=session)
               .values_list("section_id", flat=True))


def visible_students(user):
    """Students a user may see: Admin/Owner all, Teacher own sections, Parent own children, Student self."""
    qs = Student.objects.all()
    if user.role in (Role.OWNER, Role.ADMIN):
        return qs
    if user.role == Role.TEACHER:
        return qs.filter(enrollments__section_id__in=teacher_section_ids(user),
                         enrollments__session__is_current=True).distinct()
    if user.role == Role.PARENT:
        return qs.filter(guardianships__guardian=user)
    if user.role == Role.STUDENT:
        return qs.filter(user=user)
    return qs.none()



# ---------------------------------------------------------------- announcements
AUDIENCES = ("PARENTS", "TEACHERS", "STUDENTS")
BROADCAST_CHANNELS = ("WHATSAPP", "SMS", "EMAIL")


def notice_recipients(notice):
    """Active users the notice is for, de-duplicated. A section filter narrows each audience."""
    from accounts.models import User

    sections = list(notice.sections.values_list("id", flat=True))
    ids = set()
    if "PARENTS" in notice.audiences:
        g = Guardianship.objects.filter(receives_alerts=True, guardian__is_active=True)
        if sections:
            g = g.filter(student__enrollments__section_id__in=sections, student__enrollments__session__is_current=True)
        ids |= set(g.values_list("guardian_id", flat=True))
    if "TEACHERS" in notice.audiences:
        t = User.objects.filter(role="TEACHER", is_active=True)
        if sections:
            t = t.filter(staff_profile__assignments__section_id__in=sections,
                         staff_profile__assignments__session__is_current=True)
        ids |= set(t.values_list("id", flat=True))
    if "STUDENTS" in notice.audiences:
        st = Student.objects.filter(status="ACTIVE", user__is_active=True)
        if sections:
            st = st.filter(enrollments__section_id__in=sections, enrollments__session__is_current=True)
        ids |= set(st.values_list("user_id", flat=True))
    return User.objects.filter(id__in=ids)


def broadcast_notice(notice):
    """Send the notice on every channel the Owner chose, to every recipient. In-app needs no sending."""
    from notifications.services import notify

    recipients = list(notice_recipients(notice))
    sent = 0
    school = current_school()
    payload = {"school": school.name if school else "", "title": notice.title, "body": notice.body[:900]}
    for user in recipients:
        for channel in notice.channels:
            m = notify("notice", payload, user=user, channel=channel)
            if m is not None and m.status != "SKIPPED":  # skipped: excluded by privacy or no phone/email
                sent += 1
    Notice.objects.filter(pk=notice.pk).update(recipient_count=len(recipients), messages_sent=sent)
    return len(recipients), sent
