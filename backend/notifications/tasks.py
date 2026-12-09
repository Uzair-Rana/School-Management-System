import logging

from celery import shared_task
from django.core.mail import send_mail
from django_tenants.utils import schema_context

from .models import Channel, MessageLog
from .whatsapp import WhatsAppError, send_template

log = logging.getLogger(__name__)

EMAIL_SUBJECTS = {
    "invite": "You have been invited to {school}",
    "absent_alert": "Attendance alert: {student}",
    "fee_receipt": "Fee receipt {receipt_no}",
    "fee_due": "Fee reminder: {student}",
    "fee_overdue": "Fee overdue: {student}",
    "notice": "{title}",
    "timetable_change": "Timetable change: {section}",
    "paper_submitted": "New exam paper for composition",
    "paper_status": "Your exam paper: {paper}",
    "cover_needed": "{title}",
    "cover_assigned": "{title}",
    "leave_request": "{title}",
    "leave_decision": "{title}",
    "password_reset": "Your password reset code",
}

EMAIL_BODIES = {
    "invite": "Hello {name},\n\nYou have been added to {school} as {role}.\n"
              "Open this link within 72 hours to set your password:\n{link}\n",
    "absent_alert": "Dear {guardian},\n\n{student} was marked {status} on {date}.\n"
                    "Tell the school the reason here: {reply_link}\n",
    "fee_receipt": "Payment received for {student}: Rs {amount} for {month}.\n"
                   "Receipt no. {receipt_no}. Remaining balance: Rs {balance}.\n",
    "fee_due": "Fee of Rs {amount} for {student} ({month}) is due on {due_date}.\n",
    "fee_overdue": "Fee of Rs {amount} for {student} ({month}) is overdue. Late fee: Rs {late_fee}.\n",
    "notice": "{body}\n",
    "timetable_change": "{school}: the timetable of {section} has changed.\n{change}\n",
    "password_reset": "Your code is {code}. It expires in 15 minutes.\n",
}


class _Safe(dict):
    def __missing__(self, key):
        return ""


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_password_reset_email(self, email, code):
    """Sent directly, never written to MessageLog, so nobody can read the code later."""
    try:
        send_mail(EMAIL_SUBJECTS["password_reset"], EMAIL_BODIES["password_reset"].format(code=code), None, [email])
    except OSError as e:
        raise self.retry(exc=e)


@shared_task(bind=True, max_retries=5, default_retry_delay=60)
def send_message(self, schema_name, message_id):
    with schema_context(schema_name):
        msg = MessageLog.objects.filter(pk=message_id).first()
        if msg is None or msg.status not in (MessageLog.Status.QUEUED, MessageLog.Status.FAILED):
            return
        try:
            if msg.channel == Channel.WHATSAPP:
                msg.provider_id = send_template(msg.to_number, msg.template, msg.payload)
            elif msg.channel == Channel.EMAIL:
                p = _Safe(msg.payload)
                send_mail(
                    EMAIL_SUBJECTS.get(msg.template, msg.template).format_map(p),
                    EMAIL_BODIES.get(msg.template, "{body}").format_map(p),
                    None, [msg.to_number],
                )
            elif msg.channel == Channel.SMS:
                # SMS gateway (e.g. a local aggregator) is connected in notifications/sms.py when available;
                # until then the message is logged like WhatsApp in development.
                from .sms import send_sms

                msg.provider_id = send_sms(msg.to_number, msg.template, msg.payload)
            elif msg.channel == Channel.PUSH:
                # Push goes through Expo once the mobile app ships (Release 2); in-app
                # notifications read MessageLog meanwhile.
                pass
            msg.status = MessageLog.Status.SENT
            msg.error = ""
            msg.save(update_fields=["status", "provider_id", "error"])
        except (WhatsAppError, OSError) as e:
            msg.status = MessageLog.Status.FAILED
            msg.error = str(e)[:1000]
            msg.save(update_fields=["status", "error"])
            log.warning("message %s failed: %s", message_id, e)
            raise self.retry(exc=e)
