"""School schema: message log and alert channel choices (blueprint 7.2, 9.3)."""
from django.db import models


class Channel(models.TextChoices):
    WHATSAPP = "WHATSAPP"
    SMS = "SMS"
    PUSH = "PUSH"
    EMAIL = "EMAIL"


class MessageLog(models.Model):
    class Status(models.TextChoices):
        QUEUED = "QUEUED"
        SENT = "SENT"
        DELIVERED = "DELIVERED"
        READ = "READ"
        FAILED = "FAILED"
        SKIPPED = "SKIPPED"

    to_number = models.CharField(max_length=120)  # phone number or email address
    channel = models.CharField(max_length=10, choices=Channel.choices)
    template = models.CharField(max_length=60)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.QUEUED)
    provider_id = models.CharField(max_length=120, blank=True, db_index=True)
    error = models.TextField(blank=True)
    cost = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class AlertPreference(models.Model):
    """Per school: which alert goes by WhatsApp and which by free app push, to control cost."""

    template = models.CharField(max_length=60, unique=True)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.WHATSAPP)  # legacy single choice
    # Every channel this message goes out on (the Owner can pick several, e.g. WhatsApp + SMS + app).
    channels = models.JSONField(default=list, blank=True)
    enabled = models.BooleanField(default=True)
    updated_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True, null=True)

    def channel_list(self):
        return self.channels or [self.channel]


class ChannelPolicy(models.Model):
    """Who may receive messages on a channel, like WhatsApp status privacy. Set by the Owner.

    mode EVERYONE: everyone · GROUPS: only these groups · EXCEPT: everyone except these people
    · ONLY: only these people. ``auto_send_notices`` sends every notice on this channel automatically.
    """

    class Mode(models.TextChoices):
        EVERYONE = "EVERYONE", "Everyone"
        GROUPS = "GROUPS", "Only these groups"
        EXCEPT = "EXCEPT", "Everyone except…"
        ONLY = "ONLY", "Only these people"

    channel = models.CharField(max_length=10, choices=Channel.choices, unique=True)
    enabled = models.BooleanField(default=True)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.EVERYONE)
    groups = models.JSONField(default=list, blank=True)  # PARENTS, TEACHERS, STUDENTS, ADMINS
    people = models.JSONField(default=list, blank=True)  # user ids for EXCEPT / ONLY
    auto_send_notices = models.BooleanField(default=False)
    updated_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
