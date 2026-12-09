from rest_framework import serializers

from .models import AuditLog, User


class MeSerializer(serializers.ModelSerializer):
    children = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "email", "full_name", "role", "platform_role", "phone", "whatsapp_number",
            "photo", "campus_id", "two_factor_enabled", "children",
        ]
        read_only_fields = ["id", "email", "role", "platform_role", "campus_id", "children"]

    def get_children(self, obj):
        """Sibling switcher for parents."""
        if obj.role != "PARENT":
            return []
        return [
            {"id": str(g.student_id), "full_name": g.student.full_name, "admission_no": g.student.admission_no}
            for g in obj.guardianships.select_related("student").order_by("student__full_name")
        ]


class UserSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "email", "full_name", "role", "phone", "whatsapp_number", "campus_id",
            "is_active", "status", "last_login", "date_joined",
        ]
        read_only_fields = ["id", "is_active", "status", "last_login", "date_joined"]

    def get_status(self, obj):
        if not obj.is_active:
            return "DISABLED"
        return "ACTIVE" if obj.has_usable_password() else "INVITED"


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=["ADMIN", "TEACHER", "STUDENT", "PARENT"])
    full_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    whatsapp_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    campus_id = serializers.IntegerField(required=False, allow_null=True)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField()
    new_password = serializers.CharField(min_length=8)


class AuditLogSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.email", default=None)

    class Meta:
        model = AuditLog
        fields = ["id", "actor", "action", "target", "data", "at"]
