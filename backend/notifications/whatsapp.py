"""Meta WhatsApp Cloud API client (template messages).

Every template must be approved by Meta before use (blueprint 7.2). Template
names used by the product are listed in TEMPLATES; create them in WhatsApp
Manager with the same parameter order.
"""
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings

log = logging.getLogger(__name__)

# template name -> ordered payload keys sent as body parameters
TEMPLATES = {
    "invite": ["name", "school", "role", "link"],
    "absent_alert": ["guardian", "student", "date", "status", "reply_link"],
    "fee_receipt": ["student", "amount", "month", "receipt_no", "balance"],
    "fee_due": ["student", "amount", "month", "due_date"],
    "fee_overdue": ["student", "amount", "month", "late_fee"],
    "notice": ["school", "title", "body"],
    "timetable_change": ["school", "section", "change"],
    "paper_submitted": ["teacher", "paper"],
    "paper_status": ["paper", "status"],
    "cover_needed": ["teacher", "date", "lectures"],
    "cover_assigned": ["lecture", "for"],
    "leave_request": ["from", "body"],
    "leave_decision": ["status"],
}


class WhatsAppError(Exception):
    pass


def is_configured():
    return bool(settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID)


def normalize_pk_number(number):
    """03001234567 / +92 300 1234567 -> 923001234567"""
    digits = "".join(ch for ch in (number or "") if ch.isdigit())
    if digits.startswith("0") and len(digits) == 11:
        digits = "92" + digits[1:]
    return digits


def send_template(to_number, template, payload, language="en"):
    """Returns the provider message id. Raises WhatsAppError on failure."""
    keys = TEMPLATES.get(template, list(payload.keys()))
    body = {
        "messaging_product": "whatsapp",
        "to": normalize_pk_number(to_number),
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": language},
            "components": [{
                "type": "body",
                "parameters": [{"type": "text", "text": str(payload.get(k, ""))[:1024]} for k in keys],
            }],
        },
    }
    if not is_configured():
        log.info("[whatsapp:dev] to=%s template=%s payload=%s", body["to"], template, payload)
        return "dev-" + template

    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise WhatsAppError(e.read().decode(errors="replace")[:500]) from e
    except urllib.error.URLError as e:
        raise WhatsAppError(str(e)) from e
    try:
        return data["messages"][0]["id"]
    except (KeyError, IndexError) as e:
        raise WhatsAppError(f"Unexpected response: {data}") from e
