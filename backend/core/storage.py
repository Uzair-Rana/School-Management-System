"""One storage folder per school: <schema>/<kind>/<file> (blueprint 10, usage 5.4)."""
import os
import uuid

from django.conf import settings
from django.db import connection


def _path(kind, filename):
    ext = os.path.splitext(filename)[1].lower()[:10]
    return f"{connection.schema_name}/{kind}/{uuid.uuid4().hex}{ext}"


def receipts_path(instance, filename):
    return _path("receipts", filename)


def photos_path(instance, filename):
    return _path("photos", filename)


def documents_path(instance, filename):
    return _path("documents", filename)


def storage_bytes_by_kind(schema_name):
    root = os.path.join(settings.MEDIA_ROOT, schema_name)
    out = {}
    if not os.path.isdir(root):
        return out
    for kind in os.listdir(root):
        total = 0
        for dirpath, _, files in os.walk(os.path.join(root, kind)):
            total += sum(os.path.getsize(os.path.join(dirpath, f)) for f in files)
        out[kind] = total
    return out
