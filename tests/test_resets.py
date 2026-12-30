"""Offline simulations of scheduled and early Codex refills."""

import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import codex_quota_alert as monitor
from codex_quota_alert import Window
import services
from reset_alerts import observe


def balance(*ids):
    return {"availableCount": len(ids), "credits": [{"id": i, "status": "available"} for i in ids]}


class ResetTests(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.end = self.now + 3600
        self.settings = {"token": "fake", "chat_id": 1, "threshold": 15}
        self.state = {}
        self.source = {
            "accountId": "example-account",
            "rateLimits": {"planType": "example-plan"},
            "rateLimitResetCredits": balance("example-credit"),
        }

    def check(self, elapsed, remaining, end=None, **extra):
        reading = Window("primary", remaining, 300, end or self.end)
        return observe([reading], {**self.source, **extra}, self.now + elapsed, self.settings, self.state)

    def test_first_reading_silent_and_identifiers_private(self):
        self.assertIsNone(self.check(0, 100))
        for value in ("example-account", "example-credit", "example-plan", "fake"):
            self.assertNotIn(value, json.dumps(self.state))

    def test_early_full_refill_without_a_banked_change(self):
        self.check(0, 23)
        message = self.check(60, 100, self.end + 1800)
        self.assertIn("Possible global reset detected", message)
        self.assertIn("23% → 100%", message)
        self.assertNotIn("example-", message)
        self.state.pop("pending_resets")
        self.assertIsNone(self.check(120, 100, self.end + 1800))
        self.assertIsNone(self.check(180, 98, self.end + 1800))
        self.assertIsNone(self.check(240, 100, self.end + 1800))

    def test_full_refill_can_keep_same_deadline(self):
        self.check(0, 60)
        self.assertIn("Possible global", self.check(60, 100))

    def test_no_credits_and_small_amount_used_after_early_refill(self):
        self.source["rateLimitResetCredits"] = {"availableCount": 0, "credits": None}
        self.check(0, 21)
        self.assertIn("Possible global", self.check(600, 96, self.end + 1800))

    def test_scheduled_refill_after_sleep_even_with_usage(self):
        self.check(0, 0)
        message = self.check(7200, 89, self.end + 18000)
        self.assertIn("refreshed on schedule", message)
        self.assertNotIn("global", message)

    def test_timestamp_change_alone_and_small_corrections_are_silent(self):
        self.check(0, 51)
        self.assertIsNone(self.check(60, 51, self.end + 15))
        self.assertIsNone(self.check(120, 52, self.end + 60))
        self.assertIsNone(self.check(180, 81, self.end + 900))
        self.assertIsNone(self.check(8000, 81, self.end + 18000))

    def test_full_scheduled_recovery_without_next_deadline(self):
        self.check(0, 8)
        full = [Window("primary", 100, 300, None)]
        message = observe(full, self.source, self.now + 3605, self.settings, self.state)
        self.assertIn("refreshed on schedule", message)
        self.state.pop("pending_resets")
        self.assertIsNone(self.check(3700, 99, self.end + 18000))

    def test_changed_count_with_hidden_credit_ids_is_silent(self):
        self.check(0, 8, rateLimitResetCredits={"availableCount": 2})
        self.assertIsNone(self.check(3700, 100, self.end + 18000, rateLimitResetCredits={"availableCount": 1}))

    def test_banked_use_grant_expiration_and_replacement_are_silent(self):
        for changed in (balance(), balance("new"), balance("example-credit", "new"),
                        {"availableCount": 1, "credits": [{"id": "example-credit", "status": "redeemed"}]}):
            for elapsed in (60, 3700):
                with self.subTest(changed=changed, elapsed=elapsed):
                    self.state = {}
                    self.check(0, 15)
                    self.assertIsNone(self.check(elapsed, 100, self.end + 18000, rateLimitResetCredits=changed))

    def test_missing_incomplete_or_in_progress_credit_details_skip_early_guess(self):
        for summary in (None, {}, {"availableCount": 1, "credits": None},
                        {"availableCount": 2, "credits": balance("one")["credits"]},
                        {"availableCount": 1, "credits": [{"id": "one", "status": "redeeming"}]}):
            self.state = {}
            self.source["rateLimitResetCredits"] = summary
            self.check(0, 10)
            self.assertIsNone(self.check(60, 100, self.end + 18000))

    def test_account_plan_or_limit_changes_do_not_look_like_refills(self):
        for change in ({"accountId": None}, {"accountId": "other"},
                       {"rateLimits": {"planType": "other"}}):
            self.state = {}
            self.check(0, 13)
            self.assertIsNone(self.check(60, 100, self.end + 18000, **change))
        self.state = {}
        self.check(0, 3)
        switched = [Window("primary", 100, 10080, self.end + 18000)]
        self.assertIsNone(observe(switched, self.source, self.now + 60, self.settings, self.state))

    def test_long_gap_or_near_scheduled_boundary_skips_early_guess(self):
        for gap in (1200, 3570):
            self.state = {}
            self.check(0, 0)
            self.assertIsNone(self.check(gap, 100, self.end + 18000))

    def test_independent_switches_and_no_retroactive_alerts(self):
        for key, when in (("notify_global", 60), ("notify_scheduled", 3650)):
            self.state = {}
            self.settings[key] = False
            self.check(0, 12)
            self.assertIsNone(self.check(when, 100, self.end + 18000))
            self.settings[key] = True
            self.assertIsNone(self.check(when + 60, 100, self.end + 18000))

    def test_simultaneous_refills_grouped_in_one_notification(self):
        old = [Window("primary", 10, 300, self.end), Window("secondary", 5, 10080, self.end)]
        new = [Window(w.slot, 100, w.minutes, self.end + 3600) for w in old]
        observe(old, self.source, self.now, self.settings, self.state)
        message = observe(new, self.source, self.now + 60, self.settings, self.state)
        self.assertEqual(message.count("Possible global"), 1)
        self.assertIn("5-hour limit", message)
        self.assertIn("Weekly limit", message)

    def test_watcher_retries_once_across_processes_with_low_alerts_muted(self):
        self.settings.update(notify_low=False, power="sleep")
        with tempfile.TemporaryDirectory() as temp:
            prefs = Path(temp) / "settings.json"
            state = Path(temp) / "sent-alerts.json"
            services.write_json(prefs, self.settings)
            low = [Window("primary", 5, 300, self.end)]
            high = [Window("primary", 100, 300, self.end + 3600)]
            with patch.object(monitor, "SETTINGS", prefs), patch.object(monitor, "STATE", state), \
                    patch.object(monitor, "read_usage") as read, patch.object(monitor, "notify") as notify, \
                    patch.object(monitor, "request_power") as power, patch.object(monitor.time, "time") as now:
                read.return_value = (low, self.source)
                now.return_value = self.now
                self.assertEqual(monitor.run_check(), 0)
                notify.assert_not_called()
                read.return_value = (high, self.source)
                notify.side_effect = [services.AlertError("offline"), None]
                for i, result in enumerate((1, 0, 0), start=1):
                    now.return_value = self.now + 60 * i
                    self.assertEqual(monitor.run_check(), result)
                self.assertEqual(notify.call_count, 2)
                self.assertEqual(notify.call_args_list[0], notify.call_args_list[1])
                self.assertNotIn("pending_resets", services.read_json(state))
                power.assert_not_called()


if __name__ == "__main__":
    unittest.main()
