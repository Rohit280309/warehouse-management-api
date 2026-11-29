from django.urls import path

from apps.shuttle.views import (
    ShuttleBatteryUpdateView,
    ShuttleDetailView,
    ShuttleListView,
    ShuttleStatusUpdateView,
)

urlpatterns = [
    path("", ShuttleListView.as_view(), name="shuttle-list"),
    path("<uuid:id>/", ShuttleDetailView.as_view(), name="shuttle-detail"),
    path(
        "<uuid:id>/status/",
        ShuttleStatusUpdateView.as_view(),
        name="shuttle-status-update",
    ),
    path(
        "<uuid:id>/battery/",
        ShuttleBatteryUpdateView.as_view(),
        name="shuttle-battery-update",
    ),
]
