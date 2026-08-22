import datetime
import hashlib
import json

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, throttle_classes
from rest_framework.response import Response

from . import clock, idempotency, insights, params, schedule
from .models import CheckIn, Habit
from .serializers import (
    CheckInSerializer,
    HabitInsightsSerializer,
    HabitSerializer,
    HabitStatsSerializer,
)
from .throttling import BulkRateThrottle

MAX_HISTORY_DAYS = 365
MAX_SYNC_OPERATIONS = 500
MAX_IMPORT_HABITS = 500
EXPORT_VERSION = 1


class HabitViewSet(viewsets.ModelViewSet):
    """CRUD for habits plus per-habit check-in, stats and insight actions."""

    serializer_class = HabitSerializer

    def get_queryset(self):
        qs = Habit.objects.prefetch_related("checkins")
        if not params.bool_param(self.request.query_params, "include_archived"):
            qs = qs.filter(archived=False)
        # Due-ness depends on each habit's own schedule and zone, so it cannot be
        # expressed as a filter. Only the list view narrows this way — a detail
        # lookup must still resolve a habit that simply isn't due today.
        if self.action == "list" and params.bool_param(
            self.request.query_params, "due_only"
        ):
            return [h for h in qs if h.is_due_today()]
        return qs

    @action(detail=True, methods=["get", "post"])
    def checkins(self, request, pk=None):
        habit = self.get_object()
        if request.method == "GET":
            serializer = CheckInSerializer(habit.checkins.all(), many=True)
            return Response(serializer.data)

        serializer = CheckInSerializer(data=request.data, context={"habit": habit})
        serializer.is_valid(raise_exception=True)
        date = serializer.validated_data["date"]
        # get_or_create absorbs the race two concurrent writes would otherwise
        # lose against the unique (habit, date) constraint.
        _, created = CheckIn.objects.get_or_create(
            habit=habit,
            date=date,
            defaults={"note": serializer.validated_data.get("note", "")},
        )
        if not created:
            return Response(
                {"detail": "Already checked in on that date."},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            CheckInSerializer(habit.checkins.get(date=date)).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def toggle(self, request, pk=None):
        """Toggle a check-in for a date, defaulting to the habit's local today."""
        habit = self.get_object()

        def run():
            date = params.date_param(request.data, "date") or habit.local_today()
            serializer = CheckInSerializer(
                data={"date": date.isoformat()}, context={"habit": habit}
            )
            serializer.is_valid(raise_exception=True)
            return _apply_toggle(habit, date, "toggle")

        return idempotency.replay_or_run(request, run)

    @action(detail=True, methods=["get"])
    def stats(self, request, pk=None):
        habit = self.get_object()
        days = params.int_param(request.query_params, "days", 91, 1, MAX_HISTORY_DAYS)
        today = habit.local_today()
        sched = habit.schedule
        checked = habit.checked_dates()
        streak = sched.current_streak(checked, today)

        history = []
        for offset in range(days - 1, -1, -1):
            day = today - datetime.timedelta(days=offset)
            history.append(
                {
                    "date": day.isoformat(),
                    "checked": day in checked,
                    # Lets the heatmap dim days the habit was never expected on,
                    # instead of showing them as failures.
                    "due": sched.is_due(day),
                }
            )

        serializer = HabitStatsSerializer(
            {
                "current_streak": streak.length,
                "longest_streak": sched.longest_streak(checked),
                "streak_unit": streak.unit,
                "streak_protected": streak.protected,
                "freezes_used": streak.freezes_used,
                "total_checkins": len(checked),
                "completion_rate_30d": sched.completion_rate(checked, today, 30),
                "schedule_label": sched.describe(),
                "timezone": habit.timezone,
                "today": today,
                "history": history,
            }
        )
        return Response(serializer.data)

    @action(detail=True, methods=["get"])
    def insights(self, request, pk=None):
        habit = self.get_object()
        window = params.int_param(request.query_params, "window", 30, 7, MAX_HISTORY_DAYS)
        payload = insights.for_habit(habit, window_days=window)
        return Response(HabitInsightsSerializer(payload).data)


def _apply_toggle(habit, date, action_name):
    """Apply check/uncheck/toggle for one date. Shared by the API and sync."""
    with transaction.atomic():
        if action_name == "uncheck":
            habit.checkins.filter(date=date).delete()
            return Response({"date": date.isoformat(), "checked": False})

        checkin, created = CheckIn.objects.get_or_create(habit=habit, date=date)
        if action_name == "check":
            # Idempotent by design: asking for a day that is already done is a
            # success, not a conflict — offline clients replay these constantly.
            return Response(
                {"date": date.isoformat(), "checked": True},
                status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
            )
        if not created:
            checkin.delete()
            return Response({"date": date.isoformat(), "checked": False})
        return Response(
            {"date": date.isoformat(), "checked": True}, status=status.HTTP_201_CREATED
        )


@api_view(["GET"])
def summary(request):
    """Dashboard summary: today's progress and 7-day completion per habit.

    Each habit reports its own local today, because two habits on one dashboard
    can legitimately be on different calendar days.
    """
    display_tz = request.query_params.get("tz") or "UTC"
    display_today = clock.today_in(display_tz)
    due_only = params.bool_param(request.query_params, "due_only")

    habits = Habit.objects.filter(archived=False).prefetch_related("checkins")
    items = []
    done_today = 0
    due_count = 0
    at_risk = 0

    for habit in habits:
        checked = habit.checked_dates()
        today = habit.local_today()
        sched = habit.schedule
        is_due = sched.is_due(today)
        if due_only and not is_due:
            continue
        checked_today = today in checked
        streak = sched.current_streak(checked, today)
        risk, reason = insights.assess_risk(habit, sched, checked, today, streak)

        done_today += checked_today
        due_count += is_due
        at_risk += risk

        week_start = today - datetime.timedelta(days=6)
        items.append(
            {
                "id": habit.id,
                "name": habit.name,
                "emoji": habit.emoji,
                "color": habit.color,
                "today": today.isoformat(),
                "timezone": habit.timezone,
                "checked_today": checked_today,
                "due_today": is_due,
                "current_streak": streak.length,
                "streak_unit": streak.unit,
                "streak_protected": streak.protected,
                "schedule_label": sched.describe(),
                "at_risk": risk,
                "risk_reason": reason,
                "week": [
                    {
                        "date": (day := week_start + datetime.timedelta(days=i)).isoformat(),
                        "checked": day in checked,
                        "due": sched.is_due(day),
                    }
                    for i in range(7)
                ],
            }
        )

    payload = {
        "date": display_today.isoformat(),
        "timezone": display_tz,
        "total_habits": len(items),
        "due_today": due_count,
        "done_today": done_today,
        "at_risk": at_risk,
        "habits": items,
    }
    return _conditional(request, payload)


def _conditional(request, payload):
    """Attach an ETag and honour If-None-Match.

    The work still happens; what this saves is re-sending an identical payload
    to a dashboard that polls. Deriving the tag from the response body keeps it
    correct by construction — no cache key to get subtly wrong.
    """
    body = json.dumps(payload, sort_keys=True, default=str)
    etag = '"%s"' % hashlib.sha256(body.encode("utf-8")).hexdigest()[:32]
    if request.headers.get("If-None-Match") == etag:
        response = Response(status=status.HTTP_304_NOT_MODIFIED)
    else:
        response = Response(payload)
    response["ETag"] = etag
    return response


@api_view(["GET"])
def insights_feed(request):
    """Dashboard-level insights: what is at risk, and who is trending where."""
    window = params.int_param(request.query_params, "window", 30, 7, MAX_HISTORY_DAYS)
    habits = Habit.objects.filter(archived=False).prefetch_related("checkins")
    rows = [insights.for_habit(h, window_days=window) for h in habits]

    rates = [r["completion_rate"] for r in rows]
    return Response(
        {
            "window_days": window,
            "habit_count": len(rows),
            "average_completion": round(sum(rates) / len(rates), 3) if rates else 0.0,
            "at_risk": [
                {"habit_id": r["habit_id"], "name": r["name"], "reason": r["risk_reason"]}
                for r in rows
                if r["at_risk"]
            ],
            "rising": [r["name"] for r in rows if r["trend"] == "rising"],
            "falling": [r["name"] for r in rows if r["trend"] == "falling"],
            "habits": HabitInsightsSerializer(rows, many=True).data,
        }
    )


@api_view(["DELETE"])
def checkin_detail(request, pk):
    checkin = get_object_or_404(CheckIn, pk=pk)
    checkin.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@throttle_classes([BulkRateThrottle])
def sync(request):
    """Apply a batch of check-in operations recorded while offline.

    Every operation reports its own outcome. One bad row in a batch of two
    hundred must not discard the other hundred and ninety-nine — the client
    has no way to tell which ones landed, and would have to replay the lot.
    """

    def run():
        operations = request.data.get("operations")
        if not isinstance(operations, list):
            return Response(
                {"detail": "Expected an 'operations' list."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(operations) > MAX_SYNC_OPERATIONS:
            return Response(
                {
                    "detail": f"At most {MAX_SYNC_OPERATIONS} operations per request; "
                    f"got {len(operations)}."
                },
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )

        habits = {h.id: h for h in Habit.objects.all()}
        results = []
        applied = 0
        for index, op in enumerate(operations):
            outcome = _apply_sync_operation(op, index, habits)
            results.append(outcome)
            applied += outcome["status"] == "ok"
        return Response(
            {"applied": applied, "failed": len(results) - applied, "results": results},
            status=status.HTTP_200_OK,
        )

    return idempotency.replay_or_run(request, run)



def _apply_sync_operation(op, index, habits):
    base = {"index": index}
    if not isinstance(op, dict):
        return {**base, "status": "error", "detail": "Operation must be an object."}

    base["habit"] = op.get("habit")
    habit = habits.get(op.get("habit"))
    if habit is None:
        return {**base, "status": "error", "detail": "Unknown habit."}

    action_name = op.get("action", "toggle")
    if action_name not in ("check", "uncheck", "toggle"):
        return {**base, "status": "error", "detail": f"Unknown action {action_name!r}."}

    raw_date = op.get("date")
    if raw_date in (None, ""):
        date = habit.local_today()
    else:
        try:
            date = datetime.date.fromisoformat(str(raw_date))
        except ValueError:
            return {
                **base,
                "status": "error",
                "detail": f"Expected a YYYY-MM-DD date, got {raw_date!r}.",
            }

    today = habit.local_today()
    if date > today:
        return {**base, "status": "error", "detail": f"{date} is in the future."}
    if date < habit.earliest_allowed_checkin(today):
        return {**base, "status": "error", "detail": f"{date} is too far in the past."}

    response = _apply_toggle(habit, date, action_name)
    return {**base, "status": "ok", "date": date.isoformat(), **response.data}


@api_view(["GET"])
def export_data(request):
    """Full, self-describing snapshot — the user's data is theirs to take.

    Ordered by name rather than by the model's display order so that two
    exports of the same data are byte-identical, which is what makes a backup
    diffable and a round-trip testable.
    """
    habits = Habit.objects.prefetch_related("checkins").order_by("name", "id")
    return Response(
        {
            "version": EXPORT_VERSION,
            "exported_at": clock.now().isoformat(),
            "habits": [
                {
                    "name": h.name,
                    "description": h.description,
                    "emoji": h.emoji,
                    "color": h.color,
                    "archived": h.archived,
                    "timezone": h.timezone,
                    "schedule_type": h.schedule_type,
                    "weekdays": schedule.mask_to_weekdays(h.weekday_mask),
                    "interval_days": h.interval_days,
                    "weekly_target": h.weekly_target,
                    "freeze_budget": h.freeze_budget,
                    "start_date": h.start_date.isoformat() if h.start_date else None,
                    "checkins": [
                        {"date": c.date.isoformat(), "note": c.note}
                        for c in sorted(h.checkins.all(), key=lambda c: c.date)
                    ],
                }
                for h in habits
            ],
        }
    )


@api_view(["POST"])
@throttle_classes([BulkRateThrottle])
def import_data(request):
    """Restore an export. ``merge`` adds to what is there; ``replace`` wipes first.

    Habits are matched by name on merge, and check-ins are deduplicated, so
    importing the same file twice leaves the same data as importing it once.
    """
    payload = request.data
    if not isinstance(payload, dict):
        return Response(
            {"detail": "Expected an object."}, status=status.HTTP_400_BAD_REQUEST
        )
    version = payload.get("version", EXPORT_VERSION)
    if version != EXPORT_VERSION:
        return Response(
            {"detail": f"Unsupported export version {version!r}."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    raw_habits = payload.get("habits")
    if not isinstance(raw_habits, list):
        return Response(
            {"detail": "Expected a 'habits' list."}, status=status.HTTP_400_BAD_REQUEST
        )
    if len(raw_habits) > MAX_IMPORT_HABITS:
        return Response(
            {"detail": f"At most {MAX_IMPORT_HABITS} habits per import."},
            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )

    mode = payload.get("mode", "merge")
    if mode not in ("merge", "replace"):
        return Response(
            {"detail": "mode must be 'merge' or 'replace'."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    created_habits = updated_habits = created_checkins = 0
    errors = []
    with transaction.atomic():
        if mode == "replace":
            Habit.objects.all().delete()

        for index, row in enumerate(raw_habits):
            if not isinstance(row, dict) or not str(row.get("name", "")).strip():
                errors.append({"index": index, "detail": "Habit needs a name."})
                continue
            serializer = HabitSerializer(
                data={
                    k: v
                    for k, v in row.items()
                    if k not in ("checkins",) and v is not None
                }
            )
            if not serializer.is_valid():
                errors.append({"index": index, "detail": serializer.errors})
                continue

            name = serializer.validated_data["name"]
            habit = None if mode == "replace" else Habit.objects.filter(name=name).first()
            if habit is None:
                habit = serializer.save()
                created_habits += 1
            else:
                habit = serializer.update(habit, serializer.validated_data)
                updated_habits += 1

            existing = habit.checked_dates()
            fresh = []
            for entry in row.get("checkins") or []:
                try:
                    date = datetime.date.fromisoformat(str(entry.get("date")))
                except (ValueError, AttributeError):
                    continue
                if date in existing:
                    continue
                existing.add(date)
                fresh.append(
                    CheckIn(habit=habit, date=date, note=str(entry.get("note", ""))[:280])
                )
            CheckIn.objects.bulk_create(fresh)
            created_checkins += len(fresh)

    return Response(
        {
            "mode": mode,
            "habits_created": created_habits,
            "habits_updated": updated_habits,
            "checkins_created": created_checkins,
            "errors": errors,
        }
    )

