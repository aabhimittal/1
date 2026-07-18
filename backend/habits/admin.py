from django.contrib import admin

from .models import CheckIn, Habit


@admin.register(Habit)
class HabitAdmin(admin.ModelAdmin):
    list_display = ["name", "emoji", "archived", "created_at"]
    list_filter = ["archived"]
    search_fields = ["name"]


@admin.register(CheckIn)
class CheckInAdmin(admin.ModelAdmin):
    list_display = ["habit", "date", "note"]
    list_filter = ["date"]
