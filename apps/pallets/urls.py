from django.urls import path

from apps.pallets.views import (
    LoadPalletView,
    PalletDetailView,
    PalletListView,
    PalletMovementListView,
    UnloadPalletView,
)

urlpatterns = [
    path("", PalletListView.as_view(), name="pallet-list"),
    path("load/", LoadPalletView.as_view(), name="pallet-load"),
    path("unload/", UnloadPalletView.as_view(), name="pallet-unload"),
    path("movements/", PalletMovementListView.as_view(), name="pallet-movements"),
    path("<uuid:id>/", PalletDetailView.as_view(), name="pallet-detail"),
]
