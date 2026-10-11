from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AdminFacultyViewSet,
    AdminSemesterViewSet,
    AdminSubjectViewSet,
    FacultyListView,
    FolderListView,
    SemesterListView,
    SubjectListView,
)

router = DefaultRouter()
router.register("admin/faculties", AdminFacultyViewSet, basename="admin-faculties")
router.register("admin/semesters", AdminSemesterViewSet, basename="admin-semesters")
router.register("admin/subjects", AdminSubjectViewSet, basename="admin-subjects")

urlpatterns = [
    path("faculties", FacultyListView.as_view()),
    path("faculties/<int:faculty_id>/semesters", SemesterListView.as_view()),
    path("semesters/<int:semester_id>/subjects", SubjectListView.as_view()),
    path("subjects/<int:subject_id>/folders", FolderListView.as_view()),
    path("", include(router.urls)),
]
