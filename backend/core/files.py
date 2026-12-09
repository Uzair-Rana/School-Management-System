"""Serves a school's uploaded files only to signed-in members of that school.

Receipts are visible to the Admin, the Owner and whoever uploaded them. In
production, swap this for short-lived signed URLs on S3-compatible storage.
"""
import mimetypes
import os

from django.conf import settings
from django.db import connection
from django.http import FileResponse, Http404
from rest_framework.views import APIView


class ProtectedFileView(APIView):
    allow_in_read_only = True

    def get(self, request, path):
        path = path.replace("\\", "/")
        if ".." in path.split("/") or not path.startswith(connection.schema_name + "/"):
            raise Http404
        kind = path.split("/")[1] if path.count("/") >= 2 else ""
        if kind == "papers":
            raise Http404  # exam papers are encrypted and only served through the papers API
        if kind == "receipts" and request.user.role not in ("ADMIN", "OWNER"):
            from fees.models import FeePayment

            if not FeePayment.objects.filter(receipt_image=path, submitted_by=request.user).exists():
                raise Http404
        full = os.path.join(settings.MEDIA_ROOT, path)
        if not os.path.isfile(full):
            raise Http404
        return FileResponse(open(full, "rb"), content_type=mimetypes.guess_type(full)[0] or "application/octet-stream")
