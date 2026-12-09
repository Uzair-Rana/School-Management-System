"""Platform settings: database values (console) over settings.PLATFORM_DEFAULTS, cached."""
from django.conf import settings
from django.core.cache import cache
from django_tenants.utils import schema_context

CACHE_KEY = "platform:settings"


def get_all():
    data = cache.get(CACHE_KEY)
    if data is None:
        from platform_core.models import PlatformSetting

        data = dict(settings.PLATFORM_DEFAULTS)
        with schema_context("public"):
            data.update({s.key: s.value for s in PlatformSetting.objects.all()})
        cache.set(CACHE_KEY, data, 300)
    return data


def get(key):
    return get_all().get(key, settings.PLATFORM_DEFAULTS.get(key))


def invalidate():
    cache.delete(CACHE_KEY)
