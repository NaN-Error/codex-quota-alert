"""Exercise the settings UI offline with no access to a real pairing."""

import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

import interface as ui
from codex_quota_alert import Window
from services import read_json, write_json


def sample_usage():
    return [Window("primary", 64, 10080, int(time.time()) + 3600)]


class SettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.configure_app()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "settings.json"
        self.state = Path(temp.name) / "sent-alerts.json"
        for name, path in (("SETTINGS", self.path), ("STATE", self.state)):
            change = patch.object(ui, name, path)
            change.start()
            self.addCleanup(change.stop)

    def make_window(self, settings, actions):
        with patch.object(ui, "available_actions", return_value=actions):
            window = ui.SettingsWindow(sample_usage, settings)
        self.addCleanup(self.close_window, window)
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
        self.wait_for(window.refresh.isEnabled)
        return window

    def close_window(self, window):
        window.close()
        window.deleteLater()
        QTest.qWait(25)

    def wait_for(self, condition):
        for _ in range(100):
            QTest.qWait(25)
            if condition():
                return
        self.fail("The UI did not finish the simulated request.")

    def test_setup_test_button_and_power_selection(self):
        window = self.make_window({}, {"none", "sleep", "hibernate", "shutdown"})
        self.assertFalse(window.test.isEnabled())
        self.assertEqual(window.alert_badges[0].mode, "inactive")
        self.assertTrue(window.buttons["none"].isChecked())
        window.slider.setValue(15)
        self.assertEqual(window.threshold.value(), 15)
        dialog = ui.TelegramSetup(window)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        paired = {"chat_id": 42, "token": "simulated", "bot_username": "example"}
        with patch.object(ui, "find_bot", return_value=("example", "challenge")), \
                patch.object(ui, "pair_bot", return_value=paired):
            dialog.token.setText("example")
            dialog.find.click()
            self.wait_for(dialog.details.isVisible)
            self.assertFalse(dialog.qr.pixmap().isNull())
            self.assertEqual(dialog.token.text(), "")
            dialog.pair.click()
            self.wait_for(lambda: dialog.result() == ui.QDialog.Accepted)
        self.assertEqual(window.settings["threshold"], 15)
        window.update_pairing()
        with patch.object(ui, "notify") as send:
            window.test.click()
            self.wait_for(window.test.isEnabled)
            send.assert_called_once()
        window.expand.click()
        self.assertTrue(window.options.isVisible())
        window.buttons["hibernate"].click()
        window.save.click()
        self.assertEqual(read_json(self.path)["power"], "hibernate")
        window.threshold.setValue(25)
        window.buttons["none"].click()
        window.save.click()
        self.assertEqual(read_json(self.path), {**paired, "power": "none", "threshold": 25, "alert_revision": 1,
                                               "notify_low": True, "notify_scheduled": True, "notify_global": True})

    def test_badge_follows_saved_threshold_and_watcher(self):
        settings = {"chat_id": 42, "token": "simulated", "threshold": 15, "power": "shutdown"}
        write_json(self.path, settings)
        window = self.make_window(settings, {"none", "shutdown"})
        badge = window.alert_badges[0]
        self.assertEqual(badge.mode, "ready")
        reset = window.windows[0].reset
        write_json(self.state, {"primary": reset})
        self.wait_for(lambda: badge.mode == "sent")
        self.assertIn("threshold and save", badge.toolTip())
        window.slider.setValue(10)
        self.assertEqual(badge.mode, "sent")
        window.slider.setValue(15)
        window.buttons["none"].click()
        window.save.click()
        self.assertEqual(badge.mode, "sent")
        self.assertNotIn("alert_revision", read_json(self.path))
        window.slider.setValue(10)
        with patch.object(ui, "write_json", side_effect=OSError):
            window.save.click()
        self.assertEqual(badge.mode, "sent")
        window.save.click()
        self.assertEqual(badge.mode, "ready")
        self.assertIn("10%", badge.toolTip())
        window.threshold.setValue(15)
        window.save.click()
        self.assertEqual(read_json(self.path)["alert_revision"], 2)
        self.assertEqual(badge.mode, "ready")
        write_json(self.state, {"primary": reset, "alert_revision": 2})
        window.poll_alerts()
        self.assertEqual(badge.mode, "sent")
        window.render_usage([Window("primary", 80, 10080, reset + 3600)])
        self.assertEqual(badge.mode, "ready")

    def test_independent_badges_and_test_message(self):
        settings = {"chat_id": 42, "token": "simulated", "threshold": 15}
        window = self.make_window(settings, {"none"})
        reset = window.windows[0].reset
        write_json(self.state, {"secondary": reset})
        window.render_usage([window.windows[0], Window("secondary", 9, 300, reset)])
        with patch.object(ui, "notify"):
            window.test.click()
            self.wait_for(window.test.isEnabled)
        window.poll_alerts()
        self.assertEqual([badge.mode for badge in window.alert_badges], ["sent", "ready"])
        self.assertIn("5-hour", window.alert_badges[0].caption.text())
        self.assertEqual(read_json(self.state), {"secondary": reset})

    def test_early_refill_refreshes_open_dashboard(self):
        settings = {"chat_id": 42, "token": "simulated", "threshold": 15}
        window = self.make_window(settings, {"none"})
        old = window.windows[0]
        new = Window(old.slot, 100, old.minutes, old.reset + 3600)
        write_json(self.state, {"reset_watch": {"at": time.time() + 1,
                   "windows": {old.slot: {"reset": new.reset, "remaining": 100}}}})
        with patch.object(window, "read_usage", return_value=[new]) as read:
            window.poll_alerts()
            self.wait_for(window.refresh.isEnabled)
            window.poll_alerts()
            read.assert_called_once()
            self.assertEqual(window.windows[0], new)

    def test_notification_choices_save_independently(self):
        settings = {"chat_id": 42, "token": "simulated", "threshold": 15}
        write_json(self.path, settings)
        window = self.make_window(settings, {"none"})
        window.notify_toggle.click()
        self.assertTrue(window.notify_panel.isVisible())
        self.assertTrue(all(box.isChecked() for box in window.notifications.values()))
        window.notifications["notify_low"].click()
        window.notifications["notify_global"].click()
        self.assertTrue(window.save.isEnabled())
        self.assertIn("1 of 3", window.notify_toggle.text())
        window.save.click()
        saved = read_json(self.path)
        self.assertFalse(saved["notify_low"])
        self.assertTrue(saved["notify_scheduled"])
        self.assertFalse(saved["notify_global"])
        self.assertNotIn("alert_revision", saved)
        self.assertEqual(window.alert_badges[0].caption.text(), "Low alert off")
        reopened = self.make_window(saved, {"none"})
        self.assertFalse(reopened.notifications["notify_low"].isChecked())
        self.assertTrue(reopened.notifications["notify_scheduled"].isChecked())
        self.assertFalse(reopened.notifications["notify_global"].isChecked())

    def test_hibernate_unavailable(self):
        window = self.make_window({"threshold": 100, "power": "hibernate"}, {"none", "sleep", "shutdown"})
        self.assertFalse(window.buttons["hibernate"].isEnabled())
        self.assertEqual(window.selected_action(), "none")
        self.assertTrue(window.save.isEnabled())

    def make_warning(self, action):
        warning = ui.PowerWarning(action, 60)
        warning.setAttribute(Qt.WA_DontShowOnScreen)
        self.addCleanup(self.close_window, warning)
        return warning

    def test_warning_in_front_before_full_countdown(self):
        for action in ("sleep", "hibernate", "shutdown"):
            warning = self.make_warning(action)
            warning.show_by = 105
            with patch.object(ui.time, "monotonic", return_value=100) as clock, \
                    patch.object(warning, "bring_forward") as show, \
                    patch.object(warning, "cancel_visible", return_value=False) as visible:
                warning.tick()
                show.assert_called_once()
                warning.tick()
                self.assertIsNone(warning.deadline)
                clock.return_value = 103
                visible.return_value = True
                warning.tick()
                self.assertEqual(warning.deadline, 163)
                self.assertEqual(warning.clock.text(), "01:00")
                clock.return_value = 162.9
                warning.tick()
                self.assertEqual(warning.clock.text(), "00:01")
                clock.return_value = 163
                warning.tick()
                self.assertEqual(warning.result(), ui.QDialog.Accepted)

    def test_cancel_button_and_hidden_warning(self):
        warning = self.make_warning("shutdown")
        with patch.object(warning, "bring_forward"), patch.object(warning, "cancel_visible", return_value=True):
            ui.QTimer.singleShot(420, warning.cancel.click)
            self.assertIs(warning.run(), False)
            self.assertIsNotNone(warning.deadline)
            self.assertFalse(warning.timer.isActive())
        hidden = self.make_warning("hibernate")
        hidden.show_by = 0
        hidden.tick()
        self.assertEqual(hidden.result(), hidden.DEFERRED)
        self.assertIsNone(hidden.deadline)
        covered = self.make_warning("sleep")
        covered.deadline = 0
        with patch.object(covered, "cancel_visible", return_value=False):
            covered.tick()
        self.assertEqual(covered.result(), covered.DEFERRED)


if __name__ == "__main__":
    unittest.main()
