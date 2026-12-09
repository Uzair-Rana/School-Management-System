"""All messages go through one Celery queue with retries and a delivery log (blueprint 7.2).

Each school chooses which alerts go by WhatsApp and which by free app push
(AlertPreference). When the month's WhatsApp allowance is used up, messages
fall back to email / push instead of failing silently.
"""
from django.db import connection, transaction
from django.utils import timezone

from core import entitlements
from core.audit import current_school

from .models import AlertPreference, Channel, ChannelPolicy, MessageLog

# Default channel per template, used when the school has not chosen one.
DEFAULT_CHANNELS = {
    "invite": Channel.WHATSAPP,
    "absent_alert": Channel.WHATSAPP,
    "fee_receipt": Channel.WHATSAPP,
    "fee_due": Channel.WHATSAPP,
    "fee_overdue": Channel.WHATSAPP,
    "notice": Channel.PUSH,
    "timetable_change": Channel.WHATSAPP,
    "paper_submitted": Channel.PUSH,
    "paper_status": Channel.PUSH,
    "cover_needed": Channel.PUSH,
    "cover_assigned": Channel.WHATSAPP,
    "leave_request": Channel.PUSH,
    "leave_decision": Channel.PUSH,
    "daily_digest": Channel.PUSH,
}


def whatsapp_used_this_month():
    start = timezone.localdate().replace(day=1)
    return MessageLog.objects.filter(
        channel=Channel.WHATSAPP, created_at__date__gte=start,
        status__in=[MessageLog.Status.SENT, MessageLog.Status.DELIVERED, MessageLog.Status.READ,
                    MessageLog.Status.QUEUED],
    ).count()


GROUP_FOR_ROLE = {"PARENT": "PARENTS", "TEACHER": "TEACHERS", "STUDENT": "STUDENTS", "ADMIN": "ADMINS",
                  "OWNER": "ADMINS"}
POLICY_CHANNELS = (Channel.WHATSAPP, Channel.SMS, Channel.EMAIL)


def policy(channel):
    obj, _ = ChannelPolicy.objects.get_or_create(channel=channel)
    return obj


def allowed_on(user, channel, pol=None):
    """WhatsApp-status-style privacy: may this person receive messages on this channel?"""
    if channel not in POLICY_CHANNELS or user is None:
        return True
    pol = pol or policy(channel)
    if not pol.enabled:
        return False
    uid = str(user.pk)
    if pol.mode == ChannelPolicy.Mode.EVERYONE:
        return True
    if pol.mode == ChannelPolicy.Mode.GROUPS:
        return GROUP_FOR_ROLE.get(user.role) in (pol.groups or [])
    if pol.mode == ChannelPolicy.Mode.EXCEPT:
        return uid not in (pol.people or [])
    return uid in (pol.people or [])  # ONLY


def auto_notice_channels():
    """Channels the Owner set to send every notice automatically."""
    return [p.channel for p in ChannelPolicy.objects.filter(enabled=True, auto_send_notices=True)]


def channels_for(template):
    """Every channel the Owner chose for this message (several allowed). [] when switched off."""
    pref = AlertPreference.objects.filter(template=template).first()
    if pref is None:
        return [DEFAULT_CHANNELS.get(template, Channel.WHATSAPP)]
    return pref.channel_list() if pref.enabled else []


def channel_for(template):
    """First chosen channel (kept for older callers)."""
    chosen = channels_for(template)
    return chosen[0] if chosen else None


def notify(template, payload, *, phone="", email="", user=None, channel=None):
    """Queue a message. With ``channel`` it goes on that channel only; otherwise on every channel the
    Owner chose for ``template``. Returns the first MessageLog created (or None)."""
    if channel:
        return _notify_one(template, payload, phone=phone, email=email, user=user, channel=channel)
    first, used = None, set()
    for ch in channels_for(template):
        msg = _notify_one(template, payload, phone=phone, email=email, user=user, channel=ch, skip=used)
        if msg is not None:
            used.add(msg.channel)
            first = first or msg
    return first


def _notify_one(template, payload, *, phone="", email="", user=None, channel=None, skip=()):
    """Queue one message. Apply privacy, plan and allowance rules, log it, send after commit.
    ``skip``: channels this message already went out on (no duplicate email after a fallback)."""
    from .tasks import send_message

    phone = phone or (getattr(user, "whatsapp_number", "") or getattr(user, "phone", "") if user else "")
    email = email or (user.email if user else "")
    if channel is None:
        return None

    # Privacy rules: someone excluded from WhatsApp / SMS / email does not get this message there.
    # Notices are simply not sent on that channel; alerts (absence, fees) fall back to email.
    if user is not None and channel in POLICY_CHANNELS and not allowed_on(user, channel):
        if template == "notice" or channel == Channel.EMAIL:
            return None
        channel = Channel.EMAIL if allowed_on(user, Channel.EMAIL) else None
        if channel is None:
            return None

    if channel == Channel.WHATSAPP:
        school = current_school()
        allowance = entitlements.get(school).get("whatsapp_month") if school else None
        if not phone:
            channel = Channel.EMAIL
        elif template != "invite" and not entitlements.has_feature(school, "whatsapp_alerts"):
            channel = Channel.EMAIL  # plan without WhatsApp alerts
            payload = {**payload, "_fallback": "plan_without_whatsapp"}
        elif allowance is not None and whatsapp_used_this_month() >= int(allowance):
            channel = Channel.EMAIL  # allowance used: fall back, the console shows it per school
            payload = {**payload, "_fallback": "whatsapp_allowance_reached"}

    if channel in skip:
        return None

    to = phone if channel in (Channel.WHATSAPP, Channel.SMS) else email
    if channel == Channel.PUSH:
        to = str(user.pk) if user else email
    if not to:
        return MessageLog.objects.create(
            to_number="-", channel=channel, template=template, payload=payload,
            status=MessageLog.Status.SKIPPED, error="No contact for this channel",
        )

    msg = MessageLog.objects.create(to_number=to, channel=channel, template=template, payload=payload)
    schema = connection.schema_name
    transaction.on_commit(lambda: send_message.delay(schema, msg.pk))
    return msg
