import datetime

from rest_framework import serializers

from .models import CheckIn, Habit


class CheckInSerializer(serializers.ModelSerializer):
    class Meta:
        model = CheckIn
        fields = ["id", "habit", "date", "note", "created_at"]
        read_only_fields = ["habit", "created_at"]


class HabitSerializer(serializers.ModelSerializer):
    current_streak = serializers.SerializerMethodField()
    checked_today = serializers.SerializerMethodField()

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
            "current_streak",
            "checked_today",
        ]

    def get_current_streak(self, habit):
        return habit.current_streak()

    def get_checked_today(self, habit):
        return habit.checkins.filter(date=datetime.date.today()).exists()


class HabitStatsSerializer(serializers.Serializer):
    current_streak = serializers.IntegerField()
    longest_streak = serializers.IntegerField()
    total_checkins = serializers.IntegerField()
    completion_rate_30d = serializers.FloatField()
    history = serializers.ListField(child=serializers.DictField())
