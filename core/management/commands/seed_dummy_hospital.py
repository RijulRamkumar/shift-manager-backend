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
    AdminProfile,
    Shift,
    ShiftStaffingRequirements,
    ShiftAssignment,
    ShiftType,
    DayType,
)


class Command(BaseCommand):
    help = "Seed dummy hospital data with departments, staff, and shifts (idempotent)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--attach-email",
            help="Attach this existing user (by email) as a seeded employee so "
            "their current login lands on a populated home screen.",
        )

    def handle(self, *args, **options):
        self.stdout.write("🏥 Seeding dummy hospital data...")

        # ---------------------
        # Hospitals
        # ---------------------
        gc_hospital, _ = Hospital.objects.get_or_create(
            name="Gold Coast Hospital",
            defaults={"timezone": "Australia/Brisbane"},
        )
        bne_hospital, _ = Hospital.objects.get_or_create(
            name="Brisbane Hospital",
            defaults={"timezone": "Australia/Brisbane"},
        )

        # ---------------------
        # Jobs
        # ---------------------
        doctor, _ = Job.objects.get_or_create(
            name="Doctor", defaults={"description": "Medical Doctor"}
        )
        nurse, _ = Job.objects.get_or_create(
            name="Nurse", defaults={"description": "Registered Nurse"}
        )
        technician, _ = Job.objects.get_or_create(
            name="Technician", defaults={"description": "Medical Technician"}
        )

        # ---------------------
        # Gold Coast Hospital — departments & teams
        # ---------------------
        gc_emergency, _ = Department.objects.get_or_create(
            code="GC-ER", defaults={"name": "Emergency", "hospital": gc_hospital}
        )
        gc_icu, _ = Department.objects.get_or_create(
            code="GC-ICU",
            defaults={"name": "Intensive Care Unit", "hospital": gc_hospital},
        )
        gc_cardiology, _ = Department.objects.get_or_create(
            code="GC-CARD",
            defaults={"name": "Cardiology", "hospital": gc_hospital},
        )

        gc_er_team_a, _ = Team.objects.get_or_create(department=gc_emergency, name="Team A")
        gc_er_team_b, _ = Team.objects.get_or_create(department=gc_emergency, name="Team B")
        gc_icu_team_a, _ = Team.objects.get_or_create(department=gc_icu, name="Team A")
        gc_icu_team_b, _ = Team.objects.get_or_create(department=gc_icu, name="Team B")
        gc_icu_team_c, _ = Team.objects.get_or_create(department=gc_icu, name="Team C")
        gc_card_team_a, _ = Team.objects.get_or_create(department=gc_cardiology, name="Team A")

        # ---------------------
        # Brisbane Hospital — departments & teams
        # ---------------------
        bne_emergency, _ = Department.objects.get_or_create(
            code="BNE-ER", defaults={"name": "Emergency", "hospital": bne_hospital}
        )
        bne_icu, _ = Department.objects.get_or_create(
            code="BNE-ICU",
            defaults={"name": "Intensive Care Unit", "hospital": bne_hospital},
        )
        bne_surgery, _ = Department.objects.get_or_create(
            code="BNE-SURG",
            defaults={"name": "Surgery", "hospital": bne_hospital},
        )

        bne_er_team_a, _ = Team.objects.get_or_create(department=bne_emergency, name="Team A")
        bne_er_team_b, _ = Team.objects.get_or_create(department=bne_emergency, name="Team B")
        bne_icu_team_a, _ = Team.objects.get_or_create(department=bne_icu, name="Team A")
        bne_icu_team_b, _ = Team.objects.get_or_create(department=bne_icu, name="Team B")
        bne_surg_team_a, _ = Team.objects.get_or_create(department=bne_surgery, name="Team A")

        # ---------------------
        # Admin user (manages both hospitals)
        # ---------------------
        admin_user = self._make_user(
            email="admin@hospital.test",
            first_name="Alice",
            last_name="Admin",
            role="admin_staff",
            password="admin123",
        )
        admin_profile, _ = AdminProfile.objects.get_or_create(user=admin_user)
        admin_profile.hospitals.add(gc_hospital, bne_hospital)

        # ---------------------
        # Gold Coast employees
        # ---------------------
        gc_doctor_user = self._make_user(
            email="doctor1@hospital.test",
            first_name="John",
            last_name="Doe",
            role="employee",
            password="test123",
        )
        gc_nurse_user = self._make_user(
            email="nurse1@hospital.test",
            first_name="Emma",
            last_name="Watson",
            role="employee",
            password="test123",
        )
        gc_icu_nurse_user = self._make_user(
            email="nurse2@hospital.test",
            first_name="Sarah",
            last_name="Connor",
            role="employee",
            password="test123",
        )
        gc_card_doctor_user = self._make_user(
            email="doctor2@hospital.test",
            first_name="Michael",
            last_name="Chen",
            role="employee",
            password="test123",
        )
        gc_er_doctor2_user = self._make_user(
            email="doctor4@hospital.test",
            first_name="Rachel",
            last_name="Green",
            role="employee",
            password="test123",
        )

        gc_doctor_emp = self._make_employee(gc_doctor_user, "EMP-001", doctor, gc_emergency, gc_er_team_a)
        gc_nurse_emp = self._make_employee(gc_nurse_user, "EMP-002", nurse, gc_emergency, gc_er_team_a)
        gc_icu_nurse_emp = self._make_employee(gc_icu_nurse_user, "EMP-003", nurse, gc_icu, gc_icu_team_a)
        gc_card_doctor_emp = self._make_employee(gc_card_doctor_user, "EMP-004", doctor, gc_cardiology, gc_card_team_a)
        gc_er_doctor2_emp = self._make_employee(gc_er_doctor2_user, "EMP-005", doctor, gc_emergency, gc_er_team_a)

        # ---------------------
        # Brisbane employees
        # ---------------------
        bne_doctor_user = self._make_user(
            email="doctor3@hospital.test",
            first_name="James",
            last_name="Wilson",
            role="employee",
            password="test123",
        )
        bne_nurse_user = self._make_user(
            email="nurse3@hospital.test",
            first_name="Lisa",
            last_name="Park",
            role="employee",
            password="test123",
        )
        bne_tech_user = self._make_user(
            email="tech1@hospital.test",
            first_name="David",
            last_name="Brown",
            role="employee",
            password="test123",
        )

        bne_doctor_emp = self._make_employee(bne_doctor_user, "EMP-011", doctor, bne_emergency, bne_er_team_a)
        bne_nurse_emp = self._make_employee(bne_nurse_user, "EMP-012", nurse, bne_emergency, bne_er_team_a)
        bne_tech_emp = self._make_employee(bne_tech_user, "EMP-013", technician, bne_surgery, bne_surg_team_a)

        gc_er_doctors = [gc_doctor_emp, gc_er_doctor2_emp]
        gc_er_employees = [gc_doctor_emp, gc_nurse_emp, gc_er_doctor2_emp]
        bne_er_employees = [bne_doctor_emp, bne_nurse_emp]

        # Optionally attach an already-existing account so its home screen is populated.
        attach_email = options.get("attach_email")
        if attach_email:
            existing = User.objects.filter(email__iexact=attach_email).first()
            if not existing:
                self.stdout.write(
                    self.style.WARNING(f"No user found with email {attach_email}")
                )
            elif Employee.objects.filter(user=existing).exists():
                self.stdout.write(f"{attach_email} already has an employee record.")
                gc_er_employees.append(existing.employee)
            else:
                if not existing.role or existing.role == "":
                    existing.role = "employee"
                    existing.save(update_fields=["role"])
                attached = self._make_employee(
                    existing, "EMP-100", doctor, gc_emergency, gc_er_team_a
                )
                gc_er_employees.append(attached)
                self.stdout.write(
                    self.style.SUCCESS(f"Attached {attach_email} as a seeded doctor.")
                )

        # ---------------------
        # Staffing requirements
        # ---------------------
        ShiftStaffingRequirements.objects.get_or_create(
            department=gc_emergency, team=gc_er_team_a, job_role=doctor,
            shift_category=ShiftType.DAY,
            defaults={"day_type": DayType.WEEKDAY, "required_count": 2},
        )
        ShiftStaffingRequirements.objects.get_or_create(
            department=gc_emergency, team=gc_er_team_a, job_role=nurse,
            shift_category=ShiftType.DAY,
            defaults={"day_type": DayType.WEEKDAY, "required_count": 4},
        )
        ShiftStaffingRequirements.objects.get_or_create(
            department=gc_emergency, team=gc_er_team_a, job_role=nurse,
            shift_category=ShiftType.NIGHT,
            defaults={"day_type": DayType.WEEKDAY, "required_count": 2},
        )
        ShiftStaffingRequirements.objects.get_or_create(
            department=gc_icu, team=gc_icu_team_a, job_role=nurse,
            shift_category=ShiftType.DAY,
            defaults={"day_type": DayType.WEEKDAY, "required_count": 3},
        )

        # ---------------------
        # Shifts — recreated each run
        # ---------------------
        Shift.objects.filter(department__hospital=gc_hospital).delete()
        Shift.objects.filter(department__hospital=bne_hospital).delete()

        now = timezone.now()
        created_shifts = 0

        for day in range(1, 6):
            day_base = (now + timedelta(days=day)).replace(
                hour=7, minute=0, second=0, microsecond=0
            )
            night_base = (now + timedelta(days=day)).replace(
                hour=21, minute=0, second=0, microsecond=0
            )

            # --- Gold Coast Emergency Team A: doctor day shift (doctor1 only) ---
            gc_er_doc_day = Shift.objects.create(
                department=gc_emergency, team=gc_er_team_a, job=doctor,
                shift_type=ShiftType.DAY,
                start=day_base, end=day_base + timedelta(hours=10),
                created_by=admin_user, notes="GC Emergency Team A Doctor Day Shift",
            )
            created_shifts += 1
            ShiftAssignment.objects.create(shift=gc_er_doc_day, employee=gc_doctor_emp, status="assigned")

            # --- Gold Coast Emergency Team A: nurse day shift ---
            gc_er_nurse_day = Shift.objects.create(
                department=gc_emergency, team=gc_er_team_a, job=nurse,
                shift_type=ShiftType.DAY,
                start=day_base, end=day_base + timedelta(hours=10),
                created_by=admin_user, notes="GC Emergency Team A Nurse Day Shift",
            )
            created_shifts += 1
            ShiftAssignment.objects.create(shift=gc_er_nurse_day, employee=gc_nurse_emp, status="assigned")

            # --- Gold Coast Emergency Team A: doctor night shift (doctor4 only) ---
            gc_er_doc_night = Shift.objects.create(
                department=gc_emergency, team=gc_er_team_a, job=doctor,
                shift_type=ShiftType.NIGHT,
                start=night_base, end=night_base + timedelta(hours=9),
                created_by=admin_user, notes="GC Emergency Team A Doctor Night Shift",
            )
            created_shifts += 1
            ShiftAssignment.objects.create(shift=gc_er_doc_night, employee=gc_er_doctor2_emp, status="assigned")

            # --- Gold Coast Emergency Team B: nurse night shifts ---
            gc_er_night = Shift.objects.create(
                department=gc_emergency, team=gc_er_team_b, job=nurse,
                shift_type=ShiftType.NIGHT,
                start=night_base, end=night_base + timedelta(hours=9),
                created_by=admin_user, notes="GC Emergency Night Shift",
            )
            created_shifts += 1
            ShiftAssignment.objects.create(shift=gc_er_night, employee=gc_nurse_emp, status="assigned")

            # --- Gold Coast ICU: day shifts ---
            gc_icu_day = Shift.objects.create(
                department=gc_icu, team=gc_icu_team_a, job=nurse,
                shift_type=ShiftType.DAY,
                start=day_base, end=day_base + timedelta(hours=12),
                created_by=admin_user, notes="GC ICU Day Shift",
            )
            created_shifts += 1
            ShiftAssignment.objects.create(shift=gc_icu_day, employee=gc_icu_nurse_emp, status="assigned")

            # --- Gold Coast Cardiology: day shifts ---
            gc_card_day = Shift.objects.create(
                department=gc_cardiology, team=gc_card_team_a, job=doctor,
                shift_type=ShiftType.DAY,
                start=day_base, end=day_base + timedelta(hours=8),
                created_by=admin_user, notes="GC Cardiology Day Shift",
            )
            created_shifts += 1
            ShiftAssignment.objects.create(shift=gc_card_day, employee=gc_card_doctor_emp, status="assigned")

            # --- Brisbane Emergency: day shifts ---
            bne_er_day = Shift.objects.create(
                department=bne_emergency, team=bne_er_team_a, job=doctor,
                shift_type=ShiftType.DAY,
                start=day_base, end=day_base + timedelta(hours=10),
                created_by=admin_user, notes="BNE Emergency Day Shift",
            )
            created_shifts += 1
            for emp in bne_er_employees:
                ShiftAssignment.objects.create(shift=bne_er_day, employee=emp, status="assigned")

            # --- Brisbane Emergency: night shifts ---
            bne_er_night = Shift.objects.create(
                department=bne_emergency, team=bne_er_team_b, job=nurse,
                shift_type=ShiftType.NIGHT,
                start=night_base, end=night_base + timedelta(hours=9),
                created_by=admin_user, notes="BNE Emergency Night Shift",
            )
            created_shifts += 1
            ShiftAssignment.objects.create(shift=bne_er_night, employee=bne_nurse_emp, status="assigned")

            # --- Brisbane Surgery: day shifts ---
            bne_surg_day = Shift.objects.create(
                department=bne_surgery, team=bne_surg_team_a, job=technician,
                shift_type=ShiftType.DAY,
                start=day_base, end=day_base + timedelta(hours=8),
                created_by=admin_user, notes="BNE Surgery Day Shift",
            )
            created_shifts += 1
            ShiftAssignment.objects.create(shift=bne_surg_day, employee=bne_tech_emp, status="assigned")

        all_employees = gc_er_employees + [gc_icu_nurse_emp, gc_card_doctor_emp, bne_tech_emp] + bne_er_employees
        self.stdout.write(
            self.style.SUCCESS(
                f"✅ Seeded 2 hospitals with {len(set(all_employees))} employees and "
                f"{created_shifts} shifts.\n"
                "   Login (email / password):\n"
                "     admin@hospital.test / admin123        (admin_staff)\n"
                "     doctor1@hospital.test / test123       (GC Emergency Team A doctor)\n"
                "     doctor4@hospital.test / test123       (GC Emergency Team A doctor)\n"
                "     nurse1@hospital.test / test123        (GC Emergency Team A nurse)\n"
                "     nurse2@hospital.test / test123        (GC ICU nurse)\n"
                "     doctor2@hospital.test / test123       (GC Cardiology doctor)\n"
                "     doctor3@hospital.test / test123       (BNE Emergency doctor)\n"
                "     nurse3@hospital.test / test123        (BNE Emergency nurse)\n"
                "     tech1@hospital.test / test123         (BNE Surgery technician)"
            )
        )

    def _make_user(self, email, first_name, last_name, role, password):
        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "username": email,
                "first_name": first_name,
                "last_name": last_name,
                "role": role,
            },
        )
        if created:
            user.set_password(password)
            user.save()
        return user

    def _make_employee(self, user, employee_id, job, department, team):
        employee, _ = Employee.objects.get_or_create(
            user=user,
            defaults={
                "employee_id": employee_id,
                "job": job,
                "department": department,
                "team": team,
            },
        )
        return employee
