"""Exercise the settings UI offline with no access to a real pairing."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

import interface as ui
from codex_quota_alert import Window
from services import read_json


def sample_usage():
    return [Window("primary", 64, 10080, 1835539200)]


class SettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.configure_app()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "settings.json"
        settings = patch.object(ui, "SETTINGS", self.path)
        settings.start()
        self.addCleanup(settings.stop)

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
        self.assertEqual(read_json(self.path), {**paired, "power": "none", "threshold": 25})

    def test_hibernate_unavailable(self):
        window = self.make_window({"threshold": 100, "power": "hibernate"}, {"none", "sleep", "shutdown"})
        self.assertFalse(window.buttons["hibernate"].isEnabled())
        self.assertEqual(window.selected_action(), "none")
        self.assertTrue(window.save.isEnabled())


if __name__ == "__main__":
    unittest.main()
