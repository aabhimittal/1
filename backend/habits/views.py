import datetime

from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.response import Response

from .models import CheckIn, Habit
from .serializers import CheckInSerializer, HabitSerializer, HabitStatsSerializer


class HabitViewSet(viewsets.ModelViewSet):
    """CRUD for habits plus per-habit check-in and stats actions."""

    serializer_class = HabitSerializer

    def get_queryset(self):
        qs = Habit.objects.prefetch_related("checkins")
        if self.request.query_params.get("include_archived") != "1":
            qs = qs.filter(archived=False)
        return qs

    @action(detail=True, methods=["get", "post"])
    def checkins(self, request, pk=None):
        habit = self.get_object()
        if request.method == "GET":
            serializer = CheckInSerializer(habit.checkins.all(), many=True)
            return Response(serializer.data)
        serializer = CheckInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if habit.checkins.filter(date=serializer.validated_data["date"]).exists():
            return Response(
                {"detail": "Already checked in on that date."},
                status=status.HTTP_409_CONFLICT,
            )
        serializer.save(habit=habit)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def toggle(self, request, pk=None):
        """Toggle a check-in for a date (defaults to today)."""
        habit = self.get_object()
        raw = request.data.get("date")
        if raw:
            try:
                date = datetime.date.fromisoformat(raw)
            except ValueError:
                return Response(
                    {"detail": "Invalid date; expected YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            date = datetime.date.today()
        if date > datetime.date.today():
            return Response(
                {"detail": "Cannot check in for a future date."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        existing = habit.checkins.filter(date=date).first()
        if existing:
            existing.delete()
            return Response({"date": date.isoformat(), "checked": False})
        CheckIn.objects.create(habit=habit, date=date)
        return Response(
            {"date": date.isoformat(), "checked": True}, status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=["get"])
    def stats(self, request, pk=None):
        habit = self.get_object()
        today = datetime.date.today()
        days = min(int(request.query_params.get("days", 91)), 365)
        checked = habit.checked_dates()
        history = []
        for offset in range(days - 1, -1, -1):
            day = today - datetime.timedelta(days=offset)
            history.append({"date": day.isoformat(), "checked": day in checked})
        serializer = HabitStatsSerializer(
            {
                "current_streak": habit.current_streak(),
                "longest_streak": habit.longest_streak(),
                "total_checkins": len(checked),
                "completion_rate_30d": habit.completion_rate(30),
                "history": history,
            }
        )
        return Response(serializer.data)


@api_view(["GET"])
def summary(request):
    """Dashboard summary: today's progress and 7-day completion per habit."""
    today = datetime.date.today()
    week_start = today - datetime.timedelta(days=6)
    habits = Habit.objects.filter(archived=False).prefetch_related("checkins")
    items = []
    done_today = 0
    for habit in habits:
        checked = habit.checked_dates()
        checked_today = today in checked
        done_today += checked_today
        week = [
            {
                "date": (week_start + datetime.timedelta(days=i)).isoformat(),
                "checked": (week_start + datetime.timedelta(days=i)) in checked,
            }
            for i in range(7)
        ]
        items.append(
            {
                "id": habit.id,
                "name": habit.name,
                "emoji": habit.emoji,
                "color": habit.color,
                "checked_today": checked_today,
                "current_streak": habit.current_streak(today),
                "week": week,
            }
        )
    return Response(
        {
            "date": today.isoformat(),
            "total_habits": len(items),
            "done_today": done_today,
            "habits": items,
        }
    )


@api_view(["DELETE"])
def checkin_detail(request, pk):
    checkin = get_object_or_404(CheckIn, pk=pk)
    checkin.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)
