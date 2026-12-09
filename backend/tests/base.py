"""Shared fixtures for the API tests (PostgreSQL required: django-tenants).

Covers the blueprint's core rules: invite-only hierarchy, single login page,
subscription gating, teacher-only attendance with parent alerts, corrections,
fees with receipts, and the console.

Run:  python manage.py test tests
"""

from django.core.cache import cache
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from platform_core.management.commands.bootstrap_platform import Command as Bootstrap
from platform_core.models import Invoice, School, SubscriptionPlan

PW = "Str0ng-pass-2026"


def raw_invite_tokens(schema):
    """Tests cannot read emails, so capture the raw token by re-issuing it."""
    from accounts import services

    captured = {}
    original = services._send_invite

    def capture(user, raw):
        captured[user.email] = raw

    services._send_invite = capture
    return captured, lambda: setattr(services, "_send_invite", original)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class ApiTestCase(TransactionTestCase):
    """TransactionTestCase so schema creation and on_commit hooks behave as in production."""

    def setUp(self):
        connection.set_schema_to_public()  # the test client leaves the last request's schema active
        cache.clear()  # login throttle counters
        Bootstrap().handle(email="root@example.com", password=PW, domains="testserver")
        self.root = User.objects.get(email="root@example.com")
        self.starter = SubscriptionPlan.objects.get(code="basic")  # cheapest plan
        self.tokens, self._restore = raw_invite_tokens(None)
        self.addCleanup(self._restore)

    def tearDown(self):
        connection.set_schema_to_public()
        Invoice.objects.all().delete()
        for s in School.objects.exclude(schema_name="public"):
            s.delete(force_drop=True)

    # ---------------------------------------------------------------- helpers
    def console(self):
        c = APIClient()
        r = c.post("/api/console/auth/login", {"email": "root@example.com", "password": PW}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        return c

    def school_client(self, schema, email, password=PW):
        c = APIClient()
        r = c.post("/api/auth/login", {"email": email, "password": password}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}", HTTP_X_SCHOOL=schema)
        return c

    def accept(self, email, name="Person"):
        r = APIClient().post(f"/api/auth/invite/{self.tokens[email]}/accept", {"password": PW, "full_name": name},
                             format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def plan(self, code):
        return SubscriptionPlan.objects.get(code=code)

    def make_school(self, sub="greenfield", trial_days=30, plan=None):
        c = self.console()
        r = c.post("/api/console/schools", {
            "name": "Greenfield School", "subdomain": sub, "city": "Lahore", "owner_name": "Owner One",
            "owner_email": f"owner@{sub}.pk", "owner_phone": "03001234567", "plan": (plan or self.starter).id,
            "trial_days": trial_days,
        }, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.data, c

    def school_with_admin(self, sub="school", plan=None):
        """Owner and Admin accepted; returns (school, console, owner, admin)."""
        school, console = self.make_school(sub, plan=self.plan(plan) if isinstance(plan, str) else plan)
        schema = school["schema_name"]
        self.accept(f"owner@{sub}.pk", "Owner")
        owner = self.school_client(schema, f"owner@{sub}.pk")
        r = owner.post("/api/users", {"email": f"admin@{sub}.pk", "role": "ADMIN", "full_name": "Admin"}, format="json")
        assert r.status_code == 201, r.content
        self.accept(f"admin@{sub}.pk", "Admin")
        return school, console, owner, self.school_client(schema, f"admin@{sub}.pk")

    def academic_setup(self, admin):
        """Current session, one class with section A, two subjects. Returns dict of ids."""
        campus = admin.get("/api/campuses").data[0]["id"]
        year = timezone.localdate().year
        session = admin.post("/api/sessions", {"name": f"{year}-{year + 1}", "start_date": f"{year}-01-01",
                                               "end_date": f"{year}-12-31", "is_current": True}, format="json").data
        cl = admin.post("/api/classes", {"campus": campus, "name": "Class 5", "order": 5}, format="json").data
        sec = admin.get(f"/api/sections?class_level={cl['id']}").data[0]  # a new class comes with section A
        maths = admin.post("/api/subjects", {"name": "Mathematics"}, format="json").data
        english = admin.post("/api/subjects", {"name": "English"}, format="json").data
        return {"campus": campus, "session": session["id"], "class": cl["id"], "section": sec["id"],
                "maths": maths["id"], "english": english["id"]}

    def add_student(self, admin, ids, n, guardian="parent@mail.pk", section=None):
        r = admin.post("/api/students", {
            "full_name": f"Student {n}", "admission_no": f"ADM-{n}", "admission_date": "2026-04-01",
            "section": section or ids["section"], "roll_number": str(n),
            "guardians": [{"full_name": "Guardian", "relation": "FATHER", "email": guardian,
                           "phone": "03001112233"}] if guardian else [],
        }, format="json")
        assert r.status_code == 201, r.content
        return r.data

