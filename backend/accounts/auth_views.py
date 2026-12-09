"""Public authentication endpoints (served on the public schema / app.yourdomain.pk).

One login page finds the right school from the email (blueprint 4.1). A person
in several schools picks one from a switcher; only schools where the password
matched are listed, so the endpoint never reveals where an email is registered.
"""
from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from core.auth import issue_tokens

from . import services
from .models import User
from .serializers import MeSerializer

BLOCKED_FOR_ALL = {"CANCELLED"}
OWNER_ONLY = {"SUSPENDED", "INVITED"}


def _err(detail, code=status.HTTP_400_BAD_REQUEST):
    return Response({"detail": detail}, status=code)


def _drf_error(e: DjangoValidationError):
    return Response(getattr(e, "message_dict", None) or {"detail": e.messages}, status=400)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField()
    school = serializers.CharField(required=False, allow_blank=True)


def school_payload(school, sub_status):
    return {"schema": school.schema_name, "name": school.name, "subscription_status": sub_status}


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        from platform_core.models import LoginDirectory, Subscription

        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        email = s.validated_data["email"].strip().lower()
        password = s.validated_data["password"]
        wanted = s.validated_data.get("school") or ""

        with schema_context("public"):
            entries = list(
                LoginDirectory.objects.select_related("school").filter(email=email, status="ACTIVE")
                .exclude(school__schema_name="public")
            )
            statuses = dict(Subscription.objects.filter(school__in=[e.school for e in entries])
                            .values_list("school_id", "status"))

        matches = []
        for entry in entries:
            if wanted and entry.school.schema_name != wanted:
                continue
            with schema_context(entry.school.schema_name):
                user = authenticate(request, username=email, password=password)
                if user is not None:
                    matches.append((entry, user))

        if not matches:
            return _err("Wrong email or password.", status.HTTP_401_UNAUTHORIZED)
        if len(matches) > 1:
            return Response({"choose_school": [
                school_payload(e.school, statuses.get(e.school_id)) for e, _ in matches
            ]})

        entry, user = matches[0]
        sub_status = statuses.get(entry.school_id)
        if sub_status in BLOCKED_FOR_ALL:
            return _err("This school's account has been closed.", status.HTTP_403_FORBIDDEN)
        if sub_status in OWNER_ONLY and user.role != "OWNER":
            return _err("Your school's access is suspended. Please contact the school.", status.HTTP_403_FORBIDDEN)

        schema = entry.school.schema_name
        with schema_context(schema):
            user.last_login = timezone.now()
            user.save(update_fields=["last_login"])
            tokens = issue_tokens(user, schema)
            me = MeSerializer(user).data
        with schema_context("public"):
            LoginDirectory.objects.filter(pk=entry.pk).update(last_login=timezone.now())
        return Response({**tokens, "school": school_payload(entry.school, sub_status), "user": me})


class RefreshView(APIView):
    """Refresh inside the token's own schema; rejects revoked sessions."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            refresh = RefreshToken(request.data.get("refresh", ""))
        except TokenError:
            return _err("Session expired. Please log in again.", status.HTTP_401_UNAUTHORIZED)
        schema = refresh.get("schema")
        if not schema:
            return _err("Invalid token.", status.HTTP_401_UNAUTHORIZED)
        with schema_context(schema):
            user = User.objects.filter(pk=refresh["user_id"]).first()
            if user is None or not user.is_active or refresh.get("tv") != user.token_version:
                return _err("Session ended. Please log in again.", status.HTTP_401_UNAUTHORIZED)
            return Response({"access": str(refresh.access_token)})


class InviteDetailView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, token):
        from platform_core.models import School

        try:
            schema = services.parse_invite_token(token)
            with schema_context("public"):
                school = School.objects.filter(schema_name=schema).first()
            if school is None:
                raise DjangoValidationError("Invalid invite link.")
            with schema_context(schema):
                inv = services.get_invitation(token)
                return Response({
                    "email": inv.email, "role": inv.role, "full_name": inv.user.full_name,
                    "school": school.name, "expires_at": inv.expires_at,
                })
        except DjangoValidationError as e:
            return _drf_error(e)


class AcceptInviteView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invite_accept"

    def post(self, request, token):
        from platform_core.models import School, Subscription

        password = request.data.get("password", "")
        full_name = request.data.get("full_name", "")
        try:
            schema = services.parse_invite_token(token)
            with schema_context("public"):
                school = School.objects.filter(schema_name=schema).first()
            if school is None:
                raise DjangoValidationError("Invalid invite link.")
            with schema_context(schema):
                user = services.accept_invitation(token, password, full_name)
                tokens = issue_tokens(user, schema)
                me = MeSerializer(user).data
            with schema_context("public"):
                sub_status = Subscription.objects.filter(school=school).values_list("status", flat=True).first()
            return Response({**tokens, "school": school_payload(school, sub_status), "user": me})
        except DjangoValidationError as e:
            return _drf_error(e)


class PasswordResetRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    def post(self, request):
        email = request.data.get("email", "")
        if email:
            services.request_password_reset(email)
        return Response({"detail": "If this email has an account, a code has been sent."})


class PasswordResetConfirmView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    def post(self, request):
        try:
            services.confirm_password_reset(
                request.data.get("email", ""), request.data.get("code", ""), request.data.get("new_password", "")
            )
        except DjangoValidationError as e:
            return _drf_error(e)
        return Response({"detail": "Password changed. You can log in now."})
