from rest_framework import generics, viewsets
from rest_framework.response import Response

from apps.submissions.models import Submission
from core.permissions import IsAdminUserOnly, IsVerified

from .models import Faculty, Folder, Semester, Subject
from .serializers import (
    FacultySerializer,
    FolderSerializer,
    SemesterSerializer,
    SubjectSerializer,
)


class GuardedCascadeDeleteMixin:
    """Refuse deletes that would destroy pending/approved content (and their
    files) unless the caller confirms with ?force=true."""

    submission_filter_field = None

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        force = request.query_params.get("force") in ("1", "true", "yes")
        if not force and self.submission_filter_field:
            qs = Submission.objects.filter(
                status__in=[Submission.STATUS_PENDING, Submission.STATUS_APPROVED],
                **{self.submission_filter_field: obj})
            count = qs.count()
            if count:
                return Response(
                    {"code": "HAS_CONTENT",
                     "detail": (f"{count} submission(s) would be destroyed. "
                                "Pass ?force=true to confirm.")},
                    status=409)
        return super().destroy(request, *args, **kwargs)


class FacultyListView(generics.ListAPIView):
    queryset = Faculty.objects.order_by("name")
    serializer_class = FacultySerializer
    permission_classes = [IsVerified]


class SemesterListView(generics.ListAPIView):
    serializer_class = SemesterSerializer
    permission_classes = [IsVerified]

    def get_queryset(self):
        return Semester.objects.filter(
            faculty_id=self.kwargs["faculty_id"]).order_by("number")


class SubjectListView(generics.ListAPIView):
    serializer_class = SubjectSerializer
    permission_classes = [IsVerified]

    def get_queryset(self):
        return Subject.objects.filter(
            semester_id=self.kwargs["semester_id"]).order_by("code")


class FolderListView(generics.ListAPIView):
    serializer_class = FolderSerializer
    permission_classes = [IsVerified]

    def get_queryset(self):
        return Folder.objects.filter(
            subject_id=self.kwargs["subject_id"]).order_by("type")


class AdminFacultyViewSet(GuardedCascadeDeleteMixin, viewsets.ModelViewSet):
    queryset = Faculty.objects.order_by("name")
    serializer_class = FacultySerializer
    permission_classes = [IsAdminUserOnly]
    submission_filter_field = "folder__subject__semester__faculty"


class AdminSemesterViewSet(GuardedCascadeDeleteMixin, viewsets.ModelViewSet):
    queryset = Semester.objects.order_by("faculty_id", "number")
    serializer_class = SemesterSerializer
    permission_classes = [IsAdminUserOnly]
    submission_filter_field = "folder__subject__semester"


class AdminSubjectViewSet(GuardedCascadeDeleteMixin, viewsets.ModelViewSet):
    queryset = Subject.objects.order_by("code")
    serializer_class = SubjectSerializer
    permission_classes = [IsAdminUserOnly]
    submission_filter_field = "folder__subject"
