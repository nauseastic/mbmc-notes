from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import EmailVerificationToken, PasswordResetToken


class Command(BaseCommand):
    help = "Delete stale auth tokens: expired >30d ago or used >7d ago."

    def handle(self, *args, **opts):
        now = timezone.now()
        stale = Q(expires_at__lt=now - timedelta(days=30)) | Q(
            used_at__lt=now - timedelta(days=7))
        total = 0
        for model in (EmailVerificationToken, PasswordResetToken):
            deleted, _ = model.objects.filter(stale).delete()
            total += deleted
        self.stdout.write(self.style.SUCCESS(f"Deleted {total} stale tokens."))
