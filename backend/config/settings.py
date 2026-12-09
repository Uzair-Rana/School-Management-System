"""
Settings for the School & Academy SaaS ERP.

Tenancy: django-tenants, one PostgreSQL schema per school (blueprint section 10).
- The public schema holds platform data: plans, schools, subscriptions, usage,
  the login directory, and platform staff accounts.
- Each school schema holds that school's people and records.
"""
import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """Minimal .env reader (KEY=VALUE lines); real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def env(key, default=None):
    return os.environ.get(key, default)


def env_bool(key, default=False):
    return str(env(key, "1" if default else "0")).lower() in ("1", "true", "yes", "on")


def env_list(key, default=""):
    return [x.strip() for x in env(key, default).split(",") if x.strip()]


# Debug is off unless DJANGO_DEBUG=1 is set (local .env and docker-compose set it), so a
# server started without configuration never shows debug pages to the public.
DEBUG = env_bool("DJANGO_DEBUG", False)

_DEV_SECRET_KEY = "dev-insecure-secret-key-change-me"
_PLACEHOLDER_SECRET_KEYS = {_DEV_SECRET_KEY, "change-me", "changeme", "secret"}
SECRET_KEY = env("DJANGO_SECRET_KEY", "") or (_DEV_SECRET_KEY if DEBUG else "")
if not DEBUG and (SECRET_KEY in _PLACEHOLDER_SECRET_KEYS or len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5):
    # Login tokens are signed with this key: a known or weak key lets anyone forge a login
    # for any school (core.auth), so production refuses to start without a real one.
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a random value of at least 50 characters when DJANGO_DEBUG is off. "
        "Generate one with: python -c \"from django.core.management.utils import get_random_secret_key; "
        "print(get_random_secret_key())\""
    )
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", ".localhost,127.0.0.1")

# Base domain: schools get <subdomain>.BASE_DOMAIN, the console is admin.BASE_DOMAIN,
# the single login page is app.BASE_DOMAIN.
BASE_DOMAIN = env("BASE_DOMAIN", "localhost")
FRONTEND_URL = env("FRONTEND_URL", "http://localhost:5173")

# ---------------------------------------------------------------- tenancy
SHARED_APPS = [
    "django_tenants",
    "platform_core",
    # accounts is in both lists: the public schema's user table holds
    # platform staff, each school schema's user table holds that school's people.
    "accounts",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "rest_framework",
    "corsheaders",
]

TENANT_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "accounts",
    "academics",
    "attendance",
    "fees",
    "notifications",
    "papers",
]

INSTALLED_APPS = list(SHARED_APPS) + [a for a in TENANT_APPS if a not in SHARED_APPS]

TENANT_MODEL = "platform_core.School"
TENANT_DOMAIN_MODEL = "platform_core.Domain"
PUBLIC_SCHEMA_NAME = "public"
PUBLIC_SCHEMA_URLCONF = "config.urls_public"
ROOT_URLCONF = "config.urls_tenant"
SHOW_PUBLIC_IF_NO_TENANT_FOUND = True

DATABASE_ROUTERS = ("django_tenants.routers.TenantSyncRouter",)

DATABASES = {
    "default": {
        "ENGINE": "django_tenants.postgresql_backend",
        "NAME": env("POSTGRES_DB", "school_erp"),
        "USER": env("POSTGRES_USER", "school_erp"),
        "PASSWORD": env("POSTGRES_PASSWORD", "school_erp"),
        "HOST": env("DATABASE_URL_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
    }
}

MIDDLEWARE = [
    # Must be first: picks the school schema from the X-School header or subdomain.
    "core.middleware.SchoolTenantMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Karachi"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
# Files are kept in one folder per school (see core.storage).
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------- API
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("core.auth.SchoolJWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
        "core.permissions.SubscriptionAllows",
    ),
    "DEFAULT_PAGINATION_CLASS": "core.pagination.Pagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_RATES": {"login": "30/min", "password_reset": "5/min", "invite_accept": "20/min"},
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=14),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:5174")
CORS_ALLOW_HEADERS = (
    "accept", "authorization", "content-type", "origin", "x-csrftoken", "x-requested-with", "x-school",
)

# ---------------------------------------------------------------- payments (platform_core.safepay)
SAFEPAY_ENV = env("SAFEPAY_ENV", "sandbox")  # sandbox | production
SAFEPAY_API_KEY = env("SAFEPAY_API_KEY", "")
SAFEPAY_WEBHOOK_SECRET = env("SAFEPAY_WEBHOOK_SECRET", "")
SAFEPAY_API_BASE = env("SAFEPAY_API_BASE", "")  # empty: picked from SAFEPAY_ENV
SAFEPAY_INIT_PATH = env("SAFEPAY_INIT_PATH", "/order/v1/init")
SAFEPAY_CHECKOUT_PATH = env("SAFEPAY_CHECKOUT_PATH", "/components")

# ---------------------------------------------------------------- cache / celery
REDIS_URL = env("REDIS_URL", "redis://localhost:6379/0")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache" if not env_bool("USE_LOCMEM_CACHE") else
        "django.core.cache.backends.locmem.LocMemCache",
        # Keys are built explicitly with the school id (core.entitlements), so the
        # console can clear a school's cached limits from the public schema.
        "LOCATION": REDIS_URL,
    }
}

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", False)
if CELERY_TASK_ALWAYS_EAGER:
    # Local development without Redis: run tasks inline, no broker or result store.
    CELERY_BROKER_URL = "memory://"
    CELERY_RESULT_BACKEND = None
    CELERY_TASK_EAGER_PROPAGATES = False
CELERY_TIMEZONE = TIME_ZONE

# ---------------------------------------------------------------- email
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend" if env("EMAIL_HOST") else
    "django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = env("EMAIL_HOST", "")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = True
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "no-reply@localhost")

# ---------------------------------------------------------------- integrations
WHATSAPP_TOKEN = env("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = env("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_API_VERSION = env("WHATSAPP_API_VERSION", "v21.0")
VAULT_MASTER_KEY = env("VAULT_MASTER_KEY", "")

# Platform defaults; every value can be overridden in the console (PlatformSetting).
PLATFORM_DEFAULTS = {
    "trial_days": 30,
    "grace_days": 7,          # Grace: overdue 1-7 days
    "read_only_until_day": 30,  # Read-only: overdue 8-30 days, then Suspended
    "retention_days": 90,     # Cancelled: data kept 90 days
    "invite_expiry_hours": 72,
    "maintenance_mode": False,
    "banner": "",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
