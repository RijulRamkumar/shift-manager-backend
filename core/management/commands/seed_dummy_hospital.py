from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from core.models import (
    Hospital,
    User,
    Job,
    Department,
    Team,
    Employee,
    Shift,
    ShiftStaffingRequirements,
    ShiftAssignment,
    ShiftType,
    DayType,
)

class Command(BaseCommand):
    help = "Seed a dummy hospital with departments, staff, and shifts"

    def handle(self, *args, **options):
        self.stdout.write("🏥 Seeding dummy hospital data...")

        # ---------------------
        # Hospital
        # ---------------------
        hospital, _ = Hospital.objects.get_or_create(
            name="St Mary’s Hospital",
            timezone="Australia/Brisbane"
        )

        # ---------------------
        # Departments
        # ---------------------
        emergency = Department.objects.create(name="Emergency", code="ER")
        icu = Department.objects.create(name="Intensive Care Unit", code="ICU")

        # ---------------------
        # Teams
        # ---------------------
        er_team_a = Team.objects.create(
            department=emergency, name="Team A"
        )
        er_team_b = Team.objects.create(
            department=emergency, name="Team B"
        )

        # ---------------------
        # Jobs
        # ---------------------
        doctor = Job.objects.create(
            name="Doctor", description="Medical Doctor"
        )
        nurse = Job.objects.create(
            name="Nurse", description="Registered Nurse"
        )

        # ---------------------
        # Users & Employees
        # ---------------------
        admin_user = User.objects.create_user(
            username="admin",
            password="admin123",
            first_name="Alice",
            last_name="Admin",
            is_admin_staff=True,
        )

        doctor_user = User.objects.create_user(
            username="doctor1",
            password="test123",
            first_name="Rijul",
            last_name="Ramkumar",
        )

        nurse_user = User.objects.create_user(
            username="nurse1",
            password="test123",
            first_name="Emma",
            last_name="Watson",
        )

        doctor_emp = Employee.objects.create(
            user=doctor_user,
            employee_id="EMP-001",
            job=doctor,
            department=emergency,
            team=er_team_a,
        )

        nurse_emp = Employee.objects.create(
            user=nurse_user,
            employee_id="EMP-002",
            job=nurse,
            department=emergency,
            team=er_team_a,
        )

        # ---------------------
        # Staffing Requirements
        # ---------------------
        ShiftStaffingRequirements.objects.create(
            department=emergency,
            team=er_team_a,
            job_role=doctor,
            shift_category=ShiftType.NIGHT,
            day_type=DayType.WEEKDAY,
            required_count=2,
        )

        ShiftStaffingRequirements.objects.create(
            department=emergency,
            team=er_team_a,
            job_role=nurse,
            shift_category=ShiftType.NIGHT,
            day_type=DayType.WEEKDAY,
            required_count=4,
        )

        # ---------------------
        # Create Shifts (This Week)
        # ---------------------
        now = timezone.now()
        shift_start = now.replace(hour=19, minute=0, second=0)
        shift_end = shift_start + timedelta(hours=12)

        night_shift = Shift.objects.create(
            department=emergency,
            team=er_team_a,
            job=doctor,
            shift_type=ShiftType.NIGHT,
            start=shift_start,
            end=shift_end,
            created_by=admin_user,
            notes="ER Night Shift",
        )

        # ---------------------
        # Assign Employees
        # ---------------------
        ShiftAssignment.objects.create(
            shift=night_shift,
            employee=doctor_emp,
            status="confirmed"
        )

        ShiftAssignment.objects.create(
            shift=night_shift,
            employee=nurse_emp,
            status="assigned"
        )

        self.stdout.write(self.style.SUCCESS("✅ Dummy hospital seeded successfully"))