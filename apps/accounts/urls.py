from django.urls import path

from .views import (
    ForgotPasswordView,
    LoginView,
    MeView,
    ModeView,
    RefreshView,
    RegisterView,
    ResendVerificationView,
    ResetPasswordView,
    VerifyEmailView,
)

urlpatterns = [
    path("register", RegisterView.as_view()),
    path("verify-email", VerifyEmailView.as_view()),
    path("resend-verification", ResendVerificationView.as_view()),
    path("login", LoginView.as_view()),
    path("refresh", RefreshView.as_view()),
    path("forgot-password", ForgotPasswordView.as_view()),
    path("reset-password", ResetPasswordView.as_view()),
    path("me", MeView.as_view()),
    path("me/mode", ModeView.as_view()),
]
