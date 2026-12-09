"""Invite-only accounts (blueprint 3.1, 4.1).

Creating any User checks CAN_CREATE and the plan limit, then writes a
LoginDirectory row and an Invitation.
"""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.utils import timezone
from django_tenants.utils import schema_context

from core import entitlements, platform_settings
from core.audit import audit, current_school

from .models import CAN_CREATE, Invitation, Role, User


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def can_create(creator_role, role):
    return role in CAN_CREATE.get(creator_role, [])


def count_role(role):
    return User.objects.filter(role=role, is_active=True).count()


def _check_plan_limit(role):
    if connection.schema_name == "public":
        return
    school = current_school()
    if role == Role.STUDENT:
        from academics.models import Student

        entitlements.check_limit(school, "max_students", Student.objects.filter(status="ACTIVE").count())
    elif role in entitlements.LIMIT_FOR_ROLE:
        entitlements.check_limit(school, entitlements.LIMIT_FOR_ROLE[role], count_role(role))


def _directory_upsert(user, status):
    from platform_core.models import LoginDirectory

    school = current_school()
    with schema_context("public"):
        LoginDirectory.objects.update_or_create(
            email=user.email, school_id=school.id,
            defaults={"full_name": user.full_name, "role": user.role, "status": status},
        )


def invite_link(raw_token):
    return f"{settings.FRONTEND_URL}/invite/{raw_token}"


def _send_invite(user, raw_token):
    from notifications.services import notify

    payload = {
        "name": user.full_name or user.email, "school": current_school().name,
        "role": user.get_role_display(), "link": invite_link(raw_token),
    }
    notify("invite", payload, email=user.email, channel="EMAIL")
    if user.whatsapp_number or user.phone:
        notify("invite", payload, user=user, channel="WHATSAPP")


def create_invitation(user, invited_by=None):
    Invitation.objects.filter(user=user, accepted_at__isnull=True, revoked_at__isnull=True).update(
        revoked_at=timezone.now()
    )
    # The token names the schema so the single login app knows which school to open.
    raw = f"{connection.schema_name}.{secrets.token_urlsafe(32)}"
    hours = int(platform_settings.get("invite_expiry_hours") or 72)
    Invitation.objects.create(
        email=user.email, role=user.role, user=user, invited_by=invited_by,
        token_hash=_hash(raw), expires_at=timezone.now() + timedelta(hours=hours),
    )
    _send_invite(user, raw)
    return raw


@transaction.atomic
def invite_user(creator, *, email, role, full_name="", phone="", whatsapp_number="", system=False, **extra):
    """Create a person one level below ``creator`` and send the invite.

    ``system=True`` is used by the platform when it adds an Owner.
    """
    email = (email or "").strip().lower()
    if not email:
        raise ValidationError({"email": "Email is required."})
    if not system and not can_create(getattr(creator, "role", None), role):
        raise PermissionDenied(f"A {getattr(creator, 'role', 'user')} cannot add a {role}.")
    if User.objects.filter(email=email).exists():
        raise ValidationError({"email": "This email is already used in this school."})
    _check_plan_limit(role)

    user = User.objects.create_user(
        email=email, role=role, full_name=full_name, phone=phone,
        whatsapp_number=whatsapp_number or phone,
        created_by=creator if getattr(creator, "pk", None) else None, **extra,
    )
    _directory_upsert(user, "INVITED")
    raw = create_invitation(user, invited_by=creator if getattr(creator, "pk", None) else None)
    audit(creator, f"ADD_{role}", user.email)
    return user, raw


def resend_invite(actor, user):
    if user.has_usable_password():
        raise ValidationError("This person has already accepted their invite.")
    raw = create_invitation(user, invited_by=actor)
    audit(actor, "RESEND_INVITE", user.email)
    return raw


def parse_invite_token(raw):
    schema = raw.split(".", 1)[0] if "." in raw else ""
    if not schema:
        raise ValidationError("Invalid invite link.")
    return schema


def get_invitation(raw):
    """Call inside the invite's schema."""
    inv = Invitation.objects.select_related("user").filter(token_hash=_hash(raw)).first()
    if inv is None or not inv.is_usable:
        raise ValidationError("This invite link is invalid or has expired. Ask for a new one.")
    return inv


@transaction.atomic
def accept_invitation(raw, password, full_name=""):
    """Call inside the invite's schema. Sets the password and activates the login."""
    from django.contrib.auth.password_validation import validate_password

    inv = get_invitation(raw)
    user = inv.user
    validate_password(password, user)
    user.set_password(password)
    if full_name:
        user.full_name = full_name
    user.is_active = True
    user.save()
    inv.accepted_at = timezone.now()
    inv.save(update_fields=["accepted_at"])
    _directory_upsert(user, "ACTIVE")
    if user.role == Role.OWNER:
        from platform_core.services import owner_accepted

        owner_accepted(current_school())
    audit(user, "ACCEPT_INVITE", user.email)
    return user


def can_manage(actor, target):
    """You may remove / edit only people of a role you are allowed to create."""
    return can_create(actor.role, target.role)


@transaction.atomic
def remove_user(actor, target):
    """Disable the login immediately and sign out every device. History stays."""
    if not can_manage(actor, target):
        raise PermissionDenied("You cannot remove this person.")
    target.deactivate()
    _directory_upsert(target, "DISABLED")
    audit(actor, f"REMOVE_{target.role}", target.email)


@transaction.atomic
def restore_user(actor, target):
    if not can_manage(actor, target):
        raise PermissionDenied("You cannot restore this person.")
    _check_plan_limit(target.role)
    target.is_active = True
    target.deactivated_at = None
    target.save(update_fields=["is_active", "deactivated_at"])
    _directory_upsert(target, "ACTIVE" if target.has_usable_password() else "INVITED")
    audit(actor, f"RESTORE_{target.role}", target.email)


def get_or_invite_parent(creator, *, email, full_name, phone=""):
    """One parent with several children gets one login (sibling switcher)."""
    email = (email or "").strip().lower()
    existing = User.objects.filter(email=email).first()
    if existing:
        if existing.role != Role.PARENT:
            raise ValidationError({"guardians": f"{email} is already used by a {existing.role.lower()}."})
        return existing, False
    user, _ = invite_user(creator, email=email, role=Role.PARENT, full_name=full_name, phone=phone)
    return user, True


# ---------------------------------------------------------------- password reset by email OTP

def request_password_reset(email):
    """Sends one code to the email for every school it belongs to. Always silent about misses."""
    from notifications.tasks import send_password_reset_email
    from platform_core.models import LoginDirectory

    from .models import PasswordResetOTP

    email = email.strip().lower()
    code = f"{secrets.randbelow(10**6):06d}"
    with schema_context("public"):
        schemas = list(
            LoginDirectory.objects.filter(email=email, status="ACTIVE").values_list("school__schema_name", flat=True)
        )
    sent = False
    for schema in schemas:
        with schema_context(schema):
            user = User.objects.filter(email=email, is_active=True).first()
            if not user:
                continue
            PasswordResetOTP.objects.filter(user=user, used_at__isnull=True).delete()
            PasswordResetOTP.objects.create(
                user=user, code_hash=_hash(code), expires_at=timezone.now() + timedelta(minutes=15)
            )
            if not sent:
                send_password_reset_email.delay(email, code)
                sent = True


def confirm_password_reset(email, code, new_password):
    from django.contrib.auth.password_validation import validate_password
    from platform_core.models import LoginDirectory

    from .models import PasswordResetOTP

    email = email.strip().lower()
    with schema_context("public"):
        schemas = list(
            LoginDirectory.objects.filter(email=email, status="ACTIVE").values_list("school__schema_name", flat=True)
        )
    changed = 0
    for schema in schemas:
        with schema_context(schema):
            otp = PasswordResetOTP.objects.select_related("user").filter(
                user__email=email, used_at__isnull=True, expires_at__gt=timezone.now()
            ).first()
            if not otp or otp.attempts >= 5:
                continue
            if otp.code_hash != _hash(code):
                otp.attempts += 1
                otp.save(update_fields=["attempts"])
                continue
            validate_password(new_password, otp.user)
            otp.user.set_password(new_password)
            otp.user.token_version += 1  # sign out other devices
            otp.user.save()
            otp.used_at = timezone.now()
            otp.save(update_fields=["used_at"])
            changed += 1
    if not changed:
        raise ValidationError("The code is wrong or has expired.")
