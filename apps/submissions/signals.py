from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import SubmissionFile


@receiver(post_delete, sender=SubmissionFile)
def delete_file_on_disk(sender, instance, **kwargs):
    """Safety net: remove bytes from storage whenever a SubmissionFile row
    disappears (purge, cascaded deletes, manual admin deletion)."""
    if not instance.file:
        return
    try:
        instance.file.delete(save=False)
    except Exception:
        pass
