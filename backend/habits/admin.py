from django.contrib import admin

from .models import CheckIn, Habit, IdempotencyRecord


@admin.register(Habit)
class HabitAdmin(admin.ModelAdmin):
    list_display = ["name", "emoji", "schedule_summary", "timezone", "archived", "created_at"]
    list_filter = ["archived", "schedule_type", "timezone"]
    search_fields = ["name"]

    @admin.display(description="Schedule")
    def schedule_summary(self, habit):
        return habit.schedule.describe()


@admin.register(CheckIn)
class CheckInAdmin(admin.ModelAdmin):
    list_display = ["habit", "date", "note"]
    list_filter = ["date"]
    search_fields = ["habit__name", "note"]


@admin.register(IdempotencyRecord)
class IdempotencyRecordAdmin(admin.ModelAdmin):
    list_display = ["key", "status_code", "created_at"]
    search_fields = ["key"]
    readonly_fields = ["key", "fingerprint", "status_code", "response", "created_at"]
