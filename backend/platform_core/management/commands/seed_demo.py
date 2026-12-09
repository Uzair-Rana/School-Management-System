"""Create a demo school with one login per role, for trying the product locally.

    python manage.py seed_demo            # password for every demo login: Demo-2026!
"""
from datetime import date

from django.core.management.base import BaseCommand
from django.utils import timezone
from django_tenants.utils import schema_context

from accounts.models import User
from platform_core.models import School, SubscriptionPlan

PASSWORD = "Demo-2026!"


def activate(email, name):
    """Accept the invite directly (no email needed in local demo)."""
    from accounts.services import _directory_upsert

    u = User.objects.get(email=email)
    u.set_password(PASSWORD)
    u.full_name = name
    u.save()
    u.invitations.update(accepted_at=timezone.now())
    _directory_upsert(u, "ACTIVE")
    return u


class Command(BaseCommand):
    help = "Create the demo school (subdomain 'demo') with Owner, Admin, Teacher, Parent and Student logins."

    def handle(self, *args, **opts):
        from academics import services as ac
        from academics.models import AcademicSession, Campus, ClassLevel, Section, Subject
        from accounts.services import invite_user
        from fees.models import FeeSettings, FeeStructure
        from fees.services import generate_vouchers
        from platform_core import services as platform

        with schema_context("public"):
            if School.objects.filter(schema_name="s_demo").exists():
                self.stdout.write("Demo school already exists.")
                return self._print()
            root = User.objects.filter(platform_role="SUPER_ADMIN").first()
            plan = SubscriptionPlan.objects.get(code="gold")
            school = platform.create_school(
                actor=root, name="Greenfield Demo School", subdomain="demo", city="Lahore",
                owner_name="Ayesha Khan", owner_email="owner@demo.pk", owner_phone="03001234567",
                plan=plan, trial_days=30,
            )

        with schema_context(school.schema_name):
            owner = activate("owner@demo.pk", "Ayesha Khan")
            platform.owner_accepted(school)
            invite_user(owner, email="admin@demo.pk", role="ADMIN", full_name="Bilal Ahmed", phone="03011112222")
            admin = activate("admin@demo.pk", "Bilal Ahmed")

            year = timezone.localdate().year
            AcademicSession.objects.create(name=f"{year}-{year + 1}", start_date=date(year, 4, 1),
                                           end_date=date(year + 1, 3, 31), is_current=True)
            campus = Campus.objects.first()
            maths, _ = Subject.objects.get_or_create(name="Mathematics")
            english, _ = Subject.objects.get_or_create(name="English")
            sections = []
            for order, cname in [(5, "Class 5"), (6, "Class 6")]:
                cl = ClassLevel.objects.create(campus=campus, name=cname, order=order)
                FeeStructure.objects.create(session=AcademicSession.objects.get(is_current=True), class_level=cl,
                                            monthly_fee=4500 + order * 100, due_day=10)
                sections.append(Section.objects.create(class_level=cl, name="A"))

            ac.create_teacher(admin, email="teacher@demo.pk", full_name="Sana Malik", phone="03022223333",
                              campus=campus, base_salary=65000,
                              assignments=[{"section": sections[0], "subject": maths},
                                           {"section": sections[1], "subject": english}])
            activate("teacher@demo.pk", "Sana Malik")

            kids = [("Ali Raza", "Class 5"), ("Fatima Raza", "Class 6")]
            for i, (name, _) in enumerate(kids):
                ac.create_student(
                    admin, full_name=name, admission_no=f"GD-{100 + i}", admission_date=date(year, 4, 1),
                    section=sections[i], roll_number="1", email="student@demo.pk" if i == 0 else "",
                    guardians=[{"full_name": "Imran Raza", "relation": "FATHER", "email": "parent@demo.pk",
                                "phone": "03334445555"}],
                )
            others = ["Hamza Iqbal", "Zainab Shah", "Usman Tariq", "Maryam Javed", "Ahmed Nawaz", "Hira Butt"]
            for j, name in enumerate(others):
                ac.create_student(admin, full_name=name, admission_no=f"GD-{200 + j}", admission_date=date(year, 4, 1),
                                  section=sections[j % 2], roll_number=str(2 + j // 2))
            activate("parent@demo.pk", "Imran Raza")
            activate("student@demo.pk", "Ali Raza")

            cfg = FeeSettings.get()
            cfg.merchant_raast_iban = "PK00DEMO0000000000000000"
            cfg.save()
            generate_vouchers(admin, timezone.localdate())

        self.stdout.write(self.style.SUCCESS("Demo school created."))
        self._print()

    def _print(self):
        self.stdout.write(f"School logins (password {PASSWORD}): owner@demo.pk, admin@demo.pk, teacher@demo.pk, "
                          "parent@demo.pk, student@demo.pk")
