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


def is_moderator_mode(request):
    """True when the caller is a verifier presenting a moderator-mode JWT."""
    user = request.user
    if not (user and user.is_authenticated
            and getattr(user, "is_verifier", False)):
        return False
    token = request.auth
    mode = None
    if token is not None:
        try:
            mode = token.get("mode")
        except Exception:
            try:
                mode = token.payload.get("mode")
            except Exception:
                mode = None
    return mode == "moderator"


class IsModeratorMode(BasePermission):
    message = "Moderator mode required."

    def has_permission(self, request, view):
        return is_moderator_mode(request)
