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
)
from django.shortcuts import get_object_or_404
from django.utils import timezone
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
)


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
            return Response(
                {"detail": "No employee record found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Get all future shift assignments in same department, excluding own assignments
        now = timezone.now()
        available_assignments = (
            ShiftAssignment.objects.filter(
                shift__department=employee.department,
                employee__team=employee.team,
                shift__job=employee.job,
                shift__start__gte=now,
                status="assigned",
            )
            .exclude(employee=employee)
            .select_related("employee", "shift")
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
                "category": shift.get_shift_type_display(),
                "start": shift.start.isoformat(),
                "end": shift.end.isoformat(),
                "required": 6,
                "assigned": shift.assignments.count(),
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
                    "hospitals": list(get_admin_hospitals(user).values("id", "name")),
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
                    "hospitals": list(get_admin_hospitals(user).values("id", "name")),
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

        swap = ShiftSwapRequest.objects.create(
            requester=employee,
            requester_assignment=requester_assignment,
            target_employee=target_assignment.employee,
            target_assignment=target_assignment,
            reason=reason,
            status="pending",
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

        if swap.status not in ["pending", "approved"]:
            return Response(
                {"error": "This request cannot be accepted in its current state"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        swap.status = "accepted"
        swap.save()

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

        with transaction.atomic():
            # Swap the assignments
            requester_assignment = swap.requester_assignment
            target_assignment = swap.target_assignment

            requester_employee = requester_assignment.employee
            target_employee = target_assignment.employee

            requester_assignment.employee = target_employee
            target_assignment.employee = requester_employee

            requester_assignment.save()
            target_assignment.save()

            swap.status = "approved"
            swap.approved_by = request.user
            swap.save()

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
        swap.approved_by = request.user
        swap.save()

        serializer = ShiftSwapRequestSerializer(swap)
        return Response(serializer.data, status=status.HTTP_200_OK)
