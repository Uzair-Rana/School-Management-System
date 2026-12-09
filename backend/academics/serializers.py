from rest_framework import serializers

from .models import (AcademicSession, Period, TimetableEntry, Campus, ClassLevel, Enrollment, Guardianship, ModuleVisibility, Notice,
                     Section, StaffProfile, Student, Subject, TeacherAssignment)


class CampusSerializer(serializers.ModelSerializer):
    class Meta:
        model = Campus
        fields = ["id", "name", "address"]


class SessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AcademicSession
        fields = ["id", "name", "start_date", "end_date", "is_current", "is_locked"]


class SectionSerializer(serializers.ModelSerializer):
    class_name = serializers.CharField(source="class_level.name", read_only=True)
    label = serializers.CharField(source="__str__", read_only=True)
    incharge_name = serializers.CharField(source="incharge.user.display_name", read_only=True, default=None)

    class Meta:
        model = Section
        fields = ["id", "class_level", "class_name", "name", "shift", "label", "incharge", "incharge_name"]
        validators = []  # duplicate names are checked (case-insensitively) in validate()

    def validate_incharge(self, staff):
        if staff is not None and (not staff.user.is_active or staff.user.role != "TEACHER"):
            raise serializers.ValidationError("Choose a registered, active teacher.")
        return staff

    def validate_name(self, name):
        name = " ".join((name or "").split())
        if not name:
            raise serializers.ValidationError("Give the section a name, e.g. A, Blue or Morning.")
        return name

    def validate(self, attrs):
        cl = attrs.get("class_level", getattr(self.instance, "class_level", None))
        name = attrs.get("name")
        if cl is not None and name:
            clash = Section.objects.filter(class_level=cl, name__iexact=name)
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError({"name": f"{cl.name} already has a section called {name}."})
        return attrs


class ClassLevelSerializer(serializers.ModelSerializer):
    sections = SectionSerializer(many=True, read_only=True)

    class Meta:
        model = ClassLevel
        fields = ["id", "campus", "name", "order", "sections"]


class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = ["id", "name", "code"]


class AssignmentSerializer(serializers.ModelSerializer):
    section_label = serializers.CharField(source="section.__str__", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)

    class Meta:
        model = TeacherAssignment
        fields = ["id", "section", "section_label", "subject", "subject_name"]


class AssignmentInput(serializers.Serializer):
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.all())
    subject = serializers.PrimaryKeyRelatedField(queryset=Subject.objects.all())


class TeacherSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    whatsapp_number = serializers.CharField(source="user.whatsapp_number", read_only=True)
    is_active = serializers.BooleanField(source="user.is_active", read_only=True)
    user_id = serializers.UUIDField(source="user.id", read_only=True)
    status = serializers.SerializerMethodField()
    assignments = serializers.SerializerMethodField()

    class Meta:
        model = StaffProfile
        fields = ["id", "user_id", "email", "full_name", "phone", "whatsapp_number", "campus", "base_salary",
                  "joined_on", "qualifications", "is_active", "status", "assignments"]

    def get_status(self, obj):
        if not obj.user.is_active:
            return "DISABLED"
        return "ACTIVE" if obj.user.has_usable_password() else "INVITED"

    def get_assignments(self, obj):
        qs = obj.assignments.filter(session__is_current=True).select_related("section__class_level", "subject")
        return AssignmentSerializer(qs, many=True).data


class TeacherCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    whatsapp_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    campus = serializers.PrimaryKeyRelatedField(queryset=Campus.objects.all())
    base_salary = serializers.DecimalField(max_digits=10, decimal_places=2, default=0)
    joined_on = serializers.DateField(required=False)
    assignments = AssignmentInput(many=True, required=False)


class GuardianInput(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    relation = serializers.ChoiceField(choices=Guardianship.Relation.choices, default="GUARDIAN")
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)


class GuardianSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="guardian.full_name")
    email = serializers.EmailField(source="guardian.email")
    phone = serializers.CharField(source="guardian.phone")
    user_id = serializers.UUIDField(source="guardian.id")

    class Meta:
        model = Guardianship
        fields = ["id", "user_id", "full_name", "email", "phone", "relation", "receives_alerts"]


class EnrollmentSerializer(serializers.ModelSerializer):
    session_name = serializers.CharField(source="session.name", read_only=True)
    section_label = serializers.CharField(source="section.__str__", read_only=True)

    class Meta:
        model = Enrollment
        fields = ["id", "session", "session_name", "section", "section_label", "roll_number", "status", "is_locked"]


class StudentSerializer(serializers.ModelSerializer):
    current = serializers.SerializerMethodField()
    email = serializers.EmailField(source="user.email", default=None, read_only=True)

    class Meta:
        model = Student
        fields = ["id", "full_name", "admission_no", "admission_date", "date_of_birth", "gender", "status",
                  "email", "current"]
        read_only_fields = ["status"]

    def get_current(self, obj):
        e = next((x for x in obj.enrollments.all() if x.session.is_current), None)
        return EnrollmentSerializer(e).data if e else None


class StudentDetailSerializer(StudentSerializer):
    guardians = GuardianSerializer(source="guardianships", many=True, read_only=True)
    enrollments = EnrollmentSerializer(many=True, read_only=True)

    class Meta(StudentSerializer.Meta):
        fields = StudentSerializer.Meta.fields + ["guardians", "enrollments", "discipline_notes"]


class StudentCreateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    admission_no = serializers.CharField(max_length=30)
    admission_date = serializers.DateField()
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    gender = serializers.CharField(max_length=10, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True, help_text="Optional for young children")
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.all())
    roll_number = serializers.CharField(max_length=30)
    guardians = GuardianInput(many=True, required=False)


class PromoteSerializer(serializers.Serializer):
    from_section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.all(), required=False)
    enrollments = serializers.PrimaryKeyRelatedField(queryset=Enrollment.objects.all(), many=True, required=False)
    to_session = serializers.PrimaryKeyRelatedField(queryset=AcademicSession.objects.all())
    to_section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.all(), required=False, allow_null=True)
    outcome = serializers.ChoiceField(choices=["PROMOTED", "PASSED_OUT", "TRANSFERRED", "LEFT"], default="PROMOTED")


class NoticeSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.display_name", read_only=True, default=None)

    class Meta:
        model = Notice
        fields = ["id", "title", "body", "audience", "audiences", "channels", "recipient_count", "messages_sent",
                  "sections", "is_public", "created_by_name", "created_at"]
        read_only_fields = ["audience", "audiences", "channels", "recipient_count", "messages_sent"]


class ModuleVisibilitySerializer(serializers.ModelSerializer):
    class Meta:
        model = ModuleVisibility
        fields = ["id", "module", "level", "allowed_roles"]


class PeriodSerializer(serializers.ModelSerializer):
    class Meta:
        model = Period
        fields = ["id", "number", "name", "starts_at", "ends_at", "is_break", "days"]

    def validate(self, attrs):
        start = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        end = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if start and end and end <= start:
            raise serializers.ValidationError({"ends_at": "Must be after the start time."})
        days = attrs.get("days")
        if days is not None:
            if not isinstance(days, list) or any(not isinstance(d, int) or not 0 <= d <= 6 for d in days):
                raise serializers.ValidationError({"days": "Weekdays 0 (Monday) to 6 (Sunday)."})
            attrs["days"] = sorted(set(days))
        return attrs


class TimetableEntrySerializer(serializers.ModelSerializer):
    section_label = serializers.CharField(source="section.__str__", read_only=True)
    period_name = serializers.CharField(source="period.name", read_only=True)
    period_number = serializers.IntegerField(source="period.number", read_only=True)
    starts_at = serializers.TimeField(source="period.starts_at", read_only=True)
    ends_at = serializers.TimeField(source="period.ends_at", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    teacher_name = serializers.CharField(source="teacher.user.display_name", read_only=True)
    notify = serializers.BooleanField(write_only=True, required=False, default=True)

    class Meta:
        model = TimetableEntry
        fields = ["id", "section", "section_label", "weekday", "period", "period_name", "period_number", "starts_at",
                  "ends_at", "subject", "subject_name", "teacher", "teacher_name", "room", "locked", "notify",
                  "updated_at"]
        validators = []  # (section, weekday, period) is upserted by the service
