"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path
from core.views import (
    ShiftListCreateView,
    AvailableShiftAssignmentsView,
    DepartmentListCreateView,
    GetFullRecordView,
    LoginView,
    SettingsView,
    AdminDashboardView,
    CreateSwapRequestView,
    SwapRequestListView,
    AcceptSwapRequestView,
    RejectSwapRequestView,
    CancelSwapRequestView,
    ApproveSwapRequestView,
    RejectSwapApprovalView,
    CreateTimeOffRequestView,
    TimeOffRequestListView,
    ApproveTimeOffRequestView,
    RejectTimeOffRequestView,
    GetPersonalInfo,
)


from rest_framework_simplejwt.views import (
    TokenRefreshView,
)


urlpatterns = [
    path("admin/", admin.site.urls),
    path("shifts/current/", ShiftListCreateView.as_view()),
    path("shifts/available/", AvailableShiftAssignmentsView.as_view()),
    path("departments/", DepartmentListCreateView.as_view()),
    path("full_record/", GetFullRecordView.as_view()),
    path("api/admin/dashboard/", AdminDashboardView.as_view()),
    path("personal_info/", GetPersonalInfo.as_view()),
    path("settings/", SettingsView.as_view()),
    path("auth/login/", LoginView.as_view()),
    path("auth/refresh/", TokenRefreshView.as_view()),
    # Shift Swap Request Endpoints
    path(
        "shifts/swap-request/",
        CreateSwapRequestView.as_view(),
        name="create_swap_request",
    ),
    path("shifts/swap-requests/", SwapRequestListView.as_view(), name="swap_requests"),
    path(
        "shifts/swap-requests/<int:pk>/accept/",
        AcceptSwapRequestView.as_view(),
        name="accept_swap_request",
    ),
    path(
        "shifts/swap-requests/<int:pk>/reject/",
        RejectSwapRequestView.as_view(),
        name="reject_swap_request",
    ),
    path(
        "shifts/swap-requests/<int:pk>/cancel/",
        CancelSwapRequestView.as_view(),
        name="cancel_swap_request",
    ),
    path(
        "shifts/swap-requests/<int:pk>/approve/",
        ApproveSwapRequestView.as_view(),
        name="approve_swap_request",
    ),
    path(
        "shifts/swap-requests/<int:pk>/reject-approval/",
        RejectSwapApprovalView.as_view(),
        name="reject_swap_approval",
    ),
    # Time Off Request Endpoints
    path(
        "time-off-requests/", TimeOffRequestListView.as_view(), name="time_off_requests"
    ),
    path(
        "time-off-requests/create/",
        CreateTimeOffRequestView.as_view(),
        name="create_time_off_request",
    ),
    path(
        "time-off-requests/<int:pk>/approve/",
        ApproveTimeOffRequestView.as_view(),
        name="approve_time_off_request",
    ),
    path(
        "time-off-requests/<int:pk>/reject/",
        RejectTimeOffRequestView.as_view(),
        name="reject_time_off_request",
    ),
]
