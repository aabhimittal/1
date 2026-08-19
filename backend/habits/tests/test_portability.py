"""Export and import: the user's data should be theirs to take and put back.

The property under test throughout is that export → import is a fixed point.
An import that duplicates history on the second run is not a backup, it is a
slow-motion corruption.
"""
from habits.models import CheckIn, Habit

from .utils import ApiTestCase, check, frozen, make_habit

NOW = "2026-06-15T12:00:00+00:00"


class ExportTests(ApiTestCase):
    def test_export_captures_schedules_and_history(self):
        with frozen(NOW):
            habit = make_habit(
                "Gym",
                emoji="🏋️",
                color="#a855f7",
                timezone="America/Los_Angeles",
                schedule_type="weekdays",
                weekdays=[0, 2, 4],
                freeze_budget=2,
            )
            check(habit, "2026-06-01", "2026-06-03")
            resp = self.client.get("/api/export/")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["version"], 1)
        row = resp.data["habits"][0]
        self.assertEqual(row["name"], "Gym")
        self.assertEqual(row["weekdays"], [0, 2, 4])
        self.assertEqual(row["timezone"], "America/Los_Angeles")
        self.assertEqual(row["freeze_budget"], 2)
        self.assertEqual([c["date"] for c in row["checkins"]], ["2026-06-01", "2026-06-03"])

    def test_export_includes_archived_habits(self):
        make_habit("Archived", archived=True)
        resp = self.client.get("/api/export/")
        self.assertEqual(len(resp.data["habits"]), 1)
        self.assertTrue(resp.data["habits"][0]["archived"])

    def test_export_of_an_empty_account(self):
        resp = self.client.get("/api/export/")
        self.assertEqual(resp.data["habits"], [])

    def test_checkins_are_exported_in_chronological_order(self):
        with frozen(NOW):
            habit = make_habit()
            check(habit, "2026-06-05", "2026-06-01", "2026-06-03")
            resp = self.client.get("/api/export/")
        dates = [c["date"] for c in resp.data["habits"][0]["checkins"]]
        self.assertEqual(dates, sorted(dates))

    def test_export_order_is_stable_regardless_of_creation_order(self):
        # Two exports of the same data must be byte-identical, or a backup
        # cannot be diffed and a round-trip cannot be verified.
        with frozen(NOW):
            make_habit("Zebra")
            make_habit("Apple")
            names = [h["name"] for h in self.client.get("/api/export/").data["habits"]]
        self.assertEqual(names, ["Apple", "Zebra"])


class ImportTests(ApiTestCase):
    def snapshot(self):
        return self.client.get("/api/export/").data

    def test_round_trip_reproduces_the_data_exactly(self):
        with frozen(NOW):
            a = make_habit("Read", emoji="📚", freeze_budget=1)
            b = make_habit("Gym", schedule_type="weekly_target", weekly_target=3)
            check(a, "2026-06-01", "2026-06-02")
            check(b, "2026-06-03")
            original = self.snapshot()

            Habit.objects.all().delete()
            resp = self.client.post("/api/import/", original, format="json")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data["habits_created"], 2)
            self.assertEqual(resp.data["checkins_created"], 3)

            restored = self.snapshot()

        self.assertEqual(
            [h["name"] for h in restored["habits"]],
            [h["name"] for h in original["habits"]],
        )
        for before, after in zip(original["habits"], restored["habits"]):
            self.assertEqual(before["checkins"], after["checkins"])
            self.assertEqual(before["weekly_target"], after["weekly_target"])
            self.assertEqual(before["freeze_budget"], after["freeze_budget"])

    def test_importing_the_same_file_twice_changes_nothing(self):
        with frozen(NOW):
            habit = make_habit("Read")
            check(habit, "2026-06-01", "2026-06-02")
            payload = self.snapshot()

            self.client.post("/api/import/", payload, format="json")
            second = self.client.post("/api/import/", payload, format="json")

        self.assertEqual(second.data["habits_created"], 0)
        self.assertEqual(second.data["checkins_created"], 0)
        self.assertEqual(Habit.objects.count(), 1)
        self.assertEqual(CheckIn.objects.count(), 2)

    def test_merge_adds_missing_checkins_to_an_existing_habit(self):
        with frozen(NOW):
            habit = make_habit("Read")
            check(habit, "2026-06-01")
            payload = {
                "version": 1,
                "habits": [
                    {
                        "name": "Read",
                        "checkins": [{"date": "2026-06-01"}, {"date": "2026-06-02"}],
                    }
                ],
            }
            resp = self.client.post("/api/import/", payload, format="json")

        self.assertEqual(resp.data["habits_updated"], 1)
        self.assertEqual(resp.data["checkins_created"], 1)
        self.assertEqual(habit.checkins.count(), 2)

    def test_replace_mode_clears_what_was_there(self):
        with frozen(NOW):
            make_habit("Old")
            payload = {"version": 1, "mode": "replace", "habits": [{"name": "New"}]}
            resp = self.client.post("/api/import/", payload, format="json")

        self.assertEqual(resp.data["habits_created"], 1)
        self.assertEqual(list(Habit.objects.values_list("name", flat=True)), ["New"])

    def test_duplicate_dates_within_one_import_are_collapsed(self):
        with frozen(NOW):
            payload = {
                "version": 1,
                "habits": [
                    {
                        "name": "Read",
                        "checkins": [{"date": "2026-06-01"}, {"date": "2026-06-01"}],
                    }
                ],
            }
            resp = self.client.post("/api/import/", payload, format="json")
        self.assertEqual(resp.data["checkins_created"], 1)

    def test_an_invalid_habit_is_reported_without_losing_the_valid_ones(self):
        with frozen(NOW):
            payload = {
                "version": 1,
                "habits": [
                    {"name": "Good"},
                    {"name": "  "},
                    {"name": "Bad colour", "color": "chartreuse"},
                    {"name": "Also good"},
                ],
            }
            resp = self.client.post("/api/import/", payload, format="json")

        self.assertEqual(resp.data["habits_created"], 2)
        self.assertEqual(len(resp.data["errors"]), 2)
        self.assertEqual(
            set(Habit.objects.values_list("name", flat=True)), {"Good", "Also good"}
        )

    def test_unparseable_checkin_dates_are_skipped(self):
        with frozen(NOW):
            payload = {
                "version": 1,
                "habits": [
                    {
                        "name": "Read",
                        "checkins": [{"date": "2026-06-01"}, {"date": "yesterday"}, {}],
                    }
                ],
            }
            resp = self.client.post("/api/import/", payload, format="json")
        self.assertEqual(resp.data["checkins_created"], 1)

    def test_overlong_notes_are_truncated_rather_than_rejected(self):
        with frozen(NOW):
            payload = {
                "version": 1,
                "habits": [
                    {"name": "Read", "checkins": [{"date": "2026-06-01", "note": "x" * 400}]}
                ],
            }
            self.client.post("/api/import/", payload, format="json")
        self.assertEqual(len(CheckIn.objects.get().note), 280)

    def test_unsupported_version_is_refused(self):
        resp = self.client.post(
            "/api/import/", {"version": 99, "habits": []}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_malformed_payloads_are_refused(self):
        for payload in ({"version": 1}, {"version": 1, "habits": "nope"}, []):
            resp = self.client.post("/api/import/", payload, format="json")
            self.assertEqual(resp.status_code, 400, payload)

    def test_unknown_mode_is_refused(self):
        resp = self.client.post(
            "/api/import/", {"version": 1, "mode": "obliterate", "habits": []}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_an_oversized_import_is_refused(self):
        payload = {"version": 1, "habits": [{"name": f"H{i}"} for i in range(501)]}
        resp = self.client.post("/api/import/", payload, format="json")
        self.assertEqual(resp.status_code, 413)
        self.assertEqual(Habit.objects.count(), 0)

    def test_a_failed_replace_does_not_destroy_existing_data(self):
        # The wipe and the restore share one transaction, so an import that
        # blows up cannot leave the account empty.
        with frozen(NOW):
            make_habit("Precious")
            payload = {"version": 1, "mode": "replace", "habits": [{"name": "x"} for _ in range(501)]}
            self.client.post("/api/import/", payload, format="json")
        self.assertEqual(list(Habit.objects.values_list("name", flat=True)), ["Precious"])

    def test_import_preserves_streaks(self):
        with frozen(NOW):
            habit = make_habit("Read")
            check(habit, "2026-06-13", "2026-06-14", "2026-06-15")
            before = self.client.get(f"/api/habits/{habit.id}/stats/").data["current_streak"]
            payload = self.snapshot()
            Habit.objects.all().delete()
            self.client.post("/api/import/", payload, format="json")
            restored = Habit.objects.get()
            after = self.client.get(f"/api/habits/{restored.id}/stats/").data["current_streak"]
        self.assertEqual(before, 3)
        self.assertEqual(after, 3)
