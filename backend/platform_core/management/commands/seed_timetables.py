"""Fill every class's weekly timetable in every agency (or one), with no teacher in two places at once.

    python manage.py seed_timetables                 # fill empty periods everywhere, keep what exists
    python manage.py seed_timetables --schema s_demo
    python manage.py seed_timetables --rebuild       # wipe and rebuild all timetables

For each class: make sure it has subject teachers (assigned from the least busy teachers if missing) and
an in-charge, then fill each empty lecture slot on the agency's working days. Subjects are spread evenly
across the week; a subject's own teacher is used when free, otherwise a free teacher covers that period
(the "different teacher on some days" case). Breaks and holidays are untouched.
"""
from datetime import time

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django_tenants.utils import schema_context

from platform_core.models import School

BELLS = [("Period 1", time(7, 45), time(8, 30)), ("Period 2", time(8, 30), time(9, 15)),
         ("Period 3", time(9, 15), time(10, 0)), ("Break", time(10, 0), time(10, 20)),
         ("Period 4", time(10, 20), time(11, 5)), ("Period 5", time(11, 5), time(11, 50)),
         ("Period 6", time(11, 50), time(12, 35))]
SUBJECTS_PER_CLASS = 6


class Command(BaseCommand):
    help = "Fill all classes' weekly timetables (clash-free) in every agency."

    def add_arguments(self, parser):
        parser.add_argument("--schema", help="Only this agency schema, e.g. s_demo")
        parser.add_argument("--rebuild", action="store_true", help="Delete existing timetables first")

    def handle(self, *args, **opts):
        schools = School.objects.exclude(schema_name="public")
        if opts.get("schema"):
            schools = schools.filter(schema_name=opts["schema"])
        for school in schools.order_by("schema_name"):
            with schema_context(school.schema_name):
                hired = self.enough_teachers(school)
                r = self.fill(rebuild=opts["rebuild"])
            if hired:
                self.stdout.write(f"  + {hired} teacher(s) added to {school.name} (password Demo-2026!)")
            self.stdout.write(f"{school.name:32} classes={r['classes']:3}  lectures/week={r['total']:5}  "
                              f"added={r['added']:4}  empty={r['empty']}")

    def enough_teachers(self, school):
        """A class needs a teacher in every period, so an agency needs at least as many active teachers
        as classes. Add demo teachers (already accepted) to close the gap, within the plan's limit."""
        from django.contrib.auth.hashers import make_password

        from academics.models import Campus, Section, StaffProfile
        from academics.services import create_teacher
        from accounts.models import Invitation, User
        from core import entitlements
        from platform_core.models import LoginDirectory

        sections = Section.objects.count()
        active = StaffProfile.objects.filter(user__role="TEACHER", user__is_active=True).count()
        limit = entitlements.get(school).get("max_teachers") or 999
        total = StaffProfile.objects.filter(user__role="TEACHER").count()
        need = min(sections - active, limit - total)
        admin = User.objects.filter(role="ADMIN", is_active=True).first()
        campus = Campus.objects.first()
        if need <= 0 or admin is None or campus is None:
            return 0
        domain = admin.email.split("@", 1)[1]
        names = ["Hina Qureshi", "Usman Tariq", "Saima Iqbal", "Fahad Siddiqui", "Nadia Aslam", "Kamran Butt"]
        made = []
        for i in range(need):
            n = total + i + 1
            while User.objects.filter(email=f"teacher{n}@{domain}").exists():
                n += 1
            create_teacher(admin, email=f"teacher{n}@{domain}", full_name=names[i % len(names)], campus=campus,
                           base_salary=50000)
            made.append(f"teacher{n}@{domain}")
        User.objects.filter(email__in=made).update(password=make_password("Demo-2026!"), is_active=True)
        Invitation.objects.filter(user__email__in=made, accepted_at__isnull=True).update(accepted_at=timezone.now())
        with schema_context("public"):
            LoginDirectory.objects.filter(school_id=school.id, email__in=made).update(status="ACTIVE")
        return len(made)

    @transaction.atomic
    def fill(self, rebuild=False):
        from academics.models import Period, Section, TimetableEntry
        from academics.timetable import fill_empty

        if rebuild:
            TimetableEntry.objects.all().delete()
        if not Period.objects.exists():
            for i, (name, start, end) in enumerate(BELLS, start=1):
                Period.objects.create(number=i, name=name, starts_at=start, ends_at=end, is_break=name == "Break")
        r = fill_empty(borrow_free=True, assign_missing=True)
        return {"classes": Section.objects.count(), "total": TimetableEntry.objects.count(), "added": r["added"],
                "empty": r["empty"]}
