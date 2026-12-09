"""School-side account endpoints: my profile, and adding / removing people one level down."""
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import ListAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.entitlements import LimitReached
from core.permissions import HasRole, RequiresFeature, SubscriptionAllows

from . import services
from .models import CAN_CREATE, AuditLog, User
from .serializers import AuditLogSerializer, ChangePasswordSerializer, InviteSerializer, MeSerializer, UserSerializer


def raise_drf(e):
    if isinstance(e, LimitReached):
        raise PermissionDenied(str(e), code="plan_limit")
    if isinstance(e, DjangoPermissionDenied):
        raise PermissionDenied(str(e))
    raise ValidationError(getattr(e, "message_dict", None) or e.messages)


class MeView(RetrieveUpdateAPIView):
    """Everyone completes their own profile. Allowed in Read-only and for a suspended Owner."""

    serializer_class = MeSerializer
    allow_in_read_only = True
    allow_when_suspended = True

    def get_object(self):
        return self.request.user


class ChangePasswordView(APIView):
    allow_in_read_only = True
    allow_when_suspended = True

    def post(self, request):
        s = ChangePasswordSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(s.validated_data["current_password"]):
            raise ValidationError({"current_password": "Wrong password."})
        try:
            validate_password(s.validated_data["new_password"], user)
        except DjangoValidationError as e:
            raise ValidationError({"new_password": e.messages})
        user.set_password(s.validated_data["new_password"])
        user.token_version += 1  # signs out other devices; the client logs in again
        user.save()
        return Response({"detail": "Password changed. Please log in again."})


class UserViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                  viewsets.GenericViewSet):
    """People the current user manages: the Owner manages Admins; the Admin manages
    Teachers, Students and Parents. The Owner can also view everyone (matrix "View")."""

    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER", "ADMIN")]

    def get_queryset(self):
        role = self.request.user.role
        qs = User.objects.exclude(pk=self.request.user.pk).order_by("full_name", "email")
        visible = ["ADMIN", "TEACHER", "STUDENT", "PARENT"] if role == "OWNER" else CAN_CREATE.get(role, [])
        qs = qs.filter(role__in=visible)
        if r := self.request.query_params.get("role"):
            qs = qs.filter(role=r)
        if q := self.request.query_params.get("q"):
            qs = qs.filter(email__icontains=q) | qs.filter(full_name__icontains=q)
        if st := self.request.query_params.get("status"):
            if st == "DISABLED":
                qs = qs.filter(is_active=False)
            elif st == "ACTIVE":
                qs = qs.filter(is_active=True).exclude(password__startswith="!")
            elif st == "INVITED":
                qs = qs.filter(is_active=True, password__startswith="!")
        return qs

    def _check_manage(self, target):
        if not services.can_manage(self.request.user, target):
            raise PermissionDenied("You can only change people you are allowed to add.")

    def create(self, request):
        s = InviteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        if data["role"] == "STUDENT":
            raise ValidationError({"role": "Add students from the Students page (with class and guardians)."})
        if data["role"] == "TEACHER":
            raise ValidationError({"role": "Add teachers from the Teachers page (with subjects and salary)."})
        try:
            user, _ = services.invite_user(request.user, **data)
        except (DjangoValidationError, DjangoPermissionDenied, LimitReached) as e:
            raise_drf(e)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        self._check_manage(serializer.instance)
        serializer.validated_data.pop("role", None)
        serializer.validated_data.pop("email", None)
        user = serializer.save()
        if user.is_active:
            services._directory_upsert(user, "ACTIVE" if user.has_usable_password() else "INVITED")

    @action(detail=True, methods=["post"])
    def disable(self, request, pk=None):
        target = self.get_object()
        try:
            services.remove_user(request.user, target)
        except DjangoPermissionDenied as e:
            raise PermissionDenied(str(e))
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        target = self.get_object()
        try:
            services.restore_user(request.user, target)
        except (DjangoValidationError, DjangoPermissionDenied, LimitReached) as e:
            raise_drf(e)
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"], url_path="resend-invite")
    def resend_invite(self, request, pk=None):
        target = self.get_object()
        self._check_manage(target)
        try:
            services.resend_invite(request.user, target)
        except DjangoValidationError as e:
            raise_drf(e)
        return Response({"detail": "Invite sent."})


class AuditLogView(ListAPIView):
    serializer_class = AuditLogSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER", "ADMIN"), RequiresFeature("audit_log")]

    def get_queryset(self):
        qs = AuditLog.objects.select_related("actor")
        if a := self.request.query_params.get("action"):
            qs = qs.filter(action=a)
        return qs
