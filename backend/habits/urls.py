from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("habits", views.HabitViewSet, basename="habit")

urlpatterns = [
    path("summary/", views.summary, name="summary"),
    path("checkins/<int:pk>/", views.checkin_detail, name="checkin-detail"),
    path("", include(router.urls)),
]
