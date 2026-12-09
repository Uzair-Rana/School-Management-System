"""Bulk dummy data: several agencies on every plan, filled with realistic records.

    python manage.py seed_bulk               # all agencies below (skips ones that exist)
    python manage.py seed_bulk --only demo   # just fill the demo agency

Every login uses the password Demo-2026!  (e.g. owner@city-grammar.pk, admin@city-grammar.pk,
teacher1@city-grammar.pk, and any parent email shown on the Students screen).
Runs the normal services for accounts, so limits, login directory and audit logs stay consistent.
"""
import random
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django_tenants.utils import schema_context

from accounts.models import User
from platform_core.models import Invoice, LoginDirectory, School, Subscription, SubscriptionPlan, UsageSnapshot

PASSWORD = "Demo-2026!"

AGENCIES = [
    # slug, name, city, plan, students, status, months since joined, campuses
    ("demo", "Greenfield Demo School", "Lahore", "gold", 220, "TRIAL", 0, 1),
    ("al-huda", "Al-Huda Academy", "Multan", "basic", 120, "TRIAL", 0, 1),
    ("bright-future", "Bright Future School", "Faisalabad", "silver", 300, "ACTIVE", 5, 1),
    ("city-grammar", "The City Grammar School", "Karachi", "gold", 480, "ACTIVE", 9, 2),
    ("beaconlight", "Beaconlight College", "Islamabad", "diamond", 750, "ACTIVE", 11, 3),
    ("sunrise-coaching", "Sunrise Coaching Academy", "Rawalpindi", "silver", 150, "GRACE", 7, 1),
    ("little-stars", "Little Stars Montessori", "Peshawar", "basic", 60, "READ_ONLY", 3, 1),
]

FIRST_M = ["Ali", "Ahmed", "Hamza", "Usman", "Bilal", "Hassan", "Hussain", "Umar", "Zain", "Saad", "Abdullah", "Ibrahim",
           "Muhammad", "Ayaan", "Rayyan", "Taha", "Danish", "Faizan", "Haris", "Shayan", "Arham", "Moiz", "Talha", "Fahad"]
FIRST_F = ["Ayesha", "Fatima", "Zainab", "Maryam", "Hira", "Sana", "Iqra", "Aiman", "Mahnoor", "Anaya", "Hoorain",
           "Eman", "Alishba", "Areeba", "Laiba", "Minahil", "Noor", "Rida", "Zoya", "Sidra", "Hafsa", "Khadija"]
LAST = ["Khan", "Ahmed", "Malik", "Raza", "Butt", "Sheikh", "Chaudhry", "Qureshi", "Siddiqui", "Hashmi", "Abbasi",
        "Javed", "Iqbal", "Nawaz", "Tariq", "Shah", "Mirza", "Rana", "Bhatti", "Awan", "Gill", "Hussain"]
SUBJECTS = ["English", "Urdu", "Mathematics", "Science", "Islamiat", "Social Studies", "Computer", "Physics",
            "Chemistry", "Biology"]
NOTICES = [
    ("Parent-teacher meeting", "PTM is on Saturday from 9 am to 12 pm. Please meet your child's class teacher.", "PARENTS"),
    ("Winter vacation", "The school will remain closed from 22 December to 1 January.", "ALL"),
    ("Monthly test schedule", "Monthly tests start next Monday. The datesheet is with class teachers.", "ALL"),
    ("Staff meeting", "All teachers please attend the staff meeting in the hall at 1:30 pm on Friday.", "TEACHERS"),
    ("Fee reminder", "Fees for this month are due by the 10th. Late fee applies after the 20th.", "PARENTS"),
]


def phone(rng):
    return f"03{rng.randint(0, 4)}{rng.randint(0, 9)}{rng.randint(1000000, 9999999)}"


class Command(BaseCommand):
    help = "Create agencies on every plan with bulk realistic data (password Demo-2026! for all logins)."

    def add_arguments(self, parser):
        parser.add_argument("--only", help="Comma-separated agency URL names to seed (default: all)")

    def handle(self, *args, **opts):
        from accounts import services as acc

        only = {s.strip() for s in (opts.get("only") or "").split(",") if s.strip()}
        # Invites would email every parent; not for dummy data.
        original = acc._send_invite
        acc._send_invite = lambda user, raw: None
        self.hashed = make_password(PASSWORD)  # hash once: hashing per user would take minutes
        try:
            for spec in AGENCIES:
                if only and spec[0] not in only:
                    continue
                self.seed_agency(*spec)
        finally:
            acc._send_invite = original
        self.stdout.write(self.style.SUCCESS(f"Done. Every login uses the password {PASSWORD}"))

    # ------------------------------------------------------------------ agency
    def seed_agency(self, slug, name, city, plan_code, n_students, status, months_ago, n_campuses):
        from platform_core import services as platform

        rng = random.Random(slug)
        plan = SubscriptionPlan.objects.get(code=plan_code)
        root = User.objects.filter(platform_role="SUPER_ADMIN").first()
        domain = f"{slug.replace('-', '')}.pk" if slug != "demo" else "demo.pk"

        with schema_context("public"):
            # Found by schema (never changes), not by URL name (the Owner may have renamed it).
            school = School.objects.filter(schema_name="s_" + slug.replace("-", "_")).first()
            if school is None:
                self.stdout.write(f"Creating agency {name} ({plan.name}) …")
                owner_name = f"{rng.choice(FIRST_M)} {rng.choice(LAST)}"
                school = platform.create_school(
                    actor=root, name=name, subdomain=slug, city=city, owner_name=owner_name,
                    owner_email=f"owner@{domain}", owner_phone=phone(rng), plan=plan, trial_days=30,
                )
            else:
                self.stdout.write(f"Filling agency {school.name} …")

        with schema_context(school.schema_name):
            from academics.models import Student

            if Student.objects.count() >= n_students:
                self.stdout.write(f"  already has {Student.objects.count()} students; topping up history only")
            owner = self.activate("OWNER")
            platform.owner_accepted(school)
            self.build(school, owner, rng, domain, plan, n_students, n_campuses)

        self.subscription_state(school, plan, status, months_ago, rng)
        self.usage_history(school, rng)

    def activate(self, role=None, users=None):
        """Accept invites in bulk: one shared password hash, directory rows set ACTIVE."""
        qs = users if users is not None else User.objects.filter(role=role)
        ids = list(qs.values_list("id", flat=True))
        emails = list(qs.values_list("email", flat=True))
        User.objects.filter(id__in=ids).update(password=self.hashed, is_active=True)
        from accounts.models import Invitation

        Invitation.objects.filter(user_id__in=ids, accepted_at__isnull=True).update(accepted_at=timezone.now())
        from core.audit import current_school

        school = current_school()
        with schema_context("public"):
            LoginDirectory.objects.filter(school_id=school.id, email__in=emails).update(status="ACTIVE")
        return User.objects.filter(id__in=ids).first()

    # ------------------------------------------------------------------ school records
    def build(self, school, owner, rng, domain, plan, n_students, n_campuses):
        from academics import services as ac
        from academics.models import AcademicSession, Campus, ClassLevel, Notice, Section, Subject
        from accounts.services import invite_user
        from core import entitlements

        ent = entitlements.get(school)
        today = timezone.localdate()
        year = today.year if today.month >= 4 else today.year - 1

        # Admins (plan limit)
        admins = []
        for i in range(min(ent.get("max_admins") or 3, 3)):
            email = f"admin@{domain}" if i == 0 else f"admin{i + 1}@{domain}"
            u = User.objects.filter(email=email).first()
            if u is None:
                u, _ = invite_user(owner, email=email, role="ADMIN",
                                   full_name=f"{rng.choice(FIRST_M + FIRST_F)} {rng.choice(LAST)}", phone=phone(rng))
            admins.append(u)
        self.activate("ADMIN")
        admin = User.objects.get(email=f"admin@{domain}")

        session = AcademicSession.objects.filter(is_current=True).first() or AcademicSession.objects.create(
            name=f"{year}-{year + 1}", start_date=date(year, 4, 1), end_date=date(year + 1, 3, 31), is_current=True)
        if not AcademicSession.objects.filter(name=f"{year - 1}-{year}").exists():
            AcademicSession.objects.create(name=f"{year - 1}-{year}", start_date=date(year - 1, 4, 1),
                                           end_date=date(year, 3, 31))

        campuses = list(Campus.objects.all())
        names = ["Main Campus", "North Campus", "Girls Campus", "City Campus"]
        while len(campuses) < min(n_campuses, ent.get("max_campuses") or 10):
            campuses.append(Campus.objects.create(name=names[len(campuses)], address=f"{school.city}"))
        subjects = [Subject.objects.get_or_create(name=s)[0] for s in SUBJECTS]

        # Classes 1..10, sections by size
        per_section = 30
        n_sections = max(2, -(-n_students // per_section))
        levels = []
        for k in range(1, 11):
            for c in campuses:
                cl, _ = ClassLevel.objects.get_or_create(campus=c, name=f"Class {k}", defaults={"order": k})
                levels.append(cl)
        sections = []
        letters = "ABCD"
        i = 0
        while len(sections) < n_sections:
            cl = levels[i % len(levels)]
            letter = letters[(i // len(levels)) % 4]
            sections.append(Section.objects.get_or_create(class_level=cl, name=letter)[0])
            i += 1

        # Fee per class
        from fees.models import FeeSettings, FeeStructure

        for cl in levels:
            FeeStructure.objects.get_or_create(session=session, class_level=cl, defaults={
                "monthly_fee": Decimal(2500 + cl.order * 350 + (1500 if plan.code in ("gold", "diamond") else 0)),
                "due_day": 10})
        cfg = FeeSettings.get()
        cfg.merchant_raast_iban = f"PK{rng.randint(10, 99)}MEZN000{rng.randint(10**11, 10**12 - 1)}"
        cfg.merchant_jazzcash_id = phone(rng)
        cfg.save()

        # Teachers: about one per 20 students, within the plan limit; each takes 3 subjects
        n_teachers = min(max(4, n_students // 20), ent.get("max_teachers") or 999)
        from academics.models import StaffProfile

        existing = StaffProfile.objects.filter(user__role="TEACHER").count()
        for t in range(existing, n_teachers):
            female = rng.random() < 0.6
            ac.create_teacher(admin, email=f"teacher{t + 1}@{domain}",
                              full_name=f"{rng.choice(FIRST_F if female else FIRST_M)} {rng.choice(LAST)}",
                              phone=phone(rng), campus=rng.choice(campuses),
                              base_salary=Decimal(rng.randrange(35000, 95000, 2500)),
                              joined_on=today - timedelta(days=rng.randint(60, 2000)))
        self.activate("TEACHER")
        teachers = list(StaffProfile.objects.filter(user__role="TEACHER"))
        from academics.models import TeacherAssignment

        for si, sec in enumerate(sections):
            if TeacherAssignment.objects.filter(session=session, section=sec).exists():
                continue
            for subj in rng.sample(subjects[:7], 3):
                TeacherAssignment.objects.get_or_create(teacher=teachers[(si + subjects.index(subj)) % len(teachers)],
                                                        session=session, section=sec, subject=subj)

        # Students, with siblings sharing a parent login
        from academics.models import Student

        have = Student.objects.count()
        limit = ent.get("max_students")
        target = min(n_students, limit) if limit else n_students
        self.stdout.write(f"  adding {target - have} students …")
        roll = {s.id: s.enrollments.filter(session=session).count() for s in sections}
        parent_pool = []
        for n in range(have, target):
            sec = sections[n % len(sections)]
            roll[sec.id] += 1
            female = rng.random() < 0.48
            last = rng.choice(LAST)
            first = rng.choice(FIRST_F if female else FIRST_M)
            if parent_pool and rng.random() < 0.25:  # sibling
                g = parent_pool[rng.randrange(len(parent_pool))]
                last = g["last"]
            else:
                father = rng.choice(FIRST_M)
                g = {"full_name": f"{father} {last}", "relation": "FATHER", "last": last,
                     "email": f"{father.lower()}.{last.lower()}{n}@mail.pk", "phone": phone(rng)}
                parent_pool.append(g)
            ac.create_student(
                admin, full_name=f"{first} {last}", admission_no=f"{school.slug[:3].upper()}-{1000 + n}",
                admission_date=date(year, 4, 1) - timedelta(days=rng.randint(0, 1500)), section=sec,
                roll_number=str(roll[sec.id]), gender="F" if female else "M",
                date_of_birth=date(year - 5 - sec.class_level.order, rng.randint(1, 12), rng.randint(1, 28)),
                email=f"{first.lower()}.{last.lower()}{n}@student.pk" if sec.class_level.order >= 8 and rng.random() < 0.3 else "",
                guardians=[{k: g[k] for k in ("full_name", "relation", "email", "phone")}],
            )
        self.activate("PARENT")
        self.activate("STUDENT")

        self.attendance(session, admin, teachers, rng, today)
        self.biometric(plan)
        self.attendance_method(owner, plan)
        self.timetable()
        self.fees(admin, rng, today, plan)
        if not Notice.objects.exists():
            for title, body, aud in NOTICES:
                Notice.objects.create(title=title, body=body, audience=aud, created_by=admin)

    def attendance(self, session, admin, teachers, rng, today):
        from academics.models import Enrollment
        from attendance.models import AttendanceCorrection, AttendanceLog

        if AttendanceLog.objects.count() < 1000:
            AttendanceCorrection.objects.all().delete()
            AttendanceLog.objects.all().delete()  # replace the handful of hand-made records
        have = set(AttendanceLog.objects.values_list("date", flat=True).distinct())
        enrollments = list(Enrollment.objects.filter(session=session, status="ACTIVE").select_related("section"))
        by_section_teacher = {}
        for t in teachers:
            for a in t.assignments.filter(session=session):
                by_section_teacher.setdefault(a.section_id, t.user)
        # About four months of school days (Mon-Sat), only the days not recorded yet
        days = [today - timedelta(days=d) for d in range(0, 140) if (today - timedelta(days=d)).weekday() != 6][:120]
        days = [d for d in days if d not in have]
        if not days:
            return
        logs = []
        for day in days:
            for e in enrollments:
                r = rng.random()
                st = "PRESENT" if r < 0.86 else "ABSENT" if r < 0.92 else "LATE" if r < 0.96 else "LEAVE"
                logs.append(AttendanceLog(enrollment=e, date=day, status=st, source="TEACHER",
                                          marked_by=by_section_teacher.get(e.section_id), alert_sent=st in ("ABSENT", "LEAVE"),
                                          parent_reply=rng.choice(["", "", "Fever", "Family function", "Doctor visit"])
                                          if st in ("ABSENT", "LEAVE") else ""))
        AttendanceLog.objects.bulk_create(logs, batch_size=5000)
        self.stdout.write(f"  {len(logs)} attendance records")
        # A few pending corrections for the Admin to review
        if AttendanceCorrection.objects.exists():
            return
        for log in AttendanceLog.objects.filter(status="ABSENT", date__lt=today)[:4]:
            if log.marked_by:
                AttendanceCorrection.objects.create(log=log, new_status="LATE", reason="Arrived after roll call",
                                                    requested_by=log.marked_by)

    def biometric(self, plan):
        """Plans with biometric devices: ~60% of days marked by device punch, with check-in times."""
        from django.db import connection

        from attendance.models import AttendanceLog

        devices = plan.feature_map().get("biometric_devices", 0)
        if devices == 0 or AttendanceLog.objects.filter(source="BIOMETRIC").exists():
            return
        with connection.cursor() as cur:
            # Whole sections use the device on a given day (a device sits at the gate), so pick by section + day.
            cur.execute("""
                UPDATE attendance_attendancelog AS l SET
                  source = 'BIOMETRIC',
                  check_in = CASE l.status
                    WHEN 'PRESENT'  THEN time '07:15' + random() * interval '40 minutes'
                    WHEN 'LATE'     THEN time '08:05' + random() * interval '40 minutes'
                    WHEN 'HALF_DAY' THEN time '10:00' + random() * interval '60 minutes'
                    ELSE NULL END
                FROM academics_enrollment e
                WHERE e.id = l.enrollment_id
                  AND abs(hashtext(e.section_id::text || l.date::text)) % 10 < 6
            """)
            self.stdout.write(f"  {cur.rowcount} records switched to biometric")

    def timetable(self):
        """Bell schedule (6 lectures + a break) and a clash-free Mon-Sat timetable from the teacher
        assignments; each class gets an in-charge (the teacher of its first assignment)."""
        from datetime import time

        from academics.models import Period, Section, TeacherAssignment, TimetableEntry

        if TimetableEntry.objects.exists():
            return
        bells = [("Period 1", time(7, 45), time(8, 30)), ("Period 2", time(8, 30), time(9, 15)),
                 ("Period 3", time(9, 15), time(10, 0)), ("Break", time(10, 0), time(10, 20)),
                 ("Period 4", time(10, 20), time(11, 5)), ("Period 5", time(11, 5), time(11, 50)),
                 ("Period 6", time(11, 50), time(12, 35))]
        periods = []
        for i, (name, start, end) in enumerate(bells, start=1):
            p, _ = Period.objects.get_or_create(number=i, defaults={"name": name, "starts_at": start, "ends_at": end,
                                                                    "is_break": name == "Break"})
            periods.append(p)
        lectures = [p for p in periods if not p.is_break]
        busy = set()  # (teacher_id, weekday, period_id)
        entries = []
        for si, section in enumerate(Section.objects.all().order_by("id")):
            assigned = list(TeacherAssignment.objects.filter(section=section, session__is_current=True)
                            .select_related("teacher", "subject"))
            if not assigned:
                continue
            if section.incharge_id is None:
                section.incharge = assigned[0].teacher
                section.save(update_fields=["incharge"])
            for wd in range(6):
                for pi, p in enumerate(lectures):
                    order = assigned[(si + wd + pi) % len(assigned):] + assigned[:(si + wd + pi) % len(assigned)]
                    pick = next((a for a in order if (a.teacher_id, wd, p.id) not in busy), None)
                    if pick is None:
                        continue
                    busy.add((pick.teacher_id, wd, p.id))
                    entries.append(TimetableEntry(section=section, weekday=wd, period=p, subject=pick.subject,
                                                  teacher=pick.teacher))
        TimetableEntry.objects.bulk_create(entries)
        self.stdout.write(f"  timetable: {len(entries)} lectures a week")

    def attendance_method(self, owner, plan):
        """Basic: online. Diamond: biometric only. Others: both. Registers gate devices where allowed."""
        from django.db import connection

        from attendance.models import AttendanceSettings, BiometricDevice
        from attendance.services import add_device

        cfg = AttendanceSettings.get()
        if cfg.updated_by_id:  # the Owner (or an earlier run) already chose
            return
        devices = plan.feature_map().get("biometric_devices", 0)
        method = "ONLINE" if devices == 0 else "BIOMETRIC" if plan.code == "diamond" else "HYBRID"
        cfg.method = method
        cfg.updated_by = owner
        cfg.save()
        if method == "BIOMETRIC":
            with connection.cursor() as cur:  # every record came from the gate devices
                cur.execute("""
                    UPDATE attendance_attendancelog SET source = 'BIOMETRIC',
                      check_in = CASE status
                        WHEN 'PRESENT'  THEN time '07:15' + random() * interval '40 minutes'
                        WHEN 'LATE'     THEN time '08:05' + random() * interval '40 minutes'
                        WHEN 'HALF_DAY' THEN time '10:00' + random() * interval '60 minutes'
                        ELSE NULL END
                    WHERE source = 'TEACHER'
                """)
        if method != "ONLINE" and not BiometricDevice.objects.exists():
            for i, (name, where) in enumerate([("Main gate", "Front entrance"), ("Girls wing", "Block B"),
                                               ("Junior section", "Ground floor")]):
                if devices is not None and i >= int(devices):
                    break
                d, _ = add_device(owner, name=name, location=where)
                BiometricDevice.objects.filter(pk=d.pk).update(last_seen_at=timezone.now(), punches_received=0)
        self.stdout.write(f"  attendance method: {method}")

    def fees(self, admin, rng, today, plan):
        from fees.models import FeePayment, FeeVoucher
        from fees.services import generate_vouchers

        if FeeVoucher.objects.count() < 100:
            FeePayment.objects.all().delete()
            FeeVoucher.objects.all().delete()  # replace the handful of hand-made records
        first = today.replace(day=1)
        months = []  # the last 6 calendar months, oldest first
        m = first
        for _ in range(6):
            months.insert(0, m)
            m = (m - timedelta(days=1)).replace(day=1)
        new_months = [m for m in months if not FeeVoucher.objects.filter(month=m).exists()]
        if not new_months:
            return
        for m in new_months:
            generate_vouchers(admin, m)
        payments, n = [], FeePayment.objects.count()
        methods = ["CASH", "CASH", "BANK", "RAAST", "JAZZCASH", "EASYPAISA"]
        online = plan.code in ("gold", "diamond")
        with transaction.atomic():
            for v in FeeVoucher.objects.filter(month__in=new_months).select_related("enrollment__student"):
                current = v.month == first
                r = rng.random()
                total = v.amount - v.discount
                if (not current and r < 0.82) or (current and r < 0.45):
                    amounts = [total]
                elif r < (0.92 if not current else 0.6):
                    amounts = [(total * Decimal("0.5")).quantize(Decimal("1"))]
                else:
                    amounts = []
                    if not current and v.due_date < today - timedelta(days=10):
                        v.late_fee = Decimal("500")
                        v.reminders_sent = ["before", "overdue", "late_fee"] + (["call_list"] if rng.random() < 0.5 else [])
                        v.save(update_fields=["late_fee", "reminders_sent"])
                for amt in amounts:
                    n += 1
                    pending = online and current and rng.random() < 0.15
                    payments.append(FeePayment(
                        voucher=v, amount=amt, method="RAAST" if pending else rng.choice(methods),
                        gateway_ref=f"TX{rng.randint(10**8, 10**9)}", receipt_no=f"R-{v.month:%Y%m}-{v.id:05d}{n:04d}",
                        verified=not pending, verified_by=None if pending else admin, submitted_by=admin,
                        paid_at=timezone.make_aware(datetime.combine(
                            min(v.due_date + timedelta(days=rng.randint(-8, 6)), today), datetime.min.time()))))
            FeePayment.objects.bulk_create(payments, batch_size=2000)
            for v in FeeVoucher.objects.filter(month__in=new_months):
                v.refresh_status()
        self.stdout.write(f"  {FeeVoucher.objects.count()} fee vouchers, {len(payments)} payments")

    # ------------------------------------------------------------------ platform side
    def subscription_state(self, school, plan, status, months_ago, rng):
        today = timezone.localdate()
        with schema_context("public"):
            sub = Subscription.objects.get(school=school)
            joined = timezone.now() - timedelta(days=30 * months_ago + rng.randint(0, 20))
            if months_ago:
                School.objects.filter(pk=school.pk).update(created_at=joined)
            if status == "TRIAL":
                sub.status, sub.period = "TRIAL", "MONTHLY"
                sub.trial_ends_on = today + timedelta(days=rng.randint(4, 25))
            else:
                yearly = plan.code in ("gold", "diamond") and status == "ACTIVE"
                sub.period = "YEARLY" if yearly else "MONTHLY"
                price = plan.yearly_price if yearly else plan.monthly_price
                # Paid invoices since joining
                if not Invoice.objects.filter(school=school).exists():
                    start = joined.date()
                    step = 365 if yearly else 30
                    while start < today - timedelta(days=step if status != "ACTIVE" else 0):
                        end = start + timedelta(days=step - 1)
                        Invoice.objects.create(school=school, plan=plan, period=sub.period, period_start=start,
                                               period_end=end, amount=price, currency=plan.currency, status="PAID",
                                               method=rng.choice(["BANK", "RAAST", "JAZZCASH"]),
                                               paid_at=timezone.make_aware(datetime.combine(start, datetime.min.time())))
                        start = end + timedelta(days=1)
                overdue = {"ACTIVE": -rng.randint(5, 200), "GRACE": 4, "READ_ONLY": 15}[status]
                sub.current_period_end = today - timedelta(days=overdue)
                sub.status = status
                if status != "ACTIVE":
                    Invoice.objects.create(school=school, plan=plan, period=sub.period, status="DUE",
                                           period_start=sub.current_period_end + timedelta(days=1),
                                           period_end=sub.current_period_end + timedelta(days=30), amount=price,
                                           currency=plan.currency)
            sub.save()
            from core import entitlements

            entitlements.invalidate(school.id)
            last = timezone.now() - timedelta(days=20 if status == "READ_ONLY" else rng.randint(0, 2))
            School.objects.filter(pk=school.pk).update(last_activity_at=last)

    def usage_history(self, school, rng):
        from platform_core.tasks import snapshot_school

        snap = snapshot_school(school)
        with schema_context("public"):
            if UsageSnapshot.objects.filter(school=school).count() > 5:
                return
            hist = []
            for d in range(60, 0, -1):
                f = 1 - d / 120
                hist.append(UsageSnapshot(
                    school=school, taken_at=timezone.now() - timedelta(days=d),
                    counts={k: int(v * f) for k, v in snap.counts.items()}, db_bytes=int(snap.db_bytes * f),
                    storage_bytes={k: int(v * f) for k, v in (snap.storage_bytes or {}).items()},
                    whatsapp_sent=int(snap.whatsapp_sent * f), active_users=int(snap.active_users * f) + rng.randint(0, 9)))
            UsageSnapshot.objects.bulk_create(hist)
