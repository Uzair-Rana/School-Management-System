"""SMS gateway hook. Set SMS_API_URL / SMS_API_KEY to connect a provider; otherwise messages are logged."""
import json
import logging
import os
import urllib.request

from .whatsapp import normalize_pk_number

log = logging.getLogger(__name__)

TEXT = {
    "notice": "{school}: {title} - {body}",
    "timetable_change": "{school}: timetable change for {section}. {change}",
    "paper_submitted": "{teacher} sent {paper} for composition.",
    "paper_status": "Your paper {paper} {status}.",
    "cover_needed": "{body}",
    "cover_assigned": "{body}",
    "leave_request": "{title}: {body}",
    "leave_decision": "{body}",
    "absent_alert": "{student} was marked {status} on {date}. Reason: {reply_link}",
    "fee_receipt": "Received Rs {amount} for {student} ({month}). Receipt {receipt_no}.",
    "fee_due": "Fee Rs {amount} for {student} ({month}) is due {due_date}.",
    "fee_overdue": "Fee Rs {amount} for {student} ({month}) is overdue.",
}


class _Safe(dict):
    def __missing__(self, key):
        return ""


def send_sms(number, template, payload):
    text = TEXT.get(template, "{body}").format_map(_Safe(payload))[:480]
    url, key = os.environ.get("SMS_API_URL"), os.environ.get("SMS_API_KEY")
    to = normalize_pk_number(number)
    if not url:
        log.info("[sms:dev] to=%s text=%s", to, text)
        return "dev-sms"
    req = urllib.request.Request(url, data=json.dumps({"to": to, "text": text}).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read() or b"{}").get("id", "sent")
