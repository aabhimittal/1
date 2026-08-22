import copy

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from . import schedule
from .models import CheckIn, Habit


class CheckInSerializer(serializers.ModelSerializer):
    class Meta:
        model = CheckIn
        fields = ["id", "habit", "date", "note", "created_at"]
        read_only_fields = ["habit", "created_at"]

    def validate_date(self, value):
        """Keep check-ins inside the window the habit can actually account for."""
        habit = self.context.get("habit")
        if habit is None:
            return value
        today = habit.local_today()
        if value > today:
            raise serializers.ValidationError(
                f"Cannot check in for a future date ({value} is after {today} "
                f"in {habit.timezone})."
            )
        earliest = habit.earliest_allowed_checkin(today)
        if value < earliest:
            raise serializers.ValidationError(
                f"Date is too far in the past; the earliest allowed is {earliest}."
            )
        return value


class HabitSerializer(serializers.ModelSerializer):
    """Habit representation, including its schedule and live streak state.

    Validation is delegated to ``Habit.clean()`` rather than restated here, so
    the API and every other write path enforce exactly one set of rules.
    """

    # Stored as a bitmask, exchanged as a plain list of weekday numbers.
    weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6),
        required=False,
        allow_empty=True,
        write_only=True,
        help_text="Weekday numbers, Monday=0. Only used when schedule_type=weekdays.",
    )

    class Meta:
        model = Habit
        fields = [
            "id",
            "name",
            "description",
            "emoji",
            "color",
            "archived",
            "created_at",
            "timezone",
            "schedule_type",
            "weekdays",
            "interval_days",
            "weekly_target",
            "freeze_budget",
            "start_date",
        ]

    def validate(self, attrs):
        if "weekdays" in attrs:
            attrs["weekday_mask"] = schedule.weekdays_to_mask(attrs.pop("weekdays"))

        probe = copy.copy(self.instance) if self.instance else Habit()
        for field, value in attrs.items():
            setattr(probe, field, value)
        try:
            probe.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc
        if "name" in attrs:
            attrs["name"] = probe.name  # clean() strips surrounding whitespace
        return attrs

    def to_representation(self, habit):
        data = super().to_representation(habit)
        sched = habit.schedule
        today = self.context.get("today") or habit.local_today()
        checked = habit.checked_dates()
        streak = sched.current_streak(checked, today)
        data.update(
            weekdays=schedule.mask_to_weekdays(habit.weekday_mask),
            schedule_label=sched.describe(),
            current_streak=streak.length,
            streak_unit=streak.unit,
            streak_protected=streak.protected,
            freezes_used=streak.freezes_used,
            checked_today=today in checked,
            due_today=sched.is_due(today),
            today=today.isoformat(),
        )
        return data


class HabitStatsSerializer(serializers.Serializer):
    current_streak = serializers.IntegerField()
    longest_streak = serializers.IntegerField()
    streak_unit = serializers.CharField()
    streak_protected = serializers.BooleanField()
    freezes_used = serializers.IntegerField()
    total_checkins = serializers.IntegerField()
    completion_rate_30d = serializers.FloatField()
    schedule_label = serializers.CharField()
    timezone = serializers.CharField()
    today = serializers.DateField()
    history = serializers.ListField(child=serializers.DictField())


class WeekdayBreakdownSerializer(serializers.Serializer):
    weekday = serializers.IntegerField()
    label = serializers.CharField()
    due = serializers.IntegerField()
    completed = serializers.IntegerField()
    rate = serializers.FloatField()


class HabitInsightsSerializer(serializers.Serializer):
    habit_id = serializers.IntegerField()
    name = serializers.CharField()
    schedule_label = serializers.CharField()
    window_days = serializers.IntegerField()
    completion_rate = serializers.FloatField()
    previous_rate = serializers.FloatField()
    momentum = serializers.FloatField()
    trend = serializers.CharField()
    best_weekday = serializers.DictField(allow_null=True)
    worst_weekday = serializers.DictField(allow_null=True)
    weekday_breakdown = WeekdayBreakdownSerializer(many=True)
    at_risk = serializers.BooleanField()
    risk_reason = serializers.CharField(allow_blank=True)
