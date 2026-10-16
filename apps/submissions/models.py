from django.conf import settings
from django.db import models

from core.storage import pending_upload_to


class Submission(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = (
        (STATUS_PENDING, "pending"),
        (STATUS_APPROVED, "approved"),
        (STATUS_REJECTED, "rejected"),
    )

    folder = models.ForeignKey(
        "catalog.Folder", on_delete=models.CASCADE, related_name="submissions")
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="submissions")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    reject_reason = models.TextField(null=True, blank=True)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="reviewed_submissions")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    purge_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["folder", "status", "created_at"]),
            models.Index(fields=["uploader", "status"]),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} [{self.status}]"


class SubmissionFile(models.Model):
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to=pending_upload_to)
    original_name = models.CharField(max_length=255)
    mime = models.CharField(max_length=128)
    size = models.BigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.original_name} ({self.size}b)"


class QueueCounter(models.Model):
    pending_bytes = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get_locked(cls):
        """Must be called inside transaction.atomic(). Creates row id=1 if missing."""
        try:
            return cls.objects.select_for_update().get(id=1)
        except cls.DoesNotExist:
            return cls.objects.create(id=1, pending_bytes=0)
