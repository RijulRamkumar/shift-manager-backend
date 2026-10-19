from django.db import models
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from zoneinfo import available_timezones


def timezone_choices():
    return [(tz, tz) for tz in sorted(available_timezones())]

class Hospital(models.Model):
    name = models.CharField(max_length=255)
    timezone = models.CharField(
        max_length=64,
        choices=timezone_choices(),
        default="Australia/Brisbane",
    )

    def __str__(self):
        return self.name

class User(AbstractUser):
    # This keeps email as the unique identifier used for authentication/login
    USERNAME_FIELD = "email"
    
    # This forces `createsuperuser` and forms to prompt for the username field
    REQUIRED_FIELDS = ["username"]

    ROLE_CHOICES = [
        ("employee", "Employee"),
        ("admin_staff", "Admin Staff"),
        ("admin", "Admin"),
    ]

    groups = models.ManyToManyField(
        "auth.Group",
        related_name="core_users",
        blank=True,
    )
    user_permissions = models.ManyToManyField(
        "auth.Permission",
        related_name="core_users_permissions",
        blank=True,
    )
    
    # Explicitly overriding email to be unique and required
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="employee")
    # Expo push token for mobile notifications (optional; in-app inbox is the fallback)
    expo_push_token = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return self.email

class Job(models.Model):
    name = models.CharField(max_length=100)
    description=models.TextField(blank=True)

    def __str__(self) -> str:
        return self.name
    
class Department(models.Model):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    hospital = models.ForeignKey(Hospital, on_delete=models.PROTECT, related_name="departments")

    def __str__(self) -> str:
        return f"{self.name} ({self.hospital.name})"

class Team(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="teams")
    name = models.CharField(max_length=100)

    def __str__(self) -> str:
        return f"{self.department.name} - {self.name} ({self.department.hospital.name})"
    

class Employee(models.Model):
    user = models.OneToOneField(User, on_delete=models.PROTECT)
    employee_id = models.CharField(max_length=50, unique=True)
    job = models.ForeignKey(Job, on_delete=models.PROTECT)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    team = models.ForeignKey(Team, on_delete=models.PROTECT)
    mobile = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    licence_number = models.CharField(max_length=100, blank=True)

    emergency_contact_name = models.CharField(max_length=255, blank=True)
    emergency_contact_phone = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"{self.user.get_full_name()} ({self.job.name})"


class AdminProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="admin_profile")
    hospitals = models.ManyToManyField(Hospital, related_name="admins", blank=True)

    def __str__(self):
        return f"Admin: {self.user.email}"


class ShiftType(models.TextChoices):
    DAY = "day", "Day Shift"
    LATE = "late", "Late Shift"
    NIGHT = "night", "Night Shift"
    ON_CALL = "on_call", "On Call"

class DayType(models.TextChoices):
    WEEKDAY = "weekday", "Weekday"
    WEEKEND = "weekend", "Weekend"
    PUBLIC_HOLIDAY = "public_holiday", "Public Holiday"


class ShiftStaffingRequirements(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    team = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.CASCADE
    )
    job_role = models.ForeignKey(
        Job, on_delete=models.PROTECT
    )
    shift_category = models.CharField(
        max_length=10,
        choices=ShiftType.choices
    )
    
    day_type = models.CharField(
        max_length=20,
        choices=DayType.choices
    )
    required_count = models.PositiveIntegerField()

    class Meta:
        unique_together = (
            "department",
            "team",
            "job_role",
            "shift_category",
            "day_type",
        )
class Shift(models.Model):
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    team = models.ForeignKey(Team, on_delete=models.PROTECT)
    job = models.ForeignKey(Job, on_delete=models.PROTECT)
    shift_type = models.CharField(
        max_length=10,
        choices=ShiftType.choices
    )
    start = models.DateTimeField()
    end = models.DateTimeField()
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True
    )
    notes = models.TextField(blank=True)
    staffing_requirement = models.ForeignKey(
        ShiftStaffingRequirements,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="shifts",
    )
    required_count = models.PositiveIntegerField(null=True, blank=True)

    def duration_minutes(self):
        return int((self.end - self.start).total_seconds() / 60)

    def __str__(self):
        return f"{self.shift_type} - {self.start} ({self.duration_minutes()/60} hours) [{self.department.hospital.name}]"

class ShiftAssignment(models.Model):
    shift = models.ForeignKey(
        Shift, on_delete=models.CASCADE, related_name="assignments"
    )

    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name="assignments"
    )

    assigned_at = models.DateTimeField(auto_now_add=True)
    assigned_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True
    )

    STATUS_CHOICES = [
        ("assigned", "Assigned"),
        ("confirmed", "Confirmed"),
        ("cancelled", "Cancelled"),
    ]

    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="assigned"
    )

    class Meta:
        unique_together = ("shift", "employee")

    def clean(self):
        if self.employee_id and self.shift_id:
            if self.employee.job_id != self.shift.job_id:
                raise ValidationError(
                    f"Employee job ({self.employee.job}) does not match shift job ({self.shift.job})."
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ShiftSwapRequest(models.Model):

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("accepted", "Accepted by Target"),
        ("rejected", "Rejected"),
        ("cancelled", "Cancelled"),
        ("approved", "Manager Approved"),
        ("completed", "Completed"),
    ]

    requester = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="swap_requests_created"
    )

    requester_assignment = models.ForeignKey(
        ShiftAssignment,
        on_delete=models.CASCADE,
        related_name="swap_requester_assignment"
    )

    target_employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="swap_requests_received"
    )

    target_assignment = models.ForeignKey(
        ShiftAssignment,
        on_delete=models.CASCADE,
        related_name="swap_target_assignment"
    )

    reason = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    approved_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="swap_requests_approved"
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Swap {self.requester} <-> {self.target_employee} ({self.status})"


class TimeOffRequest(models.Model):

    TIME_OFF_TYPES = [
        ("annual_leave", "Annual Leave"),
        ("personal_leave", "Personal Leave"),
        ("sick_leave", "Sick Leave"),
        ("unpaid_leave", "Unpaid Leave"),
        ("other", "Other"),
    ]

    STATUS_CHOICES = [
        ("pending", "Pending Approval"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("cancelled", "Cancelled"),
    ]

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="time_off_requests"
    )

    time_off_type = models.CharField(
        max_length=20,
        choices=TIME_OFF_TYPES
    )

    start_date = models.DateField()
    end_date = models.DateField()

    reason = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    approved_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="time_off_approvals"
    )

    approval_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee} - {self.time_off_type} ({self.start_date} to {self.end_date})"


class Notification(models.Model):
    """In-app notification. Doubles as the source for Expo push when a token exists."""

    CATEGORY_CHOICES = [
        ("swap", "Shift Swap"),
        ("time_off", "Time Off"),
        ("shift", "Shift"),
        ("general", "General"),
    ]

    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notifications"
    )
    category = models.CharField(
        max_length=20, choices=CATEGORY_CHOICES, default="general"
    )
    title = models.CharField(max_length=255)
    body = models.TextField(blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.recipient.email}: {self.title}"