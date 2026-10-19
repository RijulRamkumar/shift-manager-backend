from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase

from core.models import (
    Hospital,
    Department,
    Team,
    Job,
    Employee,
    Shift,
    ShiftAssignment,
    ShiftSwapRequest,
    ShiftType,
    TimeOffRequest,
)

User = get_user_model()


class BaseSetup(APITestCase):
    def setUp(self):
        self.hospital = Hospital.objects.create(name="Test Hospital")
        self.department = Department.objects.create(
            name="Emergency", code="ER", hospital=self.hospital
        )
        self.team = Team.objects.create(department=self.department, name="A")
        self.job = Job.objects.create(name="Nurse")

    def make_employee(self, email, password="StrongPass123!"):
        user = User.objects.create_user(
            username=email, email=email, password=password
        )
        employee = Employee.objects.create(
            user=user,
            employee_id=email.split("@")[0],
            job=self.job,
            department=self.department,
            team=self.team,
        )
        return user, employee

    def make_shift(self, start, hours=8):
        return Shift.objects.create(
            department=self.department,
            team=self.team,
            job=self.job,
            shift_type=ShiftType.DAY,
            start=start,
            end=start + timedelta(hours=hours),
        )


class AuthTests(BaseSetup):
    def test_login_returns_role_and_tokens(self):
        self.make_employee("nurse@test.com")
        res = self.client.post(
            "/auth/login/", {"email": "nurse@test.com", "password": "StrongPass123!"}
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertEqual(res.data["user"]["role"], "employee")

    def test_change_password_requires_correct_current(self):
        user, _ = self.make_employee("nurse@test.com")
        self.client.force_authenticate(user=user)
        res = self.client.post(
            "/auth/change-password/",
            {"current_password": "wrong", "new_password": "AnotherPass123!"},
        )
        self.assertEqual(res.status_code, 400)

    def test_change_password_succeeds(self):
        user, _ = self.make_employee("nurse@test.com")
        self.client.force_authenticate(user=user)
        res = self.client.post(
            "/auth/change-password/",
            {
                "current_password": "StrongPass123!",
                "new_password": "AnotherPass123!",
            },
        )
        self.assertEqual(res.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password("AnotherPass123!"))


class SwapApprovalTests(BaseSetup):
    def test_approval_swaps_assignment_owners(self):
        admin = User.objects.create_user(
            username="boss@test.com",
            email="boss@test.com",
            password="StrongPass123!",
            role="admin",
        )
        u1, e1 = self.make_employee("a@test.com")
        u2, e2 = self.make_employee("b@test.com")

        future = timezone.now() + timedelta(days=2)
        shift1 = self.make_shift(future)
        shift2 = self.make_shift(future + timedelta(days=1))
        a1 = ShiftAssignment.objects.create(shift=shift1, employee=e1)
        a2 = ShiftAssignment.objects.create(shift=shift2, employee=e2)

        swap = ShiftSwapRequest.objects.create(
            requester=e1,
            requester_assignment=a1,
            target_employee=e2,
            target_assignment=a2,
            status="accepted",
        )

        self.client.force_authenticate(user=admin)
        res = self.client.post(f"/shifts/swap-requests/{swap.id}/approve/")
        self.assertEqual(res.status_code, 200)

        a1.refresh_from_db()
        a2.refresh_from_db()
        self.assertEqual(a1.employee, e2)
        self.assertEqual(a2.employee, e1)
        swap.refresh_from_db()
        self.assertEqual(swap.status, "approved")

    def test_cannot_approve_unaccepted_swap(self):
        admin = User.objects.create_user(
            username="boss@test.com", email="boss@test.com",
            password="StrongPass123!", role="admin",
        )
        u1, e1 = self.make_employee("a@test.com")
        u2, e2 = self.make_employee("b@test.com")
        future = timezone.now() + timedelta(days=2)
        a1 = ShiftAssignment.objects.create(shift=self.make_shift(future), employee=e1)
        a2 = ShiftAssignment.objects.create(
            shift=self.make_shift(future + timedelta(days=1)), employee=e2
        )
        swap = ShiftSwapRequest.objects.create(
            requester=e1, requester_assignment=a1,
            target_employee=e2, target_assignment=a2, status="pending",
        )
        self.client.force_authenticate(user=admin)
        res = self.client.post(f"/shifts/swap-requests/{swap.id}/approve/")
        self.assertEqual(res.status_code, 400)


class AssignmentIntegrityTests(BaseSetup):
    def test_overlapping_assignment_rejected(self):
        admin = User.objects.create_user(
            username="boss@test.com", email="boss@test.com",
            password="StrongPass123!", role="admin",
        )
        # Admin needs hospital scope to manage shifts.
        from core.models import AdminProfile
        profile = AdminProfile.objects.create(user=admin)
        profile.hospitals.add(self.hospital)

        u1, e1 = self.make_employee("a@test.com")
        future = timezone.now() + timedelta(days=2)
        existing = self.make_shift(future)
        ShiftAssignment.objects.create(shift=existing, employee=e1)

        # New shift overlapping the existing one.
        overlapping = self.make_shift(future + timedelta(hours=2))

        self.client.force_authenticate(user=admin)
        res = self.client.post(
            f"/manage/shifts/{overlapping.id}/assign/", {"employee_id": e1.id}
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("overlapping", res.data["error"].lower())

    def test_approved_leave_blocks_assignment(self):
        admin = User.objects.create_user(
            username="boss@test.com", email="boss@test.com",
            password="StrongPass123!", role="admin",
        )
        from core.models import AdminProfile
        profile = AdminProfile.objects.create(user=admin)
        profile.hospitals.add(self.hospital)

        u1, e1 = self.make_employee("a@test.com")
        future = timezone.now() + timedelta(days=2)
        shift = self.make_shift(future)
        TimeOffRequest.objects.create(
            employee=e1,
            time_off_type="annual_leave",
            start_date=future.date(),
            end_date=future.date(),
            status="approved",
        )

        self.client.force_authenticate(user=admin)
        res = self.client.post(
            f"/manage/shifts/{shift.id}/assign/", {"employee_id": e1.id}
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("leave", res.data["error"].lower())

    def test_non_overlapping_assignment_succeeds(self):
        admin = User.objects.create_user(
            username="boss@test.com", email="boss@test.com",
            password="StrongPass123!", role="admin",
        )
        from core.models import AdminProfile
        profile = AdminProfile.objects.create(user=admin)
        profile.hospitals.add(self.hospital)

        u1, e1 = self.make_employee("a@test.com")
        future = timezone.now() + timedelta(days=2)
        shift = self.make_shift(future)

        self.client.force_authenticate(user=admin)
        res = self.client.post(
            f"/manage/shifts/{shift.id}/assign/", {"employee_id": e1.id}
        )
        self.assertEqual(res.status_code, 201)
        self.assertTrue(
            ShiftAssignment.objects.filter(shift=shift, employee=e1).exists()
        )


class TimeOffValidationTests(BaseSetup):
    def test_end_before_start_rejected(self):
        user, _ = self.make_employee("a@test.com")
        self.client.force_authenticate(user=user)
        res = self.client.post(
            "/time-off-requests/create/",
            {
                "time_off_type": "annual_leave",
                "start_date": "2026-07-10",
                "end_date": "2026-07-01",
            },
        )
        self.assertEqual(res.status_code, 400)

    def test_cancel_pending_request(self):
        user, employee = self.make_employee("a@test.com")
        req = TimeOffRequest.objects.create(
            employee=employee,
            time_off_type="annual_leave",
            start_date="2026-07-01",
            end_date="2026-07-05",
            status="pending",
        )
        self.client.force_authenticate(user=user)
        res = self.client.post(f"/time-off-requests/{req.id}/cancel/")
        self.assertEqual(res.status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.status, "cancelled")
