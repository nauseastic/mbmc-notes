from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Folder
from core.permissions import IsVerified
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


class FolderItemsView(APIView):
    """Published view: approved submissions only."""
    permission_classes = [IsVerified]

    def get(self, request, folder_id):
        folder = get_object_or_404(Folder, id=folder_id)
        qs = (Submission.objects.filter(folder=folder, status=Submission.STATUS_APPROVED)
              .select_related("uploader").prefetch_related("files").order_by("-created_at"))
        return Response(SubmissionSerializer(qs, many=True).data)


class MySubmissionsView(APIView):
    permission_classes = [IsVerified]

    def get(self, request):
        qs = (Submission.objects.filter(uploader=request.user)
              .prefetch_related("files").order_by("-created_at"))
        return Response(SubmissionSerializer(qs, many=True).data)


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
