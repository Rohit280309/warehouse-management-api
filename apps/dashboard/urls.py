from django.urls import path

from apps.dashboard.views import (
    DashboardOccupancyView,
    DashboardRecentMovementsView,
    DashboardShuttleView,
    DashboardView,
)

urlpatterns = [
    path("", DashboardView.as_view(), name="dashboard-overview"),
    path(
        "recent-movements/",
        DashboardRecentMovementsView.as_view(),
        name="dashboard-recent-movements",
    ),
    path(
        "occupancy/",
        DashboardOccupancyView.as_view(),
        name="dashboard-occupancy",
    ),
    path(
        "shuttle/",
        DashboardShuttleView.as_view(),
        name="dashboard-shuttle",
    ),
]
