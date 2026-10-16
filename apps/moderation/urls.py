from django.urls import path

from .views import ApproveView, QueueView, RejectView, SubmissionDetailView

urlpatterns = [
    path("moderation/queue", QueueView.as_view()),
    path("moderation/submissions/<int:pk>", SubmissionDetailView.as_view()),
    path("moderation/submissions/<int:pk>/approve", ApproveView.as_view()),
    path("moderation/submissions/<int:pk>/reject", RejectView.as_view()),
]
