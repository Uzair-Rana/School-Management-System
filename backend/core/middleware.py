"""Picks the school schema for each request.

Order:
1. ``X-School: <schema_name>`` header, used by the single-login web app
   (app.yourdomain.pk) and the mobile apps, which talk to one API host.
2. The request host via the Domain table (greenfield.yourdomain.pk).
3. Otherwise the public schema (platform console, login, public webhooks).

Tokens carry the schema they were issued for (core.auth), so a header pointing
at another school cannot reuse a token.
"""
from django.db import connection
from django.http import JsonResponse
from django_tenants.middleware.main import TenantMainMiddleware
from django_tenants.utils import get_public_schema_name, get_tenant_model


class SchoolTenantMiddleware(TenantMainMiddleware):
    HEADER = "HTTP_X_SCHOOL"

    def process_request(self, request):
        schema = (request.META.get(self.HEADER) or "").strip().lower()
        if schema and schema != get_public_schema_name():
            connection.set_schema_to_public()
            tenant = get_tenant_model().objects.filter(schema_name=schema).first()
            if tenant is None:
                return JsonResponse({"detail": "Unknown school."}, status=404)
            tenant.domain_url = self.hostname_from_request(request)
            request.tenant = tenant
            connection.set_tenant(tenant)
            self.setup_url_routing(request)
            return None
        return super().process_request(request)
