"""Exercise the watcher with isolated storage and simulated power and Telegram calls."""

import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import codex_quota_alert as monitor
import interface
import power
import services


class AlertTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.settings_path = root / "settings.json"
        self.state_path = root / "sent-alerts.json"
        self.settings = {"threshold": 15, "chat_id": 1, "token": "mock"}
        self.save()
        self.reset = int(time.time()) + 3600
        self.window = monitor.Window("primary", 0, 300, self.reset)
        self.replace(monitor, "SETTINGS", self.settings_path)
        self.replace(monitor, "STATE", self.state_path)
        self.read = self.replace(monitor, "read_windows")
        self.read.return_value = [self.window]
        self.replace(monitor, "read_usage").side_effect = lambda: (self.read(), {})
        self.send = self.replace(monitor, "notify")
        self.action = self.replace(monitor, "request_power")
        self.allowed = self.replace(monitor, "available_actions")
        self.allowed.return_value = set(power.LABELS)
        self.countdown = self.replace(interface, "confirm_countdown")
        self.countdown.return_value = True

    def replace(self, target, field, *args):
        change = patch.object(target, field, *args)
        self.addCleanup(change.stop)
        return change.start()

    def save(self, action=None):
        if action:
            self.settings["power"] = action
        services.write_json(self.settings_path, self.settings)

    def test_existing_settings_and_alert_boundary(self):
        self.read.return_value = [monitor.Window("primary", 15, 300, self.reset)]
        monitor.run_check()
        self.send.assert_not_called()
        monitor.run_check()
        self.assertEqual(self.read.call_count, 1)
        self.read.return_value = [monitor.Window("primary", 14, 300, self.reset)]
        with patch.object(monitor.time, "time", return_value=time.time() + 600):
            monitor.run_check()
        self.send.assert_called_once()
        self.action.assert_not_called()
        self.countdown.assert_not_called()

    def test_zero_without_power_setting(self):
        monitor.run_check()
        self.send.assert_called_once()
        self.action.assert_not_called()
        self.countdown.assert_not_called()

    def test_upgrade_preserves_sent_until_threshold_save(self):
        services.write_json(self.state_path, {"primary": self.reset})
        self.read.return_value = [monitor.Window("primary", 8, 300, self.reset)]
        monitor.run_check()
        self.send.assert_not_called()
        # Even saving two different thresholds between checks counts as a rearm.
        self.settings.update(threshold=15, alert_revision=2)
        self.save()
        monitor.run_check()
        self.send.assert_called_once()
        self.save("sleep")
        monitor.run_check()
        self.send.assert_called_once()
        self.read.return_value = [monitor.Window("primary", 8, 300, self.reset + 3600)]
        monitor.run_check()
        self.assertEqual(self.send.call_count, 2)

    def test_rearm_waits_for_new_threshold_and_covers_both_limits(self):
        self.save("sleep")
        primary = monitor.Window("primary", 8, 300, self.reset)
        weekly = monitor.Window("secondary", 1, 10080, self.reset + 3600)
        self.read.return_value = [primary, weekly]
        monitor.run_check()
        self.settings.update(threshold=8, alert_revision=1)
        self.save()
        self.read.return_value = [primary]
        monitor.run_check()
        self.send.assert_called_once()
        self.read.return_value = [primary, weekly]
        monitor.run_check()
        self.assertEqual(self.send.call_count, 2)
        self.assertIn("Weekly limit", self.send.call_args.args[1])
        self.read.return_value = [monitor.Window("primary", 7, 300, self.reset), weekly]
        monitor.run_check()
        monitor.run_check()
        self.assertEqual(self.send.call_count, 3)
        self.assertNotIn("Weekly limit", self.send.call_args.args[1])

    def test_save_during_read_uses_latest_threshold(self):
        def slow_read():
            self.settings.update(threshold=5, alert_revision=1)
            self.save()
            return [monitor.Window("primary", 8, 300, self.reset)]

        self.read.side_effect = slow_read
        monitor.run_check()
        self.send.assert_not_called()
        self.assertEqual(services.read_json(self.state_path)["alert_revision"], 1)

    def test_rearm_retries_failed_delivery_without_repeating_power(self):
        self.save("hibernate")
        monitor.run_check()
        self.settings.update(threshold=5, alert_revision=1)
        self.save()
        self.send.side_effect = [services.AlertError("offline"), None]
        self.assertEqual(monitor.run_check(), 1)
        state = services.read_json(self.state_path)
        self.assertFalse(services.alert_sent(self.window, self.settings, state))
        self.assertEqual(monitor.run_check(), 0)
        self.assertTrue(services.alert_sent(self.window, self.settings, services.read_json(self.state_path)))
        monitor.run_check()
        self.assertEqual(self.send.call_count, 3)
        self.action.assert_called_once_with("hibernate")
        self.countdown.assert_called_once_with("hibernate", 60)

    def test_hidden_warning_defers_until_a_visible_check(self):
        self.save("shutdown")
        self.countdown.side_effect = [None, False]
        monitor.run_check()
        monitor.run_check()
        monitor.run_check()
        self.assertEqual(self.countdown.call_count, 2)
        self.send.assert_called_once()
        self.action.assert_not_called()

    def test_no_false_zero(self):
        for raw in (None, True, -1, 101, "100", float("inf"), float("nan")):
            result = {"rateLimits": {"primary": {"usedPercent": raw}}}
            self.assertEqual(monitor.quota_windows(result, 1), [])
        for expired in (0, 1, "1"):
            result = {"rateLimits": {"primary": {"usedPercent": 100, "resetsAt": expired}}}
            self.assertEqual(monitor.quota_windows(result, 1), [])
        result = {"rateLimits": {"limitId": "other", "primary": {"usedPercent": 100}}}
        self.assertEqual(monitor.quota_windows(result, 1), [])
        result = {"rateLimitsByLimitId": {"codex": {"secondary": {"usedPercent": 99.9}}}}
        self.assertFalse(monitor.zero_windows(monitor.quota_windows(result, 1)))

    def test_independent_power_and_alert_latches(self):
        self.save("hibernate")
        self.read.return_value = [monitor.Window("primary", 1, 300, self.reset)]
        monitor.run_check()
        self.read.return_value = [self.window]
        monitor.run_check()
        monitor.run_check()
        self.send.assert_called_once()
        self.action.assert_called_once_with("hibernate")
        self.read.return_value = [monitor.Window("primary", 0, 300, self.reset + 3600)]
        monitor.run_check()
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.action.call_count, 2)

    def test_cancel_suppresses_until_recovery(self):
        self.save("shutdown")
        self.countdown.return_value = False
        monitor.run_check()
        monitor.run_check()
        self.countdown.assert_called_once()
        self.action.assert_not_called()
        self.read.return_value = [monitor.Window("primary", 50, 300, self.reset)]
        monitor.run_check()
        self.countdown.return_value = True
        self.read.return_value = [self.window]
        monitor.run_check()
        self.action.assert_called_once_with("shutdown")

    def test_reset_or_changed_settings_abort_countdown(self):
        self.save("sleep")
        self.read.side_effect = [[self.window], [monitor.Window("primary", 100, 300, self.reset + 300)]]
        monitor.run_check()
        self.action.assert_not_called()
        self.read.side_effect = None
        self.countdown.side_effect = lambda *_: self.save("none") or True
        monitor.run_check()
        self.action.assert_not_called()

    def test_unavailable_hibernate(self):
        self.save("hibernate")
        self.allowed.return_value = {"none", "shutdown", "sleep"}
        with self.assertRaises(services.AlertError):
            monitor.run_check()
        self.action.assert_not_called()
        self.countdown.assert_not_called()

    def test_telegram_retry_does_not_repeat_power(self):
        self.save("sleep")
        self.send.side_effect = [services.AlertError("offline"), None]
        self.assertEqual(monitor.run_check(), 1)
        self.assertEqual(monitor.run_check(), 0)
        self.action.assert_called_once_with("sleep")
        self.assertEqual(self.send.call_count, 2)

    def test_pairing_requires_matching_private_chat(self):
        update = {"message": {"text": "/start demo", "chat": {"id": 42, "type": "group"}, "from": {"id": 42}}}
        with patch.object(services, "telegram", return_value=[update]), patch.object(services, "send_message") as send:
            with self.assertRaises(services.AlertError):
                services.pair_bot("fake", "example", "demo")
            update["message"]["chat"]["type"] = "private"
            with self.assertRaises(services.AlertError):
                services.pair_bot("fake", "example", "wrong")
            result = services.pair_bot("fake", "example", "demo")
            self.assertEqual(result["chat_id"], 42)
            self.assertEqual(services.protect(bytes.fromhex(result["token"]), decrypt=True), b"fake")
            send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
