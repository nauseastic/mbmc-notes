from django.contrib import admin

from .models import QueueCounter, Submission, SubmissionFile


class SubmissionFileInline(admin.TabularInline):
    model = SubmissionFile
    extra = 0
    readonly_fields = ("original_name", "mime", "size", "created_at")


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ("title", "folder", "uploader", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("title", "uploader__email")
    inlines = [SubmissionFileInline]


@admin.register(QueueCounter)
class QueueCounterAdmin(admin.ModelAdmin):
    list_display = ("id", "pending_bytes", "updated_at")
