from django.urls import path

from apps.accounts.views import (
    LoginView,
    CurrentUserView,
    UserListCreateView,
    UserDetailView,
)
from rest_framework_simplejwt.views import TokenRefreshView



urlpatterns = [
    path("login/", LoginView.as_view(), name="login"),
    path("refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("me/", CurrentUserView.as_view(), name="current_user"),
    path("users/", UserListCreateView.as_view(), name="user-list-create"),
    path("users/<uuid:pk>/", UserDetailView.as_view(), name="user-detail"),
]