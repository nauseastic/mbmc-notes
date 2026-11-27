from django.urls import path

from .views import (
    GrantFacultyScopesView,
    GrantScopesView,
    GrantSubjectScopesView,
    GrantVerifierView,
    ListScopesView,
    QueueStatsView,
    ResetVerifierPasswordView,
    RevokeScopesView,
    RevokeVerifierView,
)

urlpatterns = [
    path("admin/verifiers/grant", GrantVerifierView.as_view()),
    path("admin/verifiers/revoke", RevokeVerifierView.as_view()),
    path("admin/verifiers/reset-password", ResetVerifierPasswordView.as_view()),
    path("admin/scopes", ListScopesView.as_view()),
    path("admin/scopes/grant", GrantScopesView.as_view()),
    path("admin/scopes/grant-subject", GrantSubjectScopesView.as_view()),
    path("admin/scopes/grant-faculty", GrantFacultyScopesView.as_view()),
    path("admin/scopes/revoke", RevokeScopesView.as_view()),
    path("admin/queue-stats", QueueStatsView.as_view()),
]
