from rest_framework.permissions import BasePermission


class IsVerified(BasePermission):
    message = "Email not verified."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "is_verified", False))


class IsAdminUserOnly(BasePermission):
    message = "Admin only."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))
