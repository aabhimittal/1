"""Offline sync and idempotent writes.

The scenario throughout is a phone that recorded check-ins with no signal and
is now replaying them over a connection it does not trust.
"""
import datetime
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from habits.idempotency import fingerprint
from habits.models import CheckIn, IdempotencyRecord

from .utils import ApiTestCase, check, d, frozen, make_habit

NOW = "2026-06-15T12:00:00+00:00"
TODAY = d("2026-06-15")


class BulkSyncTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        with frozen(NOW):
            self.habit = make_habit("Read")
            self.other = make_habit("Run")

    def post(self, operations, **kwargs):
        with frozen(NOW):
            return self.client.post(
                "/api/sync/", {"operations": operations}, format="json", **kwargs
            )

    def test_a_batch_of_checkins_is_applied(self):
        resp = self.post(
            [
                {"habit": self.habit.id, "date": "2026-06-13", "action": "check"},
                {"habit": self.habit.id, "date": "2026-06-14", "action": "check"},
                {"habit": self.other.id, "date": "2026-06-14", "action": "check"},
            ]
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["applied"], 3)
        self.assertEqual(resp.data["failed"], 0)
        self.assertEqual(self.habit.checkins.count(), 2)
        self.assertEqual(self.other.checkins.count(), 1)

    def test_one_bad_operation_does_not_discard_the_rest(self):
        # The client cannot tell which rows landed, so a batch that fails whole
        # forces it to replay everything and hope.
        resp = self.post(
            [
                {"habit": self.habit.id, "date": "2026-06-13", "action": "check"},
                {"habit": 999999, "date": "2026-06-13", "action": "check"},
                {"habit": self.habit.id, "date": "nonsense", "action": "check"},
                {"habit": self.habit.id, "date": "2026-06-14", "action": "check"},
            ]
        )
        self.assertEqual(resp.data["applied"], 2)
        self.assertEqual(resp.data["failed"], 2)
        self.assertEqual([r["status"] for r in resp.data["results"]],
                         ["ok", "error", "error", "ok"])
        self.assertEqual(self.habit.checkins.count(), 2)

    def test_results_are_indexed_so_the_client_can_match_them_up(self):
        resp = self.post([{"habit": self.habit.id, "action": "check"}] * 1)
        self.assertEqual(resp.data["results"][0]["index"], 0)

    def test_check_is_idempotent(self):
        first = self.post([{"habit": self.habit.id, "date": "2026-06-13", "action": "check"}])
        second = self.post([{"habit": self.habit.id, "date": "2026-06-13", "action": "check"}])
        self.assertEqual(first.data["applied"], 1)
        self.assertEqual(second.data["applied"], 1)
        self.assertEqual(self.habit.checkins.count(), 1)

    def test_uncheck_is_idempotent(self):
        check(self.habit, "2026-06-13")
        for _ in range(2):
            resp = self.post(
                [{"habit": self.habit.id, "date": "2026-06-13", "action": "uncheck"}]
            )
            self.assertEqual(resp.data["applied"], 1)
        self.assertEqual(self.habit.checkins.count(), 0)

    def test_toggle_flips_each_time(self):
        for expected in (True, False, True):
            resp = self.post(
                [{"habit": self.habit.id, "date": "2026-06-13", "action": "toggle"}]
            )
            self.assertIs(resp.data["results"][0]["checked"], expected)

    def test_action_defaults_to_toggle(self):
        resp = self.post([{"habit": self.habit.id, "date": "2026-06-13"}])
        self.assertTrue(resp.data["results"][0]["checked"])

    def test_missing_date_uses_the_habits_local_today(self):
        resp = self.post([{"habit": self.habit.id, "action": "check"}])
        self.assertEqual(resp.data["results"][0]["date"], "2026-06-15")

    def test_future_dates_are_rejected_per_operation(self):
        resp = self.post([{"habit": self.habit.id, "date": "2026-06-16", "action": "check"}])
        self.assertEqual(resp.data["failed"], 1)
        self.assertIn("future", resp.data["results"][0]["detail"])

    def test_ancient_dates_are_rejected_per_operation(self):
        resp = self.post([{"habit": self.habit.id, "date": "1970-01-01", "action": "check"}])
        self.assertEqual(resp.data["failed"], 1)
        self.assertIn("too far in the past", resp.data["results"][0]["detail"])

    def test_unknown_action_is_rejected(self):
        resp = self.post([{"habit": self.habit.id, "action": "obliterate"}])
        self.assertEqual(resp.data["failed"], 1)

    def test_non_object_operations_are_rejected(self):
        resp = self.post(["not-an-object", 42, None])
        self.assertEqual(resp.data["failed"], 3)

    def test_missing_operations_list_is_a_400(self):
        with frozen(NOW):
            resp = self.client.post("/api/sync/", {}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_operations_must_be_a_list(self):
        with frozen(NOW):
            resp = self.client.post("/api/sync/", {"operations": {}}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_an_empty_batch_is_accepted(self):
        resp = self.post([])
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["applied"], 0)

    def test_an_oversized_batch_is_refused(self):
        resp = self.post([{"habit": self.habit.id, "action": "check"}] * 501)
        self.assertEqual(resp.status_code, 413)
        self.assertEqual(CheckIn.objects.count(), 0)

    def test_a_batch_at_the_size_limit_is_accepted(self):
        operations = [
            {
                "habit": self.habit.id,
                "date": (TODAY - datetime.timedelta(days=i)).isoformat(),
                "action": "check",
            }
            for i in range(500)
        ]
        resp = self.post(operations)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["applied"], 500)

    def test_habits_are_loaded_once_for_the_whole_batch(self):
        # Resolving each operation's habit individually would turn a 500-row
        # sync into 500 extra round trips.
        operations = [
            {
                "habit": (self.habit if i % 2 else self.other).id,
                "date": (TODAY - datetime.timedelta(days=i)).isoformat(),
                "action": "check",
            }
            for i in range(20)
        ]
        with CaptureQueriesContext(connection) as captured:
            resp = self.post(operations)
        self.assertEqual(resp.data["applied"], 20)
        habit_reads = [
            q for q in captured.captured_queries
            if 'FROM "habits_habit"' in q["sql"]
        ]
        self.assertEqual(len(habit_reads), 1)


class IdempotencyTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        with frozen(NOW):
            self.habit = make_habit()

    def toggle(self, key=None, body=None):
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        with frozen(NOW):
            return self.client.post(
                f"/api/habits/{self.habit.id}/toggle/",
                body if body is not None else {},
                format="json",
                **headers,
            )

    def test_without_a_key_every_request_runs(self):
        self.assertTrue(self.toggle().data["checked"])
        self.assertFalse(self.toggle().data["checked"])

    def test_a_replayed_key_returns_the_first_answer_without_writing_again(self):
        # This is the whole point: a retried toggle must not undo itself.
        first = self.toggle(key="abc-123")
        self.assertEqual(first.status_code, 201)
        self.assertTrue(first.data["checked"])
        self.assertEqual(first["Idempotent-Replay"], "false")

        second = self.toggle(key="abc-123")
        self.assertEqual(second.status_code, 201)
        self.assertTrue(second.data["checked"])
        self.assertEqual(second["Idempotent-Replay"], "true")
        self.assertEqual(self.habit.checkins.count(), 1)

    def test_replay_survives_many_retries(self):
        self.toggle(key="retry-me")
        for _ in range(5):
            self.assertTrue(self.toggle(key="retry-me").data["checked"])
        self.assertEqual(self.habit.checkins.count(), 1)

    def test_a_different_key_performs_a_new_toggle(self):
        self.assertTrue(self.toggle(key="k1").data["checked"])
        self.assertFalse(self.toggle(key="k2").data["checked"])

    def test_reusing_a_key_with_a_different_body_is_a_conflict(self):
        # Replaying the stored answer here would hide a real client bug.
        self.toggle(key="dup", body={"date": "2026-06-13"})
        resp = self.toggle(key="dup", body={"date": "2026-06-14"})
        self.assertEqual(resp.status_code, 409)
        self.assertIn("different request body", resp.data["detail"])

    def test_key_order_in_the_body_does_not_count_as_a_different_request(self):
        with frozen(NOW):
            headers = {"HTTP_IDEMPOTENCY_KEY": "order"}
            first = self.client.post(
                "/api/sync/",
                {"operations": [{"habit": self.habit.id, "action": "check", "date": "2026-06-13"}]},
                format="json", **headers,
            )
            second = self.client.post(
                "/api/sync/",
                {"operations": [{"date": "2026-06-13", "habit": self.habit.id, "action": "check"}]},
                format="json", **headers,
            )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second["Idempotent-Replay"], "true")

    def test_an_overlong_key_is_rejected(self):
        resp = self.toggle(key="x" * 201)
        self.assertEqual(resp.status_code, 400)

    def test_a_key_at_the_length_limit_is_accepted(self):
        self.assertEqual(self.toggle(key="x" * 200).status_code, 201)

    def test_a_failed_request_releases_its_key_for_a_clean_retry(self):
        # Pinning the client to a failure it never saw would strand it.
        with patch("habits.views._apply_toggle", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.toggle(key="release-me")
        self.assertFalse(IdempotencyRecord.objects.filter(key="release-me").exists())
        self.assertEqual(self.toggle(key="release-me").status_code, 201)

    def test_a_key_claimed_but_unfinished_is_told_to_wait(self):
        IdempotencyRecord.objects.create(
            key="inflight", fingerprint=fingerprint({}), status_code=0, response={}
        )
        resp = self.toggle(key="inflight")
        self.assertEqual(resp.status_code, 409)
        self.assertIn("in flight", resp.data["detail"])

    def test_sync_batches_are_replayable(self):
        body = {"operations": [{"habit": self.habit.id, "date": "2026-06-13", "action": "toggle"}]}
        with frozen(NOW):
            first = self.client.post(
                "/api/sync/", body, format="json", HTTP_IDEMPOTENCY_KEY="batch-1"
            )
            second = self.client.post(
                "/api/sync/", body, format="json", HTTP_IDEMPOTENCY_KEY="batch-1"
            )
        self.assertEqual(first.data["applied"], 1)
        self.assertEqual(second.data, first.data)
        self.assertEqual(second["Idempotent-Replay"], "true")
        # Replaying a batch of toggles must not flip them back.
        self.assertEqual(self.habit.checkins.count(), 1)


class IdempotencyPurgeTests(ApiTestCase):
    def test_purge_removes_only_expired_records(self):
        with frozen(NOW):
            self.habit = make_habit()
            self.client.post(
                f"/api/habits/{self.habit.id}/toggle/", {}, format="json",
                HTTP_IDEMPOTENCY_KEY="fresh",
            )
        record = IdempotencyRecord.objects.get(key="fresh")
        IdempotencyRecord.objects.filter(pk=record.pk).update(
            created_at=record.created_at - datetime.timedelta(hours=48)
        )
        IdempotencyRecord.objects.create(
            key="recent", fingerprint="x", status_code=200, response={}
        )

        out = StringIO()
        call_command("purge_idempotency", "--hours", "24", stdout=out)
        self.assertEqual(
            list(IdempotencyRecord.objects.values_list("key", flat=True)), ["recent"]
        )

    def test_dry_run_deletes_nothing(self):
        IdempotencyRecord.objects.create(
            key="k", fingerprint="x", status_code=200, response={}
        )
        call_command("purge_idempotency", "--hours", "0", "--dry-run", stdout=StringIO())
        self.assertEqual(IdempotencyRecord.objects.count(), 1)
