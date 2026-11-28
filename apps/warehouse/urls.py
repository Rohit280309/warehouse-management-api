from django.urls import path

from apps.warehouse.views import (
    AvailableWarehouseLocationListView,
    OccupiedWarehouseLocationListView,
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
]
