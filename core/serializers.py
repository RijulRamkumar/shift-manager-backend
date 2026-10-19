from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from .models import (
    Shift,
    Department,
    Employee,
    ShiftAssignment,
    ShiftSwapRequest,
    TimeOffRequest,
    Notification,
)

class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = '__all__'

class ShiftSerializer(serializers.ModelSerializer):
    assigned_employee_names = serializers.SerializerMethodField()
    department_name = serializers.CharField(source='department.name', read_only=True)

    class Meta:
        model = Shift
        fields = [
            'id',
            'department',
            'department_name',
            'start',
            'end',
            'assigned_employee_names',
        ]

    def get_assigned_employee_names(self, obj):
        # returns a list of full names of employees assigned to this shift
        return [assignment.employee.user.get_full_name() for assignment in obj.assignments.all()]

class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # Optional: embed claims in the JWT itself
        token["email"] = user.email
        token["role"] = user.role

        return token

    def validate(self, attrs):
        data = super().validate(attrs)

        data["user"] = {
            "id": self.user.id,
            "email": self.user.email,
            "role": self.user.role,
        }

        return data
    
class EmployeeSettingsSerializer(serializers.ModelSerializer):

    email = serializers.EmailField(source="user.email")
    role = serializers.CharField(source="user.role", read_only=True)
    job_title = serializers.CharField(source="job.name", read_only=True)
    department = serializers.CharField(source="department.name", read_only=True)
    team = serializers.CharField(source="team.name", read_only=True)
    hospital = serializers.CharField(source="department.hospital.name", read_only=True)

    licence_number = serializers.CharField(read_only=True)

    class Meta:
        model = Employee
        fields = [
            "email",
            "role",
            "employee_id",
            "job_title",
            "department",
            "team",
            "hospital",
            "licence_number",
            # Editable Fields
            "mobile",
            "address",
            "emergency_contact_name",
            "emergency_contact_phone",
        ]

    def update(self, instance, validated_data):
        user_data = validated_data.pop("user", None)

        if user_data:
            instance.user.email = user_data.get("email", instance.user.email)
            instance.user.save()

        return super().update(instance, validated_data)

class ShiftSwapRequestSerializer(serializers.ModelSerializer):

    requester_name = serializers.CharField(
        source="requester.user.get_full_name",
        read_only=True
    )

    target_name = serializers.CharField(
        source="target_employee.user.get_full_name",
        read_only=True
    )

    requester_shift_info = serializers.SerializerMethodField(read_only=True)
    target_shift_info = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ShiftSwapRequest
        fields = [
            "id",
            "status",
            "reason",
            "created_at",
            "updated_at",
            "requester_name",
            "target_name",
            "requester_shift_info",
            "target_shift_info",
            "approved_by",
        ]

    def get_requester_shift_info(self, obj):
        shift = obj.requester_assignment.shift
        return {
            "shift_type": shift.get_shift_type_display(),
            "start": shift.start,
            "end": shift.end,
            "department": shift.department.name,
        }

    def get_target_shift_info(self, obj):
        shift = obj.target_assignment.shift
        return {
            "shift_type": shift.get_shift_type_display(),
            "start": shift.start,
            "end": shift.end,
            "department": shift.department.name,
        }


class TimeOffRequestSerializer(serializers.ModelSerializer):

    employee_name = serializers.CharField(
        source="employee.user.get_full_name",
        read_only=True
    )

    approved_by_name = serializers.CharField(
        source="approved_by.get_full_name",
        read_only=True,
        allow_null=True
    )

    class Meta:
        model = TimeOffRequest
        fields = [
            "id",
            "employee",
            "employee_name",
            "time_off_type",
            "start_date",
            "end_date",
            "reason",
            "status",
            "created_at",
            "updated_at",
            "approved_by",
            "approved_by_name",
            "approval_notes",
        ]
        read_only_fields = [
            "id",
            "employee",
            "created_at",
            "updated_at",
            "approved_by",
            "approved_by_name",
            "approval_notes",
        ]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError(
                {"end_date": "End date cannot be before start date."}
            )
        return attrs


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate_current_password(self, value):
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_new_password(self, value):
        validate_password(value, self.context["request"].user)
        return value


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True)

    def validate_new_password(self, value):
        validate_password(value)
        return value


class AdminShiftSerializer(serializers.ModelSerializer):
    """Create/update a shift and read it back with names + coverage."""

    department_name = serializers.CharField(source="department.name", read_only=True)
    team_name = serializers.CharField(source="team.name", read_only=True)
    job_name = serializers.CharField(source="job.name", read_only=True)
    shift_type_display = serializers.CharField(
        source="get_shift_type_display", read_only=True
    )
    assigned_count = serializers.SerializerMethodField(read_only=True)
    assigned_employees = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Shift
        fields = [
            "id",
            "department",
            "department_name",
            "team",
            "team_name",
            "job",
            "job_name",
            "shift_type",
            "shift_type_display",
            "start",
            "end",
            "notes",
            "assigned_count",
            "assigned_employees",
        ]

    def get_assigned_count(self, obj):
        return obj.assignments.exclude(status="cancelled").count()

    def get_assigned_employees(self, obj):
        return [
            {
                "assignment_id": a.id,
                "employee_id": a.employee.id,
                "name": a.employee.user.get_full_name(),
                "status": a.status,
            }
            for a in obj.assignments.exclude(status="cancelled").select_related(
                "employee", "employee__user"
            )
        ]

    def validate(self, attrs):
        start = attrs.get("start", getattr(self.instance, "start", None))
        end = attrs.get("end", getattr(self.instance, "end", None))
        if start and end and end <= start:
            raise serializers.ValidationError(
                {"end": "Shift end must be after its start."}
            )
        return attrs


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "category", "title", "body", "is_read", "created_at"]
        read_only_fields = fields