from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import EmailVerificationToken, PasswordResetToken, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("email",)
    list_display = ("email", "is_verified", "is_verifier", "is_staff", "faculty")
    list_filter = ("is_verified", "is_verifier", "is_staff")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Flags", {"fields": ("is_verified", "is_verifier", "is_active", "is_staff", "is_superuser")}),
        ("Relations", {"fields": ("faculty", "groups", "user_permissions")}),
    )
    add_fieldsets = (
        (None, {"fields": ("email", "password1", "password2", "is_verified", "is_verifier")}),
    )
    search_fields = ("email",)


@admin.register(EmailVerificationToken)
class VerifyTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "expires_at", "used_at", "created_at")
    search_fields = ("user__email",)


@admin.register(PasswordResetToken)
class ResetTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "expires_at", "used_at", "created_at")
    search_fields = ("user__email",)
