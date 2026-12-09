from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core import entitlements
from core.permissions import HasRole, ReadOnlyFor, SubscriptionAllows

from .models import AlertPreference, ChannelPolicy, MessageLog
from .services import DEFAULT_CHANNELS, whatsapp_used_this_month


# Payload keys that grant access (invite links, reset codes): never shown in the log.
SECRET_KEYS = {"link", "code", "reply_link", "token"}


class MessageLogSerializer(serializers.ModelSerializer):
    payload = serializers.SerializerMethodField()

    class Meta:
        model = MessageLog
        fields = ["id", "to_number", "channel", "template", "payload", "status", "error", "cost", "created_at"]

    def get_payload(self, obj):
        return {k: ("[hidden]" if k in SECRET_KEYS else v) for k, v in (obj.payload or {}).items()}


def _who(obj):
    u = getattr(obj, "updated_by", None)
    return f"{u.display_name} ({u.role.lower()})" if u else None


class AlertPreferenceSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.SerializerMethodField()
    channels = serializers.ListField(child=serializers.ChoiceField(choices=["WHATSAPP", "SMS", "EMAIL", "PUSH"]),
                                     required=False)

    class Meta:
        model = AlertPreference
        fields = ["id", "template", "channel", "channels", "enabled", "updated_by_name", "updated_at"]
        read_only_fields = ["updated_at"]

    def get_updated_by_name(self, obj):
        return _who(obj)

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data["channels"] = obj.channel_list()
        return data

    def validate(self, attrs):
        if "channels" in attrs:
            chosen = list(dict.fromkeys(attrs["channels"]))  # keep order, drop repeats
            if not chosen:
                raise serializers.ValidationError({"channels": "Pick at least one channel, or switch the message off."})
            attrs["channels"] = chosen
            attrs["channel"] = chosen[0]
        elif "channel" in attrs:
            attrs["channels"] = [attrs["channel"]]
        return attrs


class MessageLogViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Delivery log for the Admin and Owner."""

    serializer_class = MessageLogSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("ADMIN", "OWNER")]

    def get_queryset(self):
        qs = MessageLog.objects.all()
        for f in ("channel", "status", "template"):
            if v := self.request.query_params.get(f):
                qs = qs.filter(**{f: v})
        return qs

    @action(detail=False, methods=["get"])
    def usage(self, request):
        allowance = entitlements.get(request.tenant).get("whatsapp_month")
        return Response({"whatsapp_this_month": whatsapp_used_this_month(), "whatsapp_allowance": allowance})


class AlertPreferenceViewSet(viewsets.ModelViewSet):
    """Choose WhatsApp or free app push per alert, to control cost."""

    serializer_class = AlertPreferenceSerializer
    pagination_class = None
    permission_classes = [IsAuthenticated, SubscriptionAllows, ReadOnlyFor]
    write_roles = ("OWNER", "ADMIN")  # shared settings: Owner and Admin edit the same rows
    read_roles = ()

    def perform_update(self, serializer):
        from core.audit import audit

        p = serializer.save(updated_by=self.request.user)
        audit(self.request.user, "ALERT_SETTINGS", p.template, channels=p.channel_list(), enabled=p.enabled)

    def get_queryset(self):
        for template, channel in DEFAULT_CHANNELS.items():
            AlertPreference.objects.get_or_create(template=template, defaults={"channel": channel, "channels": [channel]})
        return AlertPreference.objects.order_by("template")



class ChannelPolicySerializer(serializers.ModelSerializer):
    updated_by_name = serializers.SerializerMethodField()
    reach = serializers.SerializerMethodField()
    people_detail = serializers.SerializerMethodField()

    class Meta:
        model = ChannelPolicy
        fields = ["id", "channel", "enabled", "mode", "groups", "people", "auto_send_notices", "reach",
                  "people_detail", "updated_by_name", "updated_at"]
        read_only_fields = ["channel"]

    def validate_groups(self, v):
        bad = set(v) - {"PARENTS", "TEACHERS", "STUDENTS", "ADMINS"}
        if bad:
            raise serializers.ValidationError(f"Unknown groups: {', '.join(sorted(bad))}")
        return sorted(set(v))

    def validate_people(self, v):
        from accounts.models import User

        ids = [str(x) for x in v]
        found = {str(u) for u in User.objects.filter(id__in=ids).values_list("id", flat=True)}
        if set(ids) - found:
            raise serializers.ValidationError("Some selected people do not exist.")
        return ids

    def get_reach(self, obj):
        """How many active people this rule lets receive messages, per group."""
        from accounts.models import User

        from .services import GROUP_FOR_ROLE, allowed_on

        out = {"PARENTS": 0, "TEACHERS": 0, "STUDENTS": 0, "ADMINS": 0}
        for u in User.objects.filter(is_active=True).exclude(role="").only("id", "role"):
            if allowed_on(u, obj.channel, obj):
                out[GROUP_FOR_ROLE[u.role]] += 1
        return out

    def get_updated_by_name(self, obj):
        return _who(obj)

    def get_people_detail(self, obj):
        from accounts.models import User

        return [{"id": str(u.id), "name": u.full_name or u.email, "role": u.role}
                for u in User.objects.filter(id__in=obj.people or [])]


class ChannelPolicyViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Message privacy per channel (WhatsApp / SMS / email). Only the Owner changes it."""

    serializer_class = ChannelPolicySerializer
    pagination_class = None
    permission_classes = [IsAuthenticated, SubscriptionAllows, ReadOnlyFor]
    write_roles = ("OWNER", "ADMIN")
    read_roles = ()

    def get_queryset(self):
        from .services import POLICY_CHANNELS, policy

        for c in POLICY_CHANNELS:
            policy(c)
        return ChannelPolicy.objects.order_by("channel")

    def perform_update(self, serializer):
        from core.audit import audit

        p = serializer.save(updated_by=self.request.user)
        audit(self.request.user, "MESSAGE_PRIVACY", p.channel, mode=p.mode, groups=p.groups, people=len(p.people))
