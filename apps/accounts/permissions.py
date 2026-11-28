
from rest_framework.permissions import BasePermission

from apps.accounts.models import User


def _has_role(request, *roles: str) -> bool:
    return bool(
        request.user
        and request.user.is_authenticated
        and request.user.role in roles
    )


class IsAdmin(BasePermission):
    message = "Only administrators can perform this action."

    def has_permission(self, request, view) -> bool:
        return _has_role(request, User.Role.ADMIN)


class IsTechnician(BasePermission):
    message = "Only technicians can perform this action."

    def has_permission(self, request, view) -> bool:
        return _has_role(request, User.Role.TECHNICIAN)


class IsAuditor(BasePermission):
    message = "Only auditors can perform this action."

    def has_permission(self, request, view) -> bool:
        return _has_role(request, User.Role.AUDITOR)


class IsAdminOrTechnician(BasePermission):
    message = "Only administrators or technicians can perform this action."

    def has_permission(self, request, view) -> bool:
        return _has_role(request, User.Role.ADMIN, User.Role.TECHNICIAN)
