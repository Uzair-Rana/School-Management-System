"""CSV export (plan feature data_export). Excel opens these directly."""
import csv

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import HttpResponse
from rest_framework.exceptions import PermissionDenied

from core import entitlements
from core.audit import audit, current_school


def wants_export(request):
    return request.query_params.get("export") == "csv"


def csv_response(request, filename, header, rows):
    try:
        entitlements.require_feature(current_school(), "data_export")
    except DjangoPermissionDenied as e:
        raise PermissionDenied(str(e))
    if request.user.role not in ("OWNER", "ADMIN"):
        raise PermissionDenied("Only the Owner and Admin can export.")
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp.write("﻿")  # BOM so Excel reads UTF-8 names correctly
    w = csv.writer(resp)
    w.writerow(header)
    n = 0
    for r in rows:
        w.writerow(r)
        n += 1
    audit(request.user, "EXPORT", filename, rows=n)
    return resp
