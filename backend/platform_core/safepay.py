"""Safepay (getsafepay.com): hosted checkout for Owner subscription invoices, plus webhook checks.

Flow
1. The Owner picks a plan; ``CheckoutView`` opens an invoice and calls ``start_checkout``.
   That creates a Safepay tracker for the invoice amount and returns the hosted checkout URL.
   The tracker id is stored on ``Invoice.gateway_tracker``.
2. The Owner pays on Safepay (card, JazzCash, Easypaisa, Raast...).
3. Safepay POSTs a signed ``payment.succeeded`` event to ``/api/webhooks/safepay``
   (public schema). ``handle_event`` checks the signature, finds the invoice by tracker
   and calls ``services.mark_invoice_paid``, which activates the plan.
   The browser redirect back to the app is only for the user; it never marks anything paid.

Settings (env): SAFEPAY_ENV (sandbox | production), SAFEPAY_API_KEY (public "client" key),
SAFEPAY_WEBHOOK_SECRET (Dashboard > Developers > Endpoints > shared secret).
SAFEPAY_API_BASE / SAFEPAY_INIT_PATH / SAFEPAY_CHECKOUT_PATH override the endpoints.

The webhook signature (X-SFPY-SIGNATURE, HMAC-SHA512, hex) follows Safepay's docs. The tracker
init call and checkout URL follow Safepay's classic hosted-checkout API; confirm them against a
sandbox payment before going live, and adjust the SAFEPAY_* paths if your account uses newer ones.
"""
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.conf import settings
from django.db import transaction

from core.audit import platform_audit

from .models import Invoice

log = logging.getLogger(__name__)

SIGNATURE_HEADER = "HTTP_X_SFPY_SIGNATURE"
PAID_EVENTS = {"payment.succeeded"}
PAID_STATES = {"PAID", "TRACKER_ENDED"}  # older payloads carry the state without a type


class SafepayError(Exception):
    pass


def enabled():
    return bool(settings.SAFEPAY_API_KEY and settings.SAFEPAY_WEBHOOK_SECRET)


def _api_base():
    if settings.SAFEPAY_API_BASE:
        return settings.SAFEPAY_API_BASE.rstrip("/")
    if settings.SAFEPAY_ENV == "production":
        return "https://api.getsafepay.com"
    return "https://sandbox.api.getsafepay.com"


# ---------------------------------------------------------------- checkout

def _post_json(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode() or "{}")
    except (urllib.error.URLError, ValueError) as e:
        raise SafepayError(f"Safepay request failed: {e}") from e


def start_checkout(invoice, *, return_url, cancel_url):
    """Create a Safepay tracker for ``invoice`` and return the hosted checkout URL."""
    if not enabled():
        raise SafepayError("Safepay is not configured.")
    data = _post_json(_api_base() + settings.SAFEPAY_INIT_PATH, {
        "client": settings.SAFEPAY_API_KEY,
        "amount": float(invoice.amount),
        "currency": invoice.currency,
        "environment": settings.SAFEPAY_ENV,
    })
    tracker = ((data.get("data") or {}).get("token") or "").strip()
    if not tracker:
        raise SafepayError(f"Safepay did not return a tracker: {data.get('status') or data}")
    invoice.gateway_tracker = tracker
    invoice.save(update_fields=["gateway_tracker"])
    query = urlencode({
        "env": settings.SAFEPAY_ENV,
        "beacon": tracker,
        "order_id": str(invoice.pk),
        "source": "custom",
        "redirect_url": return_url,
        "cancel_url": cancel_url,
    })
    return f"{_api_base()}{settings.SAFEPAY_CHECKOUT_PATH}?{query}"


# ---------------------------------------------------------------- webhook

def signature_valid(raw_body: bytes, signature: str) -> bool:
    """HMAC-SHA512 (hex) of the request body with the endpoint's shared secret.

    Safepay's docs sign the JSON of the payload; some of their samples re-serialize it, so the
    compact JSON of the whole event and of ``data`` are accepted too. Every candidate still
    needs the secret, so this does not weaken the check.
    """
    secret = settings.SAFEPAY_WEBHOOK_SECRET
    signature = (signature or "").strip().lower()
    if not (secret and signature):
        return False
    candidates = [raw_body]
    try:
        payload = json.loads(raw_body)
        candidates.append(json.dumps(payload, separators=(",", ":")).encode())
        if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
            candidates.append(json.dumps(payload["data"], separators=(",", ":")).encode())
    except ValueError:
        pass
    for msg in candidates:
        digest = hmac.new(secret.encode(), msg, hashlib.sha512).hexdigest()
        if hmac.compare_digest(digest, signature):
            return True
    return False


def _amount_matches(paid, invoice_amount):
    """Safepay may report rupees or paisa; accept either for the invoice's exact amount."""
    if paid in (None, ""):
        return True
    try:
        paid = Decimal(str(paid))
    except InvalidOperation:
        return False
    return paid in (invoice_amount, invoice_amount * 100)


def handle_event(payload):
    """Apply one verified event. Returns a short outcome string (for the response and logs)."""
    from . import services

    if not isinstance(payload, dict):
        return "ignored: not an object"
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    event = payload.get("type") or ""
    state = (data.get("state") or "").upper()
    if event not in PAID_EVENTS and not (not event and state in PAID_STATES):
        return f"ignored: {event or state or 'unknown'}"

    tracker = (data.get("tracker") or "").strip()
    order_id = str((data.get("metadata") or {}).get("order_id") or "").strip()

    with transaction.atomic():
        qs = Invoice.objects.select_for_update().select_related("school")
        invoice = qs.filter(gateway_tracker=tracker).first() if tracker else None
        if invoice is None and order_id.isdigit():
            invoice = qs.filter(pk=int(order_id)).first()
            if invoice and invoice.gateway_tracker and tracker and invoice.gateway_tracker != tracker:
                invoice = None  # the order id points at an invoice paid through another tracker
        if invoice is None:
            log.warning("Safepay event for unknown invoice: tracker=%s order=%s", tracker, order_id)
            return "ignored: unknown invoice"
        if invoice.status == Invoice.Status.PAID:
            return "ok: already paid"
        if invoice.status != Invoice.Status.DUE:
            platform_audit(None, "PAYMENT_ON_CLOSED_INVOICE", invoice.school, invoice=invoice.pk,
                           status=invoice.status, tracker=tracker, amount=str(data.get("amount")))
            return f"ignored: invoice is {invoice.status}"
        if not _amount_matches(data.get("amount"), invoice.amount):
            platform_audit(None, "PAYMENT_AMOUNT_MISMATCH", invoice.school, invoice=invoice.pk,
                           expected=str(invoice.amount), paid=str(data.get("amount")), tracker=tracker)
            return "ignored: amount mismatch"
        services.mark_invoice_paid(invoice, method="SAFEPAY", gateway_ref=tracker or order_id)
    return "ok: paid"
