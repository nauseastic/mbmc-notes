from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status, throttling
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Folder
from apps.moderation.models import ModeratorScope
from core.pagination import StandardPagination
from core.permissions import IsVerified, is_moderator_mode
from core.storage import (
    QUEUE_FULL_MESSAGE,
    QUEUE_LIMIT_BYTES,
    FileValidationError,
    validate_file,
    validate_submission_files,
)

from .models import QueueCounter, Submission, SubmissionFile
from .serializers import SubmissionSerializer


def _clean_uploads(uploaded_files):
    """Validate content (no DB writes). Returns list of dicts + total bytes."""
    cleaned = []
    errors = []
    for f in uploaded_files:
        name = f.name or "unnamed"
        size = f.size or 0
        try:
            header = f.read(12) or b""
        except Exception:
            header = b""
        try:
            f.seek(0)
        except Exception:
            pass
        try:
            validate_file(name, getattr(f, "content_type", ""), size, header)
            cleaned.append({"file": f, "name": name, "size": size})
        except FileValidationError as e:
            errors.append(e.message)
    return cleaned, errors


class SubmitView(APIView):
    permission_classes = [IsVerified]
    throttle_classes = [throttling.ScopedRateThrottle]
    throttle_scope = "submit"

    def post(self, request, folder_id):
        folder = get_object_or_404(Folder, id=folder_id)
        title = (request.data.get("title") or "").strip()
        if not title:
            return Response({"code": "VALIDATION_ERROR", "detail": "title is required."},
                            status=422)
        if len(title) > 255:
            return Response({"code": "VALIDATION_ERROR", "detail": "title too long."},
                            status=422)
        description = request.data.get("description") or ""
        uploaded = request.FILES.getlist("files")
        cleaned, errors = _clean_uploads(uploaded)
        if errors:
            return Response({"code": "VALIDATION_ERROR", "errors": errors}, status=422)
        try:
            total = validate_submission_files(cleaned)
        except FileValidationError as e:
            return Response({"code": "VALIDATION_ERROR", "detail": e.message}, status=422)

        with transaction.atomic():
            counter = QueueCounter.get_locked()
            if counter.pending_bytes + total > QUEUE_LIMIT_BYTES:
                return Response(
                    {"code": "QUEUE_FULL", "detail": QUEUE_FULL_MESSAGE}, status=503)
            sub = Submission.objects.create(
                folder=folder, uploader=request.user,
                title=title, description=description, status=Submission.STATUS_PENDING)
            for c in cleaned:
                sf = SubmissionFile(
                    submission=sub, original_name=c["name"][:255],
                    mime=(c["file"].content_type or "").split(";")[0].strip().lower() or "application/octet-stream",
                    size=c["size"])
                # upload_to uses submission_id for the pending/ path
                sf.file.save(c["file"].name, c["file"], save=True)
            counter.pending_bytes += total
            counter.save(update_fields=["pending_bytes"])

        sub = Submission.objects.prefetch_related("files").get(id=sub.id)
        return Response(SubmissionSerializer(sub).data, status=201)


class FolderItemsView(generics.ListAPIView):
    """Published view: approved submissions only."""
    permission_classes = [IsVerified]
    serializer_class = SubmissionSerializer
    pagination_class = StandardPagination

    def get_queryset(self):
        folder = get_object_or_404(Folder, id=self.kwargs["folder_id"])
        return (Submission.objects.filter(folder=folder, status=Submission.STATUS_APPROVED)
                .select_related("uploader").prefetch_related("files").order_by("-created_at"))


class MySubmissionsView(generics.ListAPIView):
    permission_classes = [IsVerified]
    serializer_class = SubmissionSerializer
    pagination_class = StandardPagination

    def get_queryset(self):
        return (Submission.objects.filter(uploader=self.request.user)
                .select_related("uploader").prefetch_related("files").order_by("-created_at"))


class MySubmissionDetailView(APIView):
    permission_classes = [IsVerified]

    def get(self, request, pk):
        sub = get_object_or_404(
            Submission.objects.prefetch_related("files"), id=pk, uploader=request.user)
        return Response(SubmissionSerializer(sub).data)


def queue_full_response():
    return Response(
        {"code": "QUEUE_FULL", "detail": QUEUE_FULL_MESSAGE},
        status=status.HTTP_503_SERVICE_UNAVAILABLE)


class FileDownloadView(APIView):
    """Stream a file after permission check. 404 for hidden/foreign files."""
    permission_classes = [IsVerified]
    throttle_classes = [throttling.ScopedRateThrottle]
    throttle_scope = "download"

    def get(self, request, file_id):
        sf = get_object_or_404(
            SubmissionFile.objects.select_related(
                "submission__folder", "submission__uploader"), id=file_id)
        sub = sf.submission
        user = request.user
        allowed = (
            sub.status == Submission.STATUS_APPROVED
            or sub.uploader_id == user.id
            or (sub.status in (Submission.STATUS_PENDING, Submission.STATUS_REJECTED)
                and is_moderator_mode(request)
                and ModeratorScope.objects.filter(
                    user=user, folder=sub.folder).exists())
        )
        if not allowed:
            return Response({"detail": "Not found."}, status=404)
        try:
            handle = sf.file.open("rb")
        except Exception:
            return Response({"detail": "Not found."}, status=404)
        return FileResponse(handle, content_type=sf.mime or "application/octet-stream",
                            as_attachment=True, filename=sf.original_name)
