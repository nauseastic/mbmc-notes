from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.submissions.models import Submission


class Command(BaseCommand):
    help = "Hard-delete rejected submissions past purge_at (with files). Idempotent."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=500)

    def handle(self, *args, **opts):
        qs = (Submission.objects.filter(status=Submission.STATUS_REJECTED,
                                        purge_at__lte=timezone.now())
              .order_by("id")[: opts["batch"]])
        ids = list(qs.values_list("id", flat=True))
        purged_files = 0
        for sub in Submission.objects.filter(id__in=ids).prefetch_related("files"):
            for sf in sub.files.all():
                try:
                    sf.file.delete(save=False)
                    purged_files += 1
                except Exception:
                    pass
        deleted, _ = Submission.objects.filter(id__in=ids).delete()
        self.stdout.write(self.style.SUCCESS(
            f"Purged {deleted} submissions, {purged_files} files."))
