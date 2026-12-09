"""JWT bound to one schema and to the user's token_version.

Removing a person (or changing their password) bumps ``token_version``, which
signs out every device at once (blueprint 4.1).
"""
from django.db import connection
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken
from rest_framework_simplejwt.tokens import RefreshToken


def issue_tokens(user, schema_name, **extra_claims):
    refresh = RefreshToken.for_user(user)
    refresh["schema"] = schema_name
    refresh["tv"] = user.token_version
    refresh["role"] = user.role or user.platform_role
    for k, v in extra_claims.items():
        refresh[k] = v
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


def check_token_binding(token, user):
    if token.get("schema") != connection.schema_name:
        raise InvalidToken("Token was issued for another school.")
    if token.get("tv") != user.token_version:
        raise AuthenticationFailed("Session ended. Please log in again.", code="token_revoked")
    if not user.is_active:
        raise AuthenticationFailed("Account disabled.", code="user_inactive")


class SchoolJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        check_token_binding(validated_token, user)
        return user

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            request.impersonated_by = result[1].get("impersonated_by")
        return result
