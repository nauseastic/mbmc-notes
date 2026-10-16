from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.submissions.models import QueueCounter, Submission
from core.permissions import IsModeratorMode
from core.storage import move_file_to_published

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


class QueueView(APIView):
    permission_classes = [IsModeratorMode]

    def get(self, request):
        filters = {}
        if request.query_params.get("folder_id"):
            filters["folder_id"] = request.query_params["folder_id"]
        if request.query_params.get("subject_id"):
            filters["folder__subject_id"] = request.query_params["subject_id"]
        search = (request.query_params.get("search") or "").strip()
        qs = _scoped_pending(request.user, filters).order_by("created_at")
        if search:
            qs = qs.filter(title__icontains=search)
        ordering = request.query_params.get("ordering", "created_at")
        if ordering in ("created_at", "-created_at"):
            qs = qs.order_by(ordering)
        return Response(QueueItemSerializer(qs, many=True).data)


class SubmissionDetailView(APIView):
    permission_classes = [IsModeratorMode]

    def get(self, request, pk):
        # 404 for wrong id, decided status, or no scope — no existence leak.
        sub = _scoped_pending(request.user).filter(id=pk).first()
        if sub is None:
            return Response({"detail": "Not found."}, status=404)
        return Response(QueueItemSerializer(sub).data)


def _decide(user, pk, action, reason=None):
    with transaction.atomic():
        sub = (Submission.objects
               .select_for_update()
               .select_related("folder")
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
                move_file_to_published(sf)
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
            submission=sub, reviewer=user, action=action, reason=reason)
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
