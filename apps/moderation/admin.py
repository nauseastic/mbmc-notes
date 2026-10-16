from django.contrib import admin

from .models import ModerationLog, ModeratorScope


@admin.register(ModeratorScope)
class ModeratorScopeAdmin(admin.ModelAdmin):
    list_display = ("user", "folder", "granted_by", "granted_at")
    search_fields = ("user__email",)


@admin.register(ModerationLog)
class ModerationLogAdmin(admin.ModelAdmin):
    list_display = ("submission", "reviewer", "action", "created_at")
    list_filter = ("action",)

    def has_delete_permission(self, request, obj=None):
        return False
