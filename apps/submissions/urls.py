from django.urls import path

from .views import FolderItemsView, MySubmissionDetailView, MySubmissionsView, SubmitView

urlpatterns = [
    path("folders/<int:folder_id>/submissions", SubmitView.as_view()),
    path("folders/<int:folder_id>/items", FolderItemsView.as_view()),
    path("me/submissions", MySubmissionsView.as_view()),
    path("me/submissions/<int:pk>", MySubmissionDetailView.as_view()),
]
