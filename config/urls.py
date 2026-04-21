from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("api/aggregation/", include("apps.aggregation.urls")),
    path("api/processing/", include("apps.processing.urls")),
    path("api/service/", include("apps.service_center.urls")),
    path("api/operations/", include("apps.operations.urls")),
]
