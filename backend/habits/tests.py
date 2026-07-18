import datetime

from django.test import TestCase
from rest_framework.test import APITestCase

from .models import CheckIn, Habit


def make_checkins(habit, offsets, today=None):
    """Create check-ins at the given day-offsets back from today."""
    today = today or datetime.date.today()
    for offset in offsets:
        CheckIn.objects.create(habit=habit, date=today - datetime.timedelta(days=offset))


class StreakTests(TestCase):
    def setUp(self):
        self.habit = Habit.objects.create(name="Read")
        self.today = datetime.date.today()

    def test_no_checkins_means_zero_streak(self):
        self.assertEqual(self.habit.current_streak(), 0)
        self.assertEqual(self.habit.longest_streak(), 0)

    def test_streak_counts_consecutive_days_ending_today(self):
        make_checkins(self.habit, [0, 1, 2])
        self.assertEqual(self.habit.current_streak(), 3)

    def test_pending_today_does_not_break_streak(self):
        make_checkins(self.habit, [1, 2, 3])
        self.assertEqual(self.habit.current_streak(), 3)

    def test_gap_breaks_streak(self):
        make_checkins(self.habit, [0, 2, 3])
        self.assertEqual(self.habit.current_streak(), 1)

    def test_longest_streak_finds_best_run(self):
        make_checkins(self.habit, [0, 5, 6, 7, 8, 20])
        self.assertEqual(self.habit.longest_streak(), 4)

    def test_completion_rate_window(self):
        make_checkins(self.habit, [0, 1, 2])
        self.assertAlmostEqual(self.habit.completion_rate(30), 0.1)
        # A check-in outside the window is ignored.
        make_checkins(self.habit, [40])
        self.assertAlmostEqual(self.habit.completion_rate(30), 0.1)


class HabitApiTests(APITestCase):
    def test_create_and_list_habits(self):
        resp = self.client.post(
            "/api/habits/", {"name": "Meditate", "emoji": "🧘", "color": "#22c55e"}
        )
        self.assertEqual(resp.status_code, 201)
        resp = self.client.get("/api/habits/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["count"], 1)
        habit = resp.data["results"][0]
        self.assertEqual(habit["name"], "Meditate")
        self.assertEqual(habit["current_streak"], 0)
        self.assertFalse(habit["checked_today"])

    def test_archived_habits_hidden_by_default(self):
        Habit.objects.create(name="Old", archived=True)
        resp = self.client.get("/api/habits/")
        self.assertEqual(resp.data["count"], 0)
        resp = self.client.get("/api/habits/?include_archived=1")
        self.assertEqual(resp.data["count"], 1)

    def test_toggle_checks_and_unchecks_today(self):
        habit = Habit.objects.create(name="Run")
        resp = self.client.post(f"/api/habits/{habit.id}/toggle/", {})
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(resp.data["checked"])
        self.assertEqual(habit.checkins.count(), 1)
        resp = self.client.post(f"/api/habits/{habit.id}/toggle/", {})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data["checked"])
        self.assertEqual(habit.checkins.count(), 0)

    def test_toggle_rejects_future_and_bad_dates(self):
        habit = Habit.objects.create(name="Run")
        future = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        resp = self.client.post(f"/api/habits/{habit.id}/toggle/", {"date": future})
        self.assertEqual(resp.status_code, 400)
        resp = self.client.post(f"/api/habits/{habit.id}/toggle/", {"date": "not-a-date"})
        self.assertEqual(resp.status_code, 400)

    def test_duplicate_checkin_returns_conflict(self):
        habit = Habit.objects.create(name="Run")
        date = datetime.date.today().isoformat()
        resp = self.client.post(f"/api/habits/{habit.id}/checkins/", {"date": date})
        self.assertEqual(resp.status_code, 201)
        resp = self.client.post(f"/api/habits/{habit.id}/checkins/", {"date": date})
        self.assertEqual(resp.status_code, 409)

    def test_stats_endpoint(self):
        habit = Habit.objects.create(name="Write")
        make_checkins(habit, [0, 1, 3])
        resp = self.client.get(f"/api/habits/{habit.id}/stats/?days=7")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["current_streak"], 2)
        self.assertEqual(resp.data["longest_streak"], 2)
        self.assertEqual(resp.data["total_checkins"], 3)
        self.assertEqual(len(resp.data["history"]), 7)
        self.assertTrue(resp.data["history"][-1]["checked"])

    def test_summary_endpoint(self):
        a = Habit.objects.create(name="A")
        Habit.objects.create(name="B")
        make_checkins(a, [0])
        resp = self.client.get("/api/summary/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["total_habits"], 2)
        self.assertEqual(resp.data["done_today"], 1)
        self.assertEqual(len(resp.data["habits"][0]["week"]), 7)

    def test_delete_checkin(self):
        habit = Habit.objects.create(name="Run")
        checkin = CheckIn.objects.create(habit=habit, date=datetime.date.today())
        resp = self.client.delete(f"/api/checkins/{checkin.id}/")
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(habit.checkins.count(), 0)
