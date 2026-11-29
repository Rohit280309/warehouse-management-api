from django.urls import path

from apps.warehouse.views import (
    AvailableWarehouseLocationListView,
    OccupiedWarehouseLocationListView,
    WarehouseHistoryListView,
    WarehouseHistorySummaryView,
    WarehouseLocationDetailView,
    WarehouseLocationListView,
)

urlpatterns = [
    path("locations/", WarehouseLocationListView.as_view(), name="location-list"),
    path(
        "locations/available/",
        AvailableWarehouseLocationListView.as_view(),
        name="location-available",
    ),
    path(
        "locations/occupied/",
        OccupiedWarehouseLocationListView.as_view(),
        name="location-occupied",
    ),
    path(
        "locations/<str:code>/",
        WarehouseLocationDetailView.as_view(),
        name="location-detail",
    ),
    path("history/", WarehouseHistoryListView.as_view(), name="warehouse-history"),
    path(
        "history/summary/",
        WarehouseHistorySummaryView.as_view(),
        name="warehouse-history-summary",
    ),
]
