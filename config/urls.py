from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/", include("apps.catalog.urls")),
    path("api/", include("apps.submissions.urls")),
    path("api/", include("apps.moderation.urls")),
    path("api/", include("apps.adminops.urls")),
]
