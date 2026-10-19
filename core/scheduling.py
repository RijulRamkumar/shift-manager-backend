"""Scheduling integrity helpers: overlap and leave-conflict detection."""

from core.models import ShiftAssignment, TimeOffRequest


def overlapping_assignment(employee, shift, exclude_assignment_id=None):
    """Return the first active assignment that time-overlaps `shift` for
    `employee`, or None. Two shifts overlap when start < other.end and
    end > other.start.
    """
    qs = (
        ShiftAssignment.objects.filter(employee=employee)
        .exclude(status="cancelled")
        .filter(shift__start__lt=shift.end, shift__end__gt=shift.start)
        .select_related("shift")
    )
    if exclude_assignment_id is not None:
        qs = qs.exclude(id=exclude_assignment_id)
    return qs.first()


def approved_timeoff_conflict(employee, shift):
    """Return the first approved time-off request that covers any part of
    `shift` for `employee`, or None.
    """
    return (
        TimeOffRequest.objects.filter(
            employee=employee,
            status="approved",
            start_date__lte=shift.end.date(),
            end_date__gte=shift.start.date(),
        ).first()
    )


def assignment_conflict(employee, shift, exclude_assignment_id=None):
    """Return a human-readable conflict message if assigning `employee` to
    `shift` would double-book them or clash with approved leave; else None.
    """
    overlap = overlapping_assignment(employee, shift, exclude_assignment_id)
    if overlap:
        return (
            f"{employee.user.get_full_name()} is already assigned to an "
            f"overlapping shift ({overlap.shift.get_shift_type_display()} "
            f"starting {overlap.shift.start:%Y-%m-%d %H:%M})."
        )

    leave = approved_timeoff_conflict(employee, shift)
    if leave:
        return (
            f"{employee.user.get_full_name()} has approved "
            f"{leave.get_time_off_type_display()} from {leave.start_date} "
            f"to {leave.end_date} that overlaps this shift."
        )

    return None
