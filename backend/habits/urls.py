from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("habits", views.HabitViewSet, basename="habit")

urlpatterns = [
    path("summary/", views.summary, name="summary"),
    path("insights/", views.insights_feed, name="insights-feed"),
    path("sync/", views.sync, name="sync"),
    path("export/", views.export_data, name="export"),
    path("import/", views.import_data, name="import"),
    path("checkins/<int:pk>/", views.checkin_detail, name="checkin-detail"),
    path("", include(router.urls)),
]
