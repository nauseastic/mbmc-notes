from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication


class TokenVersionAuthentication(JWTAuthentication):
    """Reject JWTs issued before the user's last password change.

    Every token carries a `tv` (token_version) claim; resetting a password
    bumps User.token_version so all older tokens stop authenticating.
    """

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            user, token = result
            try:
                token_tv = int(token.get("tv", 0))
            except (TypeError, ValueError):
                token_tv = -1
            if token_tv != int(getattr(user, "token_version", 0)):
                raise AuthenticationFailed("Token is no longer valid.")
        return result
