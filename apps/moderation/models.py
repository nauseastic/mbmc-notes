from django.conf import settings
from django.db import models


class ModeratorScope(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mod_scopes")
    folder = models.ForeignKey(
        "catalog.Folder", on_delete=models.CASCADE, related_name="mod_scopes")
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="granted_scopes")
    granted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "folder"], name="uniq_scope_user_folder"),
        ]
        indexes = [models.Index(fields=["user", "folder"])]

    def __str__(self):
        return f"{self.user} -> {self.folder}"


class ModerationLog(models.Model):
    ACTION_CHOICES = (("approve", "approve"), ("reject", "reject"))
    # SET_NULL + snapshot fields keep the audit trail alive after purge.
    submission = models.ForeignKey(
        "submissions.Submission", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="mod_logs")
    submission_ref = models.PositiveBigIntegerField(default=0)
    submission_title = models.CharField(max_length=255, blank=True, default="")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mod_logs")
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    reason = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.submission_ref} {self.action} by {self.reviewer}"
