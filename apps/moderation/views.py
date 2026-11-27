from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.submissions.models import QueueCounter, Submission
from core.pagination import StandardPagination
from core.permissions import IsModeratorMode
from core.storage import move_file_to_pending, move_file_to_published

from .models import ModerationLog, ModeratorScope
from .serializers import QueueItemSerializer


def _scoped_pending(user, extra_filters=None):
    qs = (Submission.objects
          .filter(status=Submission.STATUS_PENDING, folder__in=(
              ModeratorScope.objects.filter(user=user).values("folder_id")))
          .select_related("folder__subject__semester__faculty", "uploader")
          .prefetch_related("files"))
    if extra_filters:
        qs = qs.filter(**extra_filters)
    return qs


class QueueView(generics.ListAPIView):
    permission_classes = [IsModeratorMode]
    serializer_class = QueueItemSerializer
    pagination_class = StandardPagination

    def get_queryset(self):
        qp = self.request.query_params
        filters = {}
        if qp.get("folder_id"):
            filters["folder_id"] = qp["folder_id"]
        if qp.get("subject_id"):
            filters["folder__subject_id"] = qp["subject_id"]
        qs = _scoped_pending(self.request.user, filters)
        search = (qp.get("search") or "").strip()
        if search:
            qs = qs.filter(title__icontains=search)
        ordering = qp.get("ordering", "created_at")
        if ordering not in ("created_at", "-created_at"):
            ordering = "created_at"
        return qs.order_by(ordering)


class SubmissionDetailView(APIView):
    permission_classes = [IsModeratorMode]

    def get(self, request, pk):
        # 404 for wrong id, decided status, or no scope — no existence leak.
        sub = _scoped_pending(request.user).filter(id=pk).first()
        if sub is None:
            return Response({"detail": "Not found."}, status=404)
        return Response(QueueItemSerializer(sub).data)


def _notify_uploader(sub, action, reason=None):
    try:
        if action == "approve":
            subject = f"[MBMCnotes] Submission approved: {sub.title}"
            body = (f'Your submission "{sub.title}" in {sub.folder} was approved '
                    f"and is now visible in that folder.")
        else:
            subject = f"[MBMCnotes] Submission rejected: {sub.title}"
            body = (f'Your submission "{sub.title}" in {sub.folder} was rejected.\n'
                    f"Reason: {reason}\n"
                    f"It will be removed from the system 3 days after rejection.")
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL,
                  [sub.uploader.email], fail_silently=True)
    except Exception:
        pass


def _decide(user, pk, action, reason=None):
    moved = []
    try:
        with transaction.atomic():
            sub = (Submission.objects
                   .select_for_update()
                   .select_related("folder", "uploader")
                   .prefetch_related("files")
                   .filter(id=pk, status=Submission.STATUS_PENDING,
                           folder__in=ModeratorScope.objects.filter(
                               user=user).values("folder_id"))
                   .first())
            if sub is None:
                return None, None
            total = sum(f.size or 0 for f in sub.files.all())
            now = timezone.now()
            if action == "approve":
                for sf in sub.files.all():
                    old_rel = sf.file.name
                    new_rel = move_file_to_published(sf)
                    moved.append((old_rel, new_rel))
                sub.status = Submission.STATUS_APPROVED
                sub.reviewer = user
                sub.reviewed_at = now
                sub.reject_reason = None
                sub.save(update_fields=["status", "reviewer", "reviewed_at", "reject_reason"])
            else:
                sub.status = Submission.STATUS_REJECTED
                sub.reviewer = user
                sub.reviewed_at = now
                sub.reject_reason = reason
                sub.rejected_at = now
                sub.purge_at = now + timedelta(days=3)
                sub.save(update_fields=["status", "reviewer", "reviewed_at",
                                        "reject_reason", "rejected_at", "purge_at"])
            counter = QueueCounter.get_locked()
            counter.pending_bytes = max(0, counter.pending_bytes - total)
            counter.save(update_fields=["pending_bytes"])
            ModerationLog.objects.create(
                submission=sub, submission_ref=sub.id,
                submission_title=sub.title,
                reviewer=user, action=action, reason=reason)
    except Exception:
        # DB rolled back; undo filesystem moves so files stay in pending/.
        for _old, new_rel in moved:
            try:
                move_file_to_pending(new_rel)
            except Exception:
                pass
        raise
    _notify_uploader(sub, action, reason)
    return sub, total


class ApproveView(APIView):
    permission_classes = [IsModeratorMode]

    def post(self, request, pk):
        sub, _ = _decide(request.user, pk, "approve")
        if sub is None:
            return Response({"detail": "Not found."}, status=404)
        return Response({"id": sub.id, "status": sub.status})


class RejectView(APIView):
    permission_classes = [IsModeratorMode]

    def post(self, request, pk):
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            return Response({"code": "VALIDATION_ERROR",
                             "detail": "reason is required."}, status=400)
        sub, _ = _decide(request.user, pk, "reject", reason)
        if sub is None:
            return Response({"detail": "Not found."}, status=404)
        return Response({"id": sub.id, "status": sub.status})
