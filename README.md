# School & Academy SaaS ERP

A multi-tenant SaaS that runs a school or academy. This repository holds **Release 1 (Pilot)** of the blueprint:
accounts and the invite-only hierarchy, subscription rules, the Platform Admin console with the plans editor, academics
and the student lifecycle, teacher attendance with WhatsApp absence alerts, fees and receipts, notices.

```
backend/    Django 6 + DRF, django-tenants (one PostgreSQL schema per school), Celery + Redis
frontend/   React 18 + Vite + Tailwind: console, Owner, Admin, Teacher, Parent and Student portals
```

## Run locally (Windows, no Docker)

You need PostgreSQL (any recent version). Redis is optional in development.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        # set POSTGRES_* to your database; keep USE_LOCMEM_CACHE=1 and CELERY_TASK_ALWAYS_EAGER=1 without Redis
.venv\Scripts\python manage.py migrate_schemas --shared
.venv\Scripts\python manage.py bootstrap_platform --email you@example.com --password "Your-Strong-Pass"
.venv\Scripts\python manage.py seed_demo                  # optional demo school
.venv\Scripts\python manage.py runserver 8000

cd ..\frontend
npm install
npx vite --port 5174
```

Open http://localhost:5174 (school login) or http://localhost:5174/console/login (platform console).

Demo logins after `seed_demo` (password `Demo-2026!`): `owner@demo.pk`, `admin@demo.pk`, `teacher@demo.pk`,
`parent@demo.pk`, `student@demo.pk`.

With Docker: `docker compose up --build`.

Tests (need PostgreSQL): `cd backend && .venv\Scripts\python manage.py test tests`

### Production settings

Debug mode is off unless `DJANGO_DEBUG=1` is set. With debug off, the server refuses to start until
`DJANGO_SECRET_KEY` is a random value of at least 50 characters (it signs every login token, so a known key
would let anyone log in to any school). Generate one with:

```powershell
.venv\Scripts\python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Keep the key secret and the same across all servers and workers; changing it signs everyone out.

## Agencies, plans and features

- **Agency** = one Owner's school or academy (one PostgreSQL schema). The Owner sets its name under
  *Agency settings*. The new name shows in every portal and in your console straight away, and the console's
  activity log records the rename.
- Each agency has a unique **URL name**: `http://localhost:5174/a/<url-name>` opens that agency's own login page
  (and `<url-name>.yourdomain.pk` in production). It is generated from the agency name when you add the agency. The Owner can
  change it on plans with *Custom agency URL*.
- **Packages** (Basic, Silver, Gold, Diamond, and any you add) are edited in *Console → Plans & pricing*: price,
  card colour, tagline, "most popular" ribbon, every limit and every feature. Owners see them as cards on their
  dashboard and upgrade from there; the new plan applies when the invoice is paid.
- **Features are enforced on the server** (`core.entitlements.FEATURE_CATALOG`, `RequiresFeature`): WhatsApp alerts,
  CSV import, automatic fee reminders, online fee payment, analytics, activity log, CSV export, custom agency URL.
  Locked features show a 🔒 and an upgrade prompt. A per-agency deal in the console can switch any feature on.

## Dummy data

```powershell
.venv\Scripts\python manage.py seed_bulk                # 7 agencies across all plans and subscription states
.venv\Scripts\python manage.py seed_bulk --only demo    # just fill the demo agency
```

Every login uses the password `Demo-2026!`. Each agency has `owner@<agency>.pk`, `admin@<agency>.pk` and
`teacher1@<agency>.pk`. Parent emails are on the Students screen. The demo agency's emails end in `@demo.pk`.

## How access works

- **Hierarchy (blueprint 3):** Platform → Owner → Admin → Teacher / Student / Parent. `accounts.models.CAN_CREATE` is the
  single rule; the API refuses anything else. Guardian emails become Parent logins, and siblings share one login.
- **Invite-only (4.1):** an invite link is valid for 72 hours (configurable). Removing someone disables the login and signs
  out every device at once (`token_version`).
- **One login page:** `POST /api/auth/login` finds the school from the email (`LoginDirectory`). After login the web app
  sends `X-School: <schema>` on every request; school subdomains also work.
- **Subscription gate (4.2):** `core.permissions.SubscriptionAllows` runs on every request. Trial / Active / Grace give full
  access. Read-only allows reads, plus parents paying fees. Suspended lets in only the Owner, on the billing page. A daily
  Celery sweep moves statuses using the day counts set in the console.
- **Plan limits and features:** `core.entitlements` merges plan → per-school deal → add-ons, cached in Redis and cleared
  on every console change.

## Background jobs (Celery beat)

| Task | When |
|---|---|
| `platform_core.tasks.sweep_subscription_statuses` | hourly |
| `platform_core.tasks.snapshot_usage_all_schools` | hourly (console usage charts) |
| `fees.tasks.run_reminder_ladder_all_schools` | daily 09:00 |
| `notifications.tasks.send_message` | every WhatsApp / email, with retries |

Run `celery -A config worker -l info` and `celery -A config beat -l info` when Redis is available.

## Integrations still to connect

- **WhatsApp:** set `WHATSAPP_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID`, and have Meta approve the templates listed in
  `notifications/whatsapp.py`. Without them, messages are logged to the console and marked sent.
- **Email:** set `EMAIL_HOST`. Otherwise emails print to the console.
- **Payment gateways** (JazzCash, Easypaisa, PayFast, Stripe) need merchant accounts. Release 1 covers parents paying by
  Raast / bank with a receipt upload and Admin verification, plus the cash counter. Subscription invoices are marked paid
  from the console. A gateway webhook only needs to call `platform_core.services.mark_invoice_paid`.

## Not in Release 1 (blueprint section 8)

Exams and report cards, Past Papers Vault, timetable, payroll and extra classes, expenses and P&L, biometric agent,
mobile apps, two-step login, public school website, Urdu interface.
