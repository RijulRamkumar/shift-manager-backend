from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.views import TokenObtainPairView

from .serializers import (
    CustomTokenObtainPairSerializer,
    TimeOffRequestSerializer,
    ShiftSwapRequestSerializer,
    EmployeeSettingsSerializer,
    ShiftSerializer,
    DepartmentSerializer,
    ChangePasswordSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    AdminShiftSerializer,
    NotificationSerializer,
)
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count

from datetime import timedelta

from core.models import (
    AdminProfile,
    Employee,
    Hospital,
    Shift,
    Department,
    ShiftAssignment,
    ShiftSwapRequest,
    ShiftStaffingRequirements,
    TimeOffRequest,
    Notification,
)
from core.notifications import notify
from core.scheduling import assignment_conflict

User = get_user_model()


def _day_type_for_shift(shift):
    """Derive DayType from shift.start weekday (no public-holiday table yet)."""
    weekday = shift.start.weekday()  # 0=Mon … 6=Sun
    return "weekend" if weekday >= 5 else "weekday"


def lookup_staffing_requirement(shift):
    """Return the best-matching ShiftStaffingRequirements row, or None."""
    day_type = _day_type_for_shift(shift)
    base = dict(
        department=shift.department,
        job_role=shift.job,
        shift_category=shift.shift_type,
        day_type=day_type,
    )
    req = ShiftStaffingRequirements.objects.filter(team=shift.team, **base).first()
    if not req:
        req = ShiftStaffingRequirements.objects.filter(team=None, **base).first()
    return req


def required_count_for_shift(shift):
    """Required headcount for a shift, using snapshot when available."""
    if shift.staffing_requirement_id is not None:
        return shift.staffing_requirement.required_count
    req = lookup_staffing_requirement(shift)
    return req.required_count if req else None


class ShiftListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response({"detail": "No employee record found."}, status=404)

        now = timezone.now()

        assignments = ShiftAssignment.objects.filter(
            employee=employee, shift__start__gte=now, status="assigned"
        ).select_related("shift")

        data = [
            {
                "id": a.id,
                "shift": {
                    "id": a.shift.id,
                    "shift_type": a.shift.get_shift_type_display(),
                    "start": a.shift.start.isoformat(),
                    "end": a.shift.end.isoformat(),
                    "department": a.shift.department.name,
                },
            }
            for a in assignments
        ]

        return Response(data)

    def post(self, request):
        serializer = ShiftSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AvailableShiftAssignmentsView(APIView):
    """Get shift assignments from other employees for swapping"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response([])

        # Future shifts from employees in the same team, hospital, and job role only.
        now = timezone.now()
        available_assignments = (
            ShiftAssignment.objects.filter(
                shift__start__gte=now,
                status="assigned",
                employee__team=employee.team,
                employee__job=employee.job,
                employee__department__hospital=employee.department.hospital,
            )
            .exclude(employee=employee)
            .select_related("employee", "employee__user", "shift", "shift__department")
            .order_by("shift__start")
        )
        # Serialize with employee info
        data = []
        for assignment in available_assignments:
            data.append(
                {
                    "id": assignment.id,
                    "employee_id": assignment.employee.id,
                    "employee_name": assignment.employee.user.get_full_name(),
                    "shift": {
                        "id": assignment.shift.id,
                        "shift_type": assignment.shift.get_shift_type_display(),
                        "start": assignment.shift.start.isoformat(),
                        "end": assignment.shift.end.isoformat(),
                        "department": assignment.shift.department.name,
                    },
                }
            )

        return Response(data)


class DepartmentListCreateView(APIView):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer


class GetFullRecordView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        try:
            employee = Employee.objects.select_related("job", "department", "team").get(
                user=user
            )
        except Employee.DoesNotExist:
            return Response(
                {"error": "Employee record not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        now = timezone.now()

        week_start = now - timedelta(days=now.weekday())
        week_start = week_start.replace(hour=0, minute=0, second=0)
        week_end = week_start + timedelta(days=7)

        assignments = ShiftAssignment.objects.select_related("shift").filter(
            employee=employee,
            shift__start__gte=week_start,
            shift__start__lt=week_end,
        )

        hours_scheduled = sum((a.shift.duration_minutes()) / 60 for a in assignments)

        now = timezone.now()

        hours_worked = sum(
            (a.shift.duration_minutes()) / 60 for a in assignments if a.shift.end <= now
        )

        next_assignment = (
            ShiftAssignment.objects.select_related("shift")
            .filter(
                employee=employee,
                shift__start__gte=now,
            )
            .order_by("shift__start")
            .first()
        )

        next_shift = None
        if next_assignment:
            shift = next_assignment.shift
            next_shift = {
                "id": shift.id,
                "category": shift.get_shift_type_display(),
                "start": shift.start.isoformat(),
                "end": shift.end.isoformat(),
                "required": required_count_for_shift(shift),
                "assigned": shift.assignments.exclude(status="cancelled").count(),
            }

        weekly_shifts = []

        for i in range(7):
            day = week_start + timedelta(days=i)
            assignment = assignments.filter(shift__start__date=day.date()).first()

            if assignment:
                shift = assignment.shift
                weekly_shifts.append(
                    {
                        "date": day.date().isoformat(),
                        "day": day.strftime("%a"),
                        "category": shift.get_shift_type_display(),
                        "start": shift.start.strftime("%H:%M"),
                        "end": shift.end.strftime("%H:%M"),
                    }
                )
            else:
                weekly_shifts.append(
                    {
                        "date": day.date().isoformat(),
                        "day": day.strftime("%a"),
                        "category": "Off",
                        "start": None,
                        "end": None,
                    }
                )

        return Response(
            {
                "employee": {
                    "name": user.first_name,
                    "role": employee.job.name,
                    "department": employee.department.name,
                    "team": employee.team.name,
                    "hospital": employee.department.hospital.name,
                    "timezone": employee.department.hospital.timezone,
                },
                "weekly_summary": {
                    "hours_worked": round(hours_worked),
                    "hours_scheduled": round(hours_scheduled),
                },
                "next_shift": next_shift,
                "weekly_shifts": weekly_shifts,
            }
        )


class GetPersonalInfo(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        try:
            employee = Employee.objects.get(user=user)
        except Employee.DoesNotExist:
            return Response(
                {"error": "Employee record not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            {
                "professional_information": {
                    "role": employee.job.name,
                    "department": employee.department.name,
                    "team": employee.team.name,
                    "hospital": employee.department.hospital.name,
                },
                "personal_information": {
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "email": user.email,
                    "username": user.username,
                },
            }
        )


class LoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


class SettingsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            employee = Employee.objects.select_related(
                "user", "job", "department", "team", "department__hospital"
            ).get(user=request.user)
            serializer = EmployeeSettingsSerializer(employee)
            return Response(serializer.data)
        except Employee.DoesNotExist:
            user = request.user
            return Response(
                {
                    "is_admin": True,
                    "role": user.role,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "email": user.email,
                    "hospitals": list(get_admin_hospitals(user).values("id", "name", "timezone")),
                }
            )

    def patch(self, request):
        try:
            employee = Employee.objects.get(user=request.user)
            serializer = EmployeeSettingsSerializer(
                employee, data=request.data, partial=True
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)
        except Employee.DoesNotExist:
            user = request.user
            for field in ("first_name", "last_name", "email"):
                if field in request.data:
                    setattr(user, field, request.data[field])
            user.save()
            return Response(
                {
                    "is_admin": True,
                    "role": user.role,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "email": user.email,
                    "hospitals": list(get_admin_hospitals(user).values("id", "name", "timezone")),
                }
            )


class AdminDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):

        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )

        now = timezone.now()
        hospitals = get_admin_hospitals(request.user)

        total_employees = Employee.objects.filter(
            is_active=True, department__hospital__in=hospitals
        ).count()

        # Count employees currently on shift per department & team
        on_shift_assignments = ShiftAssignment.objects.filter(
            shift__start__lte=now,
            shift__end__gte=now,
            shift__department__hospital__in=hospitals,
        ).exclude(status="cancelled")

        employees_per_team = (
            on_shift_assignments.values(
                "employee__department__name", "employee__team__name"
            )
            .annotate(employees_on_shift=Count("employee"))
            .order_by("employee__department__name", "employee__team__name")
        )

        # Convert to list of dicts
        employees_per_team_data = [
            {
                "department": e["employee__department__name"],
                "team": e["employee__team__name"],
                "employees_on_shift": e["employees_on_shift"],
            }
            for e in employees_per_team
        ]

        # Staffing alerts (keep same)
        today_shifts = (
            Shift.objects.filter(
                start__date=now.date(), department__hospital__in=hospitals
            )
            .select_related("department", "job")
            .prefetch_related("assignments")
        )

        alerts = []
        seen = set()
        for shift in today_shifts:
            req = ShiftStaffingRequirements.objects.filter(
                department=shift.department,
                job_role=shift.job,
                shift_category=shift.shift_type,
            ).first()
            if req:
                assigned = shift.assignments.exclude(status="cancelled").count()
                if assigned < req.required_count:
                    key = (shift.department_id, shift.shift_type)
                    if key not in seen:
                        seen.add(key)
                        alerts.append(
                            {
                                "department": shift.department.name,
                                "shift": shift.get_shift_type_display(),
                                "assigned": assigned,
                                "required": req.required_count,
                            }
                        )

        pending_time_off = TimeOffRequest.objects.filter(
            status="pending", employee__department__hospital__in=hospitals
        ).count()
        pending_swaps = ShiftSwapRequest.objects.filter(
            status__in=["pending", "accepted"],
            requester__department__hospital__in=hospitals,
        ).count()

        return Response(
            {
                "total_employees": total_employees,
                "on_shift_now": on_shift_assignments.count(),
                "pending_time_off": pending_time_off,
                "pending_swaps": pending_swaps,
                "staffing_alerts": alerts,
                "employees_per_team": employees_per_team_data,
            }
        )


class CancelSwapRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):

        swap = get_object_or_404(ShiftSwapRequest, id=pk)

        if swap.requester.user != request.user:
            return Response(
                {"error": "You cannot cancel this request"},
                status=status.HTTP_403_FORBIDDEN,
            )

        swap.status = "cancelled"
        swap.save()

        return Response({"message": "Request cancelled"})


# Helper function to check if user is admin
def is_admin(user):
    return user.role in ["admin", "admin_staff"]


def get_admin_hospitals(user):
    try:
        return user.admin_profile.hospitals.all()
    except AdminProfile.DoesNotExist:
        return Hospital.objects.none()


class CreateSwapRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response(
                {"error": "No employee record found."}, status=status.HTTP_404_NOT_FOUND
            )

        requester_assignment_id = request.data.get("requester_assignment_id")
        target_assignment_id = request.data.get("target_assignment_id")
        reason = request.data.get("reason", "")

        requester_assignment = get_object_or_404(
            ShiftAssignment, id=requester_assignment_id
        )
        target_assignment = get_object_or_404(ShiftAssignment, id=target_assignment_id)

        # Verify the requester owns the requester assignment
        if requester_assignment.employee != employee:
            return Response(
                {"error": "You do not own this shift assignment"},
                status=status.HTTP_403_FORBIDDEN,
            )

        target_employee = target_assignment.employee

        if employee.job != target_employee.job:
            return Response(
                {"error": "Shift swaps can only be made between employees with the same job role"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if employee.department.hospital != target_employee.department.hospital:
            return Response(
                {"error": "Shift swaps can only be made within the same hospital"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if employee.team != target_employee.team:
            return Response(
                {"error": "Shift swaps can only be made within the same team"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        swap = ShiftSwapRequest.objects.create(
            requester=employee,
            requester_assignment=requester_assignment,
            target_employee=target_assignment.employee,
            target_assignment=target_assignment,
            reason=reason,
            status="pending",
        )

        notify(
            target_assignment.employee.user,
            "New shift swap request",
            f"{employee.user.get_full_name()} wants to swap a shift with you.",
            category="swap",
        )

        serializer = ShiftSwapRequestSerializer(swap)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SwapRequestListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if is_admin(request.user):
            hospitals = get_admin_hospitals(request.user)
            incoming = ShiftSwapRequest.objects.filter(
                status__in=["pending", "accepted"],
                requester__department__hospital__in=hospitals,
            )
            return Response(
                {
                    "incoming": ShiftSwapRequestSerializer(incoming, many=True).data,
                    "outgoing": [],
                }
            )

        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response(
                {"error": "No employee record found."}, status=status.HTTP_404_NOT_FOUND
            )

        incoming = ShiftSwapRequest.objects.filter(target_employee=employee).exclude(
            status="cancelled"
        )
        outgoing = ShiftSwapRequest.objects.filter(requester=employee).exclude(
            status="cancelled"
        )

        return Response(
            {
                "incoming": ShiftSwapRequestSerializer(incoming, many=True).data,
                "outgoing": ShiftSwapRequestSerializer(outgoing, many=True).data,
            }
        )


class AcceptSwapRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response(
                {"error": "No employee record found."}, status=status.HTTP_404_NOT_FOUND
            )

        swap = get_object_or_404(ShiftSwapRequest, id=pk)

        if swap.target_employee != employee:
            return Response(
                {"error": "You cannot accept this request"},
                status=status.HTTP_403_FORBIDDEN,
            )

        if swap.status != "pending":
            return Response(
                {"error": "Only pending requests can be accepted"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        swap.status = "accepted"
        swap.save()

        notify(
            swap.requester.user,
            "Swap request accepted",
            f"{employee.user.get_full_name()} accepted your swap request. "
            "Awaiting admin approval.",
            category="swap",
        )

        return Response(
            ShiftSwapRequestSerializer(swap).data, status=status.HTTP_200_OK
        )


class RejectSwapRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response(
                {"error": "No employee record found."}, status=status.HTTP_404_NOT_FOUND
            )

        swap = get_object_or_404(ShiftSwapRequest, id=pk)

        if swap.target_employee != employee:
            return Response(
                {"error": "You cannot reject this request"},
                status=status.HTTP_403_FORBIDDEN,
            )

        swap.status = "rejected"
        swap.save()

        notify(
            swap.requester.user,
            "Swap request declined",
            f"{employee.user.get_full_name()} declined your swap request.",
            category="swap",
        )

        return Response(
            ShiftSwapRequestSerializer(swap).data, status=status.HTTP_200_OK
        )


# Time Off Request Views
class CreateTimeOffRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response(
                {"error": "No employee record found."}, status=status.HTTP_404_NOT_FOUND
            )

        serializer = TimeOffRequestSerializer(data=request.data)
        if serializer.is_valid():
            serializer.validated_data["employee"] = employee
            serializer.save(employee=employee)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class TimeOffRequestListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if is_admin(request.user):
            hospitals = get_admin_hospitals(request.user)
            requests = TimeOffRequest.objects.filter(
                employee__department__hospital__in=hospitals
            )
            status_filter = request.query_params.get("status")
            if status_filter:
                requests = requests.filter(status=status_filter)
            return Response(TimeOffRequestSerializer(requests, many=True).data)

        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response(
                {"error": "No employee record found."}, status=status.HTTP_404_NOT_FOUND
            )

        requests = TimeOffRequest.objects.filter(employee=employee)
        status_filter = request.query_params.get("status")
        if status_filter:
            requests = requests.filter(status=status_filter)

        serializer = TimeOffRequestSerializer(requests, many=True)
        return Response(serializer.data)


class ApproveTimeOffRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not is_admin(request.user):
            return Response(
                {"error": "Only admins can approve time off requests"},
                status=status.HTTP_403_FORBIDDEN,
            )

        time_off = get_object_or_404(TimeOffRequest, id=pk)

        if time_off.status != "pending":
            return Response(
                {"error": "Only pending requests can be approved"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        time_off.status = "approved"
        time_off.approved_by = request.user
        time_off.approval_notes = request.data.get("approval_notes", "")
        time_off.save()

        notify(
            time_off.employee.user,
            "Time off approved",
            f"Your {time_off.get_time_off_type_display()} "
            f"({time_off.start_date} to {time_off.end_date}) was approved.",
            category="time_off",
        )

        serializer = TimeOffRequestSerializer(time_off)
        return Response(serializer.data, status=status.HTTP_200_OK)


class RejectTimeOffRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not is_admin(request.user):
            return Response(
                {"error": "Only admins can reject time off requests"},
                status=status.HTTP_403_FORBIDDEN,
            )

        time_off = get_object_or_404(TimeOffRequest, id=pk)

        if time_off.status != "pending":
            return Response(
                {"error": "Only pending requests can be rejected"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        time_off.status = "rejected"
        time_off.approved_by = request.user
        time_off.approval_notes = request.data.get("approval_notes", "")
        time_off.save()

        notify(
            time_off.employee.user,
            "Time off declined",
            f"Your {time_off.get_time_off_type_display()} "
            f"({time_off.start_date} to {time_off.end_date}) was declined.",
            category="time_off",
        )

        serializer = TimeOffRequestSerializer(time_off)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ApproveSwapRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not is_admin(request.user):
            return Response(
                {"error": "Only admins can approve swap requests"},
                status=status.HTTP_403_FORBIDDEN,
            )

        swap = get_object_or_404(ShiftSwapRequest, id=pk)

        if swap.status != "accepted":
            return Response(
                {"error": "Request must be accepted by target employee first"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        requester_assignment = swap.requester_assignment
        target_assignment = swap.target_assignment

        # Re-validate eligibility at approval time: both shifts must still be
        # in the future and both assignments still active.
        now = timezone.now()
        if requester_assignment.shift.start <= now or target_assignment.shift.start <= now:
            return Response(
                {"error": "One of the shifts has already started; swap can no longer be approved."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if requester_assignment.status == "cancelled" or target_assignment.status == "cancelled":
            return Response(
                {"error": "One of the shift assignments is no longer active."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        requester_employee = requester_assignment.employee
        target_employee = target_assignment.employee

        if requester_employee.job != target_employee.job:
            return Response(
                {"error": "Employees no longer share the same job role; swap cannot be approved"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if requester_employee.department.hospital != target_employee.department.hospital:
            return Response(
                {"error": "Employees are no longer in the same hospital; swap cannot be approved"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if requester_employee.team != target_employee.team:
            return Response(
                {"error": "Employees are no longer in the same team; swap cannot be approved"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # After the swap each employee takes the other's shift; make sure that
        # does not double-book them or clash with approved leave.
        conflict = assignment_conflict(
            target_employee, requester_assignment.shift, requester_assignment.id
        ) or assignment_conflict(
            requester_employee, target_assignment.shift, target_assignment.id
        )
        if conflict:
            return Response({"error": conflict}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            requester_assignment.employee = target_employee
            target_assignment.employee = requester_employee

            requester_assignment.save()
            target_assignment.save()

            swap.status = "approved"
            swap.approved_by = request.user
            swap.save()

        for employee in (requester_employee, target_employee):
            notify(
                employee.user,
                "Shift swap approved",
                "Your shift swap was approved by an admin. Check your schedule.",
                category="swap",
            )

        serializer = ShiftSwapRequestSerializer(swap)
        return Response(serializer.data, status=status.HTTP_200_OK)


class RejectSwapApprovalView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not is_admin(request.user):
            return Response(
                {"error": "Only admins can reject swap requests"},
                status=status.HTTP_403_FORBIDDEN,
            )

        swap = get_object_or_404(ShiftSwapRequest, id=pk)

        if swap.status != "accepted":
            return Response(
                {"error": "Only accepted requests can be rejected"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        swap.status = "rejected"
        swap.save()

        for employee in (swap.requester, swap.target_employee):
            notify(
                employee.user,
                "Shift swap rejected",
                "An admin rejected the shift swap. Your schedule is unchanged.",
                category="swap",
            )

        serializer = ShiftSwapRequestSerializer(swap)
        return Response(serializer.data, status=status.HTTP_200_OK)


def _assignment_payload(assignment):
    """Shared serialization for an employee's own assignment."""
    shift = assignment.shift
    return {
        "id": assignment.id,
        "status": assignment.status,
        "shift": {
            "id": shift.id,
            "shift_type": shift.get_shift_type_display(),
            "start": shift.start.isoformat(),
            "end": shift.end.isoformat(),
            "department": shift.department.name,
        },
    }


class MyShiftsView(APIView):
    """The signed-in employee's upcoming (or date-ranged) assignments.

    Backs the mobile Management screen and the full-schedule view. Supports
    optional ?start=YYYY-MM-DD&end=YYYY-MM-DD; defaults to all upcoming.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response([])

        assignments = (
            ShiftAssignment.objects.filter(employee=employee)
            .exclude(status="cancelled")
            .select_related("shift", "shift__department")
            .order_by("shift__start")
        )

        start = request.query_params.get("start")
        end = request.query_params.get("end")
        if start and parse_date(start):
            assignments = assignments.filter(shift__start__date__gte=parse_date(start))
        if end and parse_date(end):
            assignments = assignments.filter(shift__start__date__lte=parse_date(end))
        if not start and not end:
            assignments = assignments.filter(shift__start__gte=timezone.now())

        return Response([_assignment_payload(a) for a in assignments])


class ShiftDetailView(APIView):
    """Detail for a single shift, including co-workers on the same shift."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        shift = get_object_or_404(
            Shift.objects.select_related("department", "department__hospital", "team", "job"), id=pk
        )
        coworkers = [
            {
                "employee_id": a.employee.id,
                "name": a.employee.user.get_full_name(),
                "role": a.employee.job.name,
                "status": a.status,
            }
            for a in shift.assignments.exclude(status="cancelled").select_related(
                "employee", "employee__user", "employee__job"
            )
        ]
        return Response(
            {
                "id": shift.id,
                "shift_type": shift.get_shift_type_display(),
                "start": shift.start.isoformat(),
                "end": shift.end.isoformat(),
                "department": shift.department.name,
                "team": shift.team.name,
                "job": shift.job.name,
                "notes": shift.notes,
                "required": required_count_for_shift(shift),
                "assigned": len(coworkers),
                "coworkers": coworkers,
                "hospital_timezone": shift.department.hospital.timezone,
            }
        )


class CancelTimeOffRequestView(APIView):
    """Employee cancels their own pending time-off request."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            employee = request.user.employee
        except Employee.DoesNotExist:
            return Response(
                {"error": "No employee record found."}, status=status.HTTP_404_NOT_FOUND
            )

        time_off = get_object_or_404(TimeOffRequest, id=pk)
        if time_off.employee != employee:
            return Response(
                {"error": "You cannot cancel this request."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if time_off.status != "pending":
            return Response(
                {"error": "Only pending requests can be cancelled."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        time_off.status = "cancelled"
        time_off.save()
        return Response(TimeOffRequestSerializer(time_off).data)


# ---------------------------------------------------------------------------
# Account: change / reset password, push-token registration
# ---------------------------------------------------------------------------


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save()
        return Response({"message": "Password updated."})


class PasswordResetRequestView(APIView):
    """Generate a reset token and email it. Always returns 200 so the endpoint
    does not leak which emails exist. In DEBUG the uid/token are returned to
    make the flow testable without a real mail server.
    """

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        response = {"message": "If that email exists, a reset link has been sent."}
        user = User.objects.filter(email__iexact=email).first()
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            send_mail(
                subject="Reset your password",
                message=(
                    "Use the following details in the app to reset your password.\n"
                    f"uid: {uid}\ntoken: {token}"
                ),
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "no-reply@example.com"),
                recipient_list=[user.email],
                fail_silently=True,
            )
            if settings.DEBUG:
                response.update({"uid": uid, "token": token})
        return Response(response)


class PasswordResetConfirmView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            uid = force_str(urlsafe_base64_decode(data["uid"]))
            user = User.objects.get(pk=uid)
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            return Response(
                {"error": "Invalid reset link."}, status=status.HTTP_400_BAD_REQUEST
            )

        if not default_token_generator.check_token(user, data["token"]):
            return Response(
                {"error": "Invalid or expired reset link."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(data["new_password"])
        user.save()
        return Response({"message": "Password reset successful."})


class RegisterPushTokenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        token = request.data.get("expo_push_token", "")
        request.user.expo_push_token = token
        request.user.save(update_fields=["expo_push_token"])
        return Response({"message": "Push token registered."})


# ---------------------------------------------------------------------------
# Notifications (in-app inbox)
# ---------------------------------------------------------------------------


class NotificationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        notifications = Notification.objects.filter(recipient=request.user)
        unread = notifications.filter(is_read=False).count()
        return Response(
            {
                "unread_count": unread,
                "results": NotificationSerializer(notifications, many=True).data,
            }
        )


class MarkNotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        notification = get_object_or_404(
            Notification, id=pk, recipient=request.user
        )
        notification.is_read = True
        notification.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notification).data)


class MarkAllNotificationsReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        Notification.objects.filter(recipient=request.user, is_read=False).update(
            is_read=True
        )
        return Response({"message": "All notifications marked read."})


# ---------------------------------------------------------------------------
# Admin / manager shift management
# ---------------------------------------------------------------------------


class AdminShiftListCreateView(APIView):
    """List shifts (optionally by date range) and create new shifts."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )

        hospitals = get_admin_hospitals(request.user)
        shifts = (
            Shift.objects.filter(department__hospital__in=hospitals)
            .select_related("department", "team", "job")
            .prefetch_related("assignments__employee__user")
            .order_by("start")
        )

        start = request.query_params.get("start")
        end = request.query_params.get("end")
        if start and parse_date(start):
            shifts = shifts.filter(start__date__gte=parse_date(start))
        if end and parse_date(end):
            shifts = shifts.filter(start__date__lte=parse_date(end))
        if not start and not end:
            shifts = shifts.filter(start__date=timezone.now().date())

        department = request.query_params.get("department")
        if department:
            shifts = shifts.filter(department_id=department)

        return Response(AdminShiftSerializer(shifts, many=True).data)

    def post(self, request):
        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )

        serializer = AdminShiftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        shift = serializer.save(created_by=request.user)
        req = lookup_staffing_requirement(shift)
        if req:
            shift.staffing_requirement = req
            shift.required_count = req.required_count
            shift.save(update_fields=["staffing_requirement", "required_count"])
        return Response(
            AdminShiftSerializer(shift).data, status=status.HTTP_201_CREATED
        )


class AdminShiftDetailView(APIView):
    """Edit or cancel (delete) a single shift."""

    permission_classes = [IsAuthenticated]

    def _get_shift(self, request, pk):
        hospitals = get_admin_hospitals(request.user)
        return get_object_or_404(
            Shift, id=pk, department__hospital__in=hospitals
        )

    def patch(self, request, pk):
        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )
        shift = self._get_shift(request, pk)
        serializer = AdminShiftSerializer(shift, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )
        shift = self._get_shift(request, pk)
        # Notify everyone currently assigned that the shift is being cancelled.
        for assignment in shift.assignments.exclude(status="cancelled").select_related(
            "employee__user"
        ):
            notify(
                assignment.employee.user,
                "Shift cancelled",
                f"Your {shift.get_shift_type_display()} on "
                f"{shift.start:%Y-%m-%d %H:%M} was cancelled.",
                category="shift",
            )
        shift.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AssignEmployeeView(APIView):
    """Assign an employee to a shift, enforcing overlap/leave integrity."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )

        hospitals = get_admin_hospitals(request.user)
        shift = get_object_or_404(
            Shift, id=pk, department__hospital__in=hospitals
        )
        employee = get_object_or_404(
            Employee, id=request.data.get("employee_id")
        )

        if employee.job_id != shift.job_id:
            return Response(
                {"error": f"Employee's job ({employee.job}) does not match shift job ({shift.job})."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if shift.assignments.filter(employee=employee).exclude(
            status="cancelled"
        ).exists():
            return Response(
                {"error": "Employee is already assigned to this shift."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        conflict = assignment_conflict(employee, shift)
        if conflict:
            return Response({"error": conflict}, status=status.HTTP_400_BAD_REQUEST)

        ShiftAssignment.objects.create(
            shift=shift, employee=employee, assigned_by=request.user
        )
        notify(
            employee.user,
            "New shift assigned",
            f"You have been assigned a {shift.get_shift_type_display()} on "
            f"{shift.start:%Y-%m-%d %H:%M}.",
            category="shift",
        )
        return Response(AdminShiftSerializer(shift).data, status=status.HTTP_201_CREATED)


class UnassignEmployeeView(APIView):
    """Remove an assignment from a shift."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )

        hospitals = get_admin_hospitals(request.user)
        assignment = get_object_or_404(
            ShiftAssignment,
            id=pk,
            shift__department__hospital__in=hospitals,
        )
        shift = assignment.shift
        employee = assignment.employee
        assignment.delete()
        notify(
            employee.user,
            "Removed from shift",
            f"You were removed from the {shift.get_shift_type_display()} on "
            f"{shift.start:%Y-%m-%d %H:%M}.",
            category="shift",
        )
        return Response(AdminShiftSerializer(shift).data)


class ManageOptionsView(APIView):
    """Form options for the manager scheduling screen: departments (with their
    teams), jobs, and shift-type choices — scoped to the admin's hospital(s).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )

        hospitals = get_admin_hospitals(request.user)
        departments = (
            Department.objects.filter(hospital__in=hospitals)
            .prefetch_related("teams")
            .order_by("name")
        )
        from core.models import Job, ShiftType

        return Response(
            {
                "departments": [
                    {
                        "id": d.id,
                        "name": d.name,
                        "teams": [
                            {"id": t.id, "name": t.name} for t in d.teams.all()
                        ],
                    }
                    for d in departments
                ],
                "jobs": [
                    {"id": j.id, "name": j.name} for j in Job.objects.order_by("name")
                ],
                "shift_types": [
                    {"value": value, "label": label} for value, label in ShiftType.choices
                ],
            }
        )


class AssignableEmployeesView(APIView):
    """Employees an admin can assign, scoped to their hospital(s)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_admin(request.user):
            return Response(
                {"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN
            )

        hospitals = get_admin_hospitals(request.user)
        employees = (
            Employee.objects.filter(
                is_active=True, department__hospital__in=hospitals
            )
            .select_related("user", "job", "department", "team")
            .order_by("user__first_name")
        )
        department = request.query_params.get("department")
        if department:
            employees = employees.filter(department_id=department)

        shift_id = request.query_params.get("shift_id")
        if shift_id:
            try:
                target_shift = Shift.objects.get(id=shift_id, department__hospital__in=hospitals)
                employees = employees.filter(job=target_shift.job)
            except Shift.DoesNotExist:
                pass

        return Response(
            [
                {
                    "id": e.id,
                    "name": e.user.get_full_name(),
                    "job": e.job.name,
                    "department": e.department.name,
                    "team": e.team.name,
                }
                for e in employees
            ]
        )
