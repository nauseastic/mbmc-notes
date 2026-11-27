from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone
from rest_framework import status, throttling
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .models import EmailVerificationToken, PasswordResetToken, User
from .serializers import (
    ForgotPasswordSerializer,
    LoginSerializer,
    MeSerializer,
    RegisterSerializer,
    ResetPasswordSerializer,
    VerifyEmailSerializer,
)


def _tokens_for(user, mode="normal"):
    refresh = RefreshToken.for_user(user)
    refresh["mode"] = mode
    refresh["is_verifier"] = user.is_verifier
    refresh["tv"] = user.token_version
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


def _send_verify_email(user, token):
    send_mail(
        "Verify your MBMCnotes email",
        f"Your verification token: {token}\nValidate at POST /api/auth/verify-email",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )


def _send_reset_email(user, token):
    send_mail(
        "Reset your MBMCnotes password",
        f"Your reset token: {token}\nValidate at POST /api/auth/reset-password",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        from apps.catalog.models import Faculty

        faculty = None
        if s.validated_data.get("faculty_id"):
            faculty = Faculty.objects.filter(id=s.validated_data["faculty_id"]).first()
            if faculty is None:
                return Response({"faculty_id": "Invalid faculty."}, status=400)
        user = User.objects.create_user(
            email=s.validated_data["email"],
            password=s.validated_data["password"],
            faculty=faculty,
        )
        token = EmailVerificationToken.create_for(user)
        _send_verify_email(user, token.token)
        return Response({"id": user.id, "email": user.email}, status=201)


class VerifyEmailView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [throttling.ScopedRateThrottle]
    throttle_scope = "verify"

    def post(self, request):
        s = VerifyEmailSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            tok = EmailVerificationToken.objects.select_related("user").get(
                token=s.validated_data["token"])
        except EmailVerificationToken.DoesNotExist:
            return Response({"detail": "Invalid token."}, status=400)
        if not tok.is_valid():
            return Response({"detail": "Expired or used token."}, status=400)
        tok.used_at = timezone.now()
        tok.save(update_fields=["used_at"])
        tok.user.is_verified = True
        tok.user.save(update_fields=["is_verified"])
        return Response({"detail": "Email verified."})


class ResendVerificationView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [throttling.ScopedRateThrottle]
    throttle_scope = "verify"

    def post(self, request):
        email = request.data.get("email", "")
        user = User.objects.filter(email__iexact=email).first()
        if user and not user.is_verified:
            token = EmailVerificationToken.create_for(user)
            _send_verify_email(user, token.token)
        return Response({"detail": "If the account exists and is unverified, an email was sent."})


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [throttling.ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(_tokens_for(s.validated_data["user"], mode="normal"))


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [throttling.ScopedRateThrottle]
    throttle_scope = "reset"

    def post(self, request):
        s = ForgotPasswordSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=s.validated_data["email"]).first()
        if user is not None and user.is_verifier:
            return Response(
                {"code": "CONTACT_ADMIN",
                 "detail": "Verifier password resets are manual. Contact admin."},
                status=403)
        if user is not None and not user.is_verifier:
            token = PasswordResetToken.create_for(user)
            _send_reset_email(user, token.token)
        return Response({"detail": "If the account exists, a reset email was sent."})


class ResetPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [throttling.ScopedRateThrottle]
    throttle_scope = "reset"

    def post(self, request):
        s = ResetPasswordSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            tok = PasswordResetToken.objects.select_related("user").get(
                token=s.validated_data["token"])
        except PasswordResetToken.DoesNotExist:
            return Response({"detail": "Invalid token."}, status=400)
        if tok.user.is_verifier:
            return Response(
                {"code": "CONTACT_ADMIN",
                 "detail": "Verifier password resets are manual. Contact admin."},
                status=403)
        if not tok.is_valid():
            return Response({"detail": "Expired or used token."}, status=400)
        tok.used_at = timezone.now()
        tok.save(update_fields=["used_at"])
        tok.user.set_password(s.validated_data["new_password"])
        tok.user.token_version += 1  # invalidate all previously issued JWTs
        tok.user.save(update_fields=["password", "token_version"])
        return Response({"detail": "Password reset."})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(MeSerializer(request.user).data)

    def patch(self, request):
        from apps.catalog.models import Faculty

        if "faculty_id" in request.data or "faculty" in request.data:
            fid = request.data.get("faculty_id", request.data.get("faculty"))
            if fid in (None, ""):
                request.user.faculty = None
            else:
                faculty = Faculty.objects.filter(id=fid).first()
                if faculty is None:
                    return Response({"faculty": "Invalid faculty."}, status=400)
                request.user.faculty = faculty
            request.user.save(update_fields=["faculty"])
        return Response(MeSerializer(request.user).data)


class ModeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        mode = request.data.get("mode")
        if mode not in ("normal", "moderator"):
            return Response({"detail": "mode must be normal|moderator."}, status=400)
        if mode == "moderator" and not request.user.is_verifier:
            return Response({"detail": "Not a verifier."}, status=403)
        return Response(_tokens_for(request.user, mode=mode))


class RefreshView(TokenRefreshView):
    pass
