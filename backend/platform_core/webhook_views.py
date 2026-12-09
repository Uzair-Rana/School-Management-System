"""Payment gateway webhooks (public schema, no login: the signature is the authentication)."""
import json
import logging

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import safepay

log = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def safepay_webhook(request):
    if not safepay.enabled():
        return JsonResponse({"detail": "Safepay is not configured."}, status=503)
    raw = request.body
    if not safepay.signature_valid(raw, request.META.get(safepay.SIGNATURE_HEADER, "")):
        log.warning("Safepay webhook with a bad signature from %s", request.META.get("REMOTE_ADDR"))
        return JsonResponse({"detail": "Invalid signature."}, status=401)
    try:
        payload = json.loads(raw)
    except ValueError:
        return JsonResponse({"detail": "Invalid JSON."}, status=400)
    outcome = safepay.handle_event(payload)
    log.info("Safepay webhook %s: %s", payload.get("token") if isinstance(payload, dict) else "?", outcome)
    # 200 for everything verified, so Safepay stops retrying events we chose to ignore.
    return JsonResponse({"received": True, "result": outcome})
