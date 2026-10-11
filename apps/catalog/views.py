from rest_framework import generics, viewsets

from core.permissions import IsAdminUserOnly, IsVerified

from .models import Faculty, Folder, Semester, Subject
from .serializers import (
    FacultySerializer,
    FolderSerializer,
    SemesterSerializer,
    SubjectSerializer,
)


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


class AdminFacultyViewSet(viewsets.ModelViewSet):
    queryset = Faculty.objects.order_by("name")
    serializer_class = FacultySerializer
    permission_classes = [IsAdminUserOnly]


class AdminSemesterViewSet(viewsets.ModelViewSet):
    queryset = Semester.objects.order_by("faculty_id", "number")
    serializer_class = SemesterSerializer
    permission_classes = [IsAdminUserOnly]


class AdminSubjectViewSet(viewsets.ModelViewSet):
    queryset = Subject.objects.order_by("code")
    serializer_class = SubjectSerializer
    permission_classes = [IsAdminUserOnly]
