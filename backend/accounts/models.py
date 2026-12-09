"""Accounts. Lives in the public schema (platform staff) and in every school schema.

Must not reference tenant-only or public-only models, because the same tables
are created in both kinds of schema.
"""
import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone

from core.storage import photos_path


class Role(models.TextChoices):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    TEACHER = "TEACHER"
    STUDENT = "STUDENT"
    PARENT = "PARENT"


class PlatformRole(models.TextChoices):
    SUPER_ADMIN = "SUPER_ADMIN"
    SALES = "SALES"
    SUPPORT = "SUPPORT"
    FINANCE = "FINANCE"


# Each role can create only the role directly below it (blueprint 3.1).
# Owners themselves are created by the platform (console), never inside a school.
CAN_CREATE = {
    Role.OWNER: [Role.ADMIN],
    Role.ADMIN: [Role.TEACHER, Role.STUDENT, Role.PARENT],
}


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email).lower()
        extra.setdefault("username", email)
        user = self.model(email=email, **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("platform_role", PlatformRole.SUPER_ADMIN)
        return self._create_user(email, password, **extra)


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    username = models.CharField(max_length=150, blank=True)
    full_name = models.CharField(max_length=150, blank=True)
    # School role (school schemas). Empty in the public schema.
    role = models.CharField(max_length=20, choices=Role.choices, blank=True)
    # Platform role (public schema only).
    platform_role = models.CharField(max_length=20, choices=PlatformRole.choices, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    whatsapp_number = models.CharField(max_length=20, blank=True)
    photo = models.FileField(upload_to=photos_path, blank=True)
    campus_id = models.PositiveIntegerField(null=True, blank=True)  # Admin's campus (academics.Campus id)
    created_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="created_accounts"
    )
    deactivated_at = models.DateTimeField(null=True, blank=True)
    # Bumped on removal / password change: every JWT issued before it is rejected
    # ("signs out every device").
    token_version = models.PositiveIntegerField(default=0)
    two_factor_enabled = models.BooleanField(default=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def __str__(self):
        return self.email

    def deactivate(self):
        self.is_active = False
        self.deactivated_at = timezone.now()
        self.token_version += 1
        self.save(update_fields=["is_active", "deactivated_at", "token_version"])

    @property
    def display_name(self):
        return self.full_name or self.email


class Invitation(models.Model):
    email = models.EmailField()
    role = models.CharField(max_length=20, choices=Role.choices)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="invitations")
    invited_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    token_hash = models.CharField(max_length=128, unique=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_usable(self):
        return self.accepted_at is None and self.revoked_at is None and self.expires_at > timezone.now()


class PasswordResetOTP(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)


class AuditLog(models.Model):
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=50)  # ADD_STUDENT, REMOVE_TEACHER, MARK_ATTENDANCE ...
    target = models.CharField(max_length=100, blank=True)
    data = models.JSONField(default=dict, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at"]
