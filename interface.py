"""Windows settings, Telegram pairing, and the cancellable power countdown."""

from concurrent.futures import ThreadPoolExecutor
import time

from PySide6.QtCore import QLockFile, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QRadioButton, QScrollArea, QSlider, QSpinBox,
    QVBoxLayout, QWidget,
)
import qrcode

from design import BLUE, INK, MUTED, STYLE, Gauge, artwork, button, card, divider, row, symbol, text
from power import LABELS, available_actions
from services import APP, SETTINGS, AlertError, find_bot, notify, pair_bot, read_json, write_json


def configure_app():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(artwork("pulse", "#FFFFFF", 64, BLUE)))
    app.setApplicationName("Codex Alerts")
    return app


def status(label, message, error=False):
    label.setStyleSheet(f"font-size: 13px; color: {'#AB3630' if error else '#177554'}; font-weight: 500;")
    label.setText(message)
    label.setVisible(bool(message))


def background(owner, control, operation, success, failure):
    """Keep network calls off the UI thread. Only touch widgets in the Qt timer."""
    control.setEnabled(False)
    future = owner.worker.submit(operation)
    timer = QTimer(owner)

    def finish():
        if not future.done():
            return
        timer.stop()
        timer.deleteLater()
        control.setEnabled(True)
        try:
            success(future.result())
        except AlertError as error:
            failure(str(error))
        except Exception:
            failure("Couldn’t complete this step. Check your connection and try again.")

    timer.timeout.connect(finish)
    timer.start(90)


def qr_pixmap(username, code):
    qr = qrcode.QRCode(border=4)
    qr.add_data(f"https://t.me/{username}?start={code}")
    qr.make(fit=True)
    matrix = qr.get_matrix()
    size = len(matrix)
    image = QImage(size, size, QImage.Format_RGB32)
    image.fill(Qt.white)
    for y, line in enumerate(matrix):
        for x, filled in enumerate(line):
            if filled:
                image.setPixelColor(x, y, Qt.black)
    return QPixmap.fromImage(image).scaled(size * 4, size * 4, Qt.KeepAspectRatio, Qt.FastTransformation)


def scroll_body():
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    canvas = QWidget()
    canvas.setObjectName("canvas")
    scroll.setWidget(canvas)
    layout = QVBoxLayout(canvas)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(14)
    return scroll, layout


class TelegramSetup(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Telegram setup")
        self.worker = parent.worker
        self.pairing = None
        self.pending = False
        self.resize(550, min(790, self.screen().availableGeometry().height() - 80))
        self.setMinimumWidth(490)
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        self.scroll, layout = scroll_body()
        shell.addWidget(self.scroll)
        heading = row()
        heading.addWidget(symbol("plane", "white", "#218ACC", 40))
        heading.addWidget(text("Telegram setup", 22, INK, 700))
        heading.addStretch()
        layout.addLayout(heading)
        guide, body = card(spacing=11)
        layout.addWidget(guide)
        body.addWidget(text("1. Get Telegram on your phone", 16, INK, 600))
        body.addWidget(text("Install Telegram on your phone and sign in with your phone number. You can leave Telegram off your PC.", 14, MUTED, wrap=True))
        body.addWidget(button("Download Telegram", lambda: self.open_link("https://telegram.org/apps"), "flat"), 0, Qt.AlignLeft)
        body.addWidget(divider())
        body.addWidget(text("2. Create a bot with @BotFather", 16, INK, 600))
        body.addWidget(text("In Telegram, search for @BotFather and open the verified chat. Tap Start and send /newbot. Choose a name and a username ending in bot.", 14, MUTED, wrap=True))
        body.addWidget(button("Open BotFather", lambda: self.open_link("https://t.me/BotFather"), "flat"), 0, Qt.AlignLeft)
        form, fields = card(spacing=12)
        layout.addWidget(form)
        fields.addWidget(text("3. Connect your private chat", 16, INK, 600))
        if parent.settings.get("chat_id"):
            fields.addWidget(text("Already connected. Use Send test on the main screen, or follow these steps to replace your bot.", 13, MUTED, wrap=True))
        fields.addWidget(text("BotFather sends you a token, the secret key that controls your bot. Enter the entire token here and select Find bot. Keep it private.", 14, MUTED, wrap=True))
        token_row = row()
        self.token = QLineEdit()
        self.token.setPlaceholderText("Paste your bot token")
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setAccessibleName("Telegram bot token")
        token_row.addWidget(self.token, 1)
        self.find = button("Find bot", self.find_clicked, "primary")
        token_row.addWidget(self.find)
        self.token.returnPressed.connect(self.find.click)
        fields.addLayout(token_row)
        fields.addWidget(text("Windows encrypts the token for your user account.", 12, MUTED, wrap=True))
        self.details = QWidget()
        details = QVBoxLayout(self.details)
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(8)
        self.instructions = text("", 14, INK, 500, True)
        self.qr = QLabel()
        self.command = text("", 14, BLUE, 600)
        self.command.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.pair = button("Pair and send test alert", self.pair_clicked, "primary", "plane")
        self.back = button("Change token", self.change_token, "flat")
        details.addWidget(self.instructions)
        details.addWidget(self.qr, 0, Qt.AlignCenter)
        details.addWidget(self.command, 0, Qt.AlignCenter)
        buttons = row()
        buttons.addWidget(self.back)
        buttons.addStretch()
        buttons.addWidget(self.pair)
        details.addLayout(buttons)
        fields.addWidget(self.details)
        self.details.hide()
        fields.addWidget(text("4. Test delivery", 16, INK, 600))
        fields.addWidget(text("Scan the QR code, tap Start in Telegram, then select Pair and send test alert. Look for a message in your bot chat. Use Send test anytime to check delivery.", 14, MUTED, wrap=True))
        self.note = text("", 13, MUTED, wrap=True)
        self.note.hide()
        fields.addWidget(self.note)
        layout.addStretch()
        footer, controls = card("footer", 14)
        controls.addWidget(button("Close", self.reject), 0, Qt.AlignRight)
        shell.addWidget(footer)

    def open_link(self, url):
        QDesktopServices.openUrl(QUrl(url))

    def reject(self):
        if not self.pending:
            super().reject()

    def change_token(self):
        self.pairing = None
        self.details.hide()
        self.qr.clear()
        self.command.clear()
        self.token.setEnabled(True)
        self.find.setEnabled(True)
        self.token.setFocus()
        status(self.note, "")

    def failed(self, message):
        self.pending = False
        self.back.setEnabled(True)
        self.token.setEnabled(self.pairing is None)
        status(self.note, message, True)
        QTimer.singleShot(0, self.scroll_to_bottom)

    def scroll_to_bottom(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def find_clicked(self):
        token = self.token.text().strip()
        self.pending = True
        self.token.setEnabled(False)
        status(self.note, "Checking your bot…")

        def show_code(reply):
            username, code = reply
            self.pairing = (token, username, code)
            self.find.setEnabled(False)
            self.token.clear()
            self.instructions.setText(f"Scan this code and tap Start in @{username}. You can also send the line below directly to your bot.")
            self.qr.setPixmap(qr_pixmap(username, code))
            self.command.setText(f"/start {code}")
            self.details.show()
            self.pending = False
            status(self.note, "")
            QTimer.singleShot(0, self.scroll_to_bottom)

        background(self, self.find, lambda: find_bot(token), show_code, self.failed)

    def pair_clicked(self):
        self.pending = True
        self.back.setEnabled(False)
        status(self.note, "Waiting for Telegram…")
        credentials = self.pairing

        def save(paired):
            saved = read_json(SETTINGS)
            saved.setdefault("threshold", self.parent().threshold.value())
            saved.update(paired)
            write_json(SETTINGS, saved)
            self.parent().settings = saved
            self.pairing = None
            self.pending = False
            self.accept()

        background(self, self.pair, lambda: pair_bot(*credentials), save, self.failed)


class SettingsWindow(QWidget):
    def __init__(self, read_usage, settings):
        super().__init__()
        self.worker = ThreadPoolExecutor(max_workers=2)
        self.read_usage = read_usage
        self.settings = settings
        self.setWindowTitle("Codex Telegram Usage Alert")
        self.setObjectName("canvas")
        self.setMinimumSize(500, 400)
        self.resize(600, min(680, self.screen().availableGeometry().height() - 72))
        shell = QVBoxLayout(self)
        shell.setSpacing(0)
        shell.setContentsMargins(0, 0, 0, 0)
        self.scroll, contents = scroll_body()
        shell.addWidget(self.scroll)
        header = row(12)
        header.addWidget(symbol("pulse", "white", BLUE, 40))
        header.addWidget(text("Codex Alerts", 24, INK, 700))
        header.addStretch()
        self.refresh = button("Refresh", self.refresh_usage, icon="refresh")
        header.addWidget(self.refresh)
        contents.addLayout(header)
        self.hero, self.readings = card("hero", 20, 14)
        contents.addWidget(self.hero)
        contents.addWidget(self.threshold_card())
        contents.addWidget(self.telegram_card())
        contents.addWidget(self.power_card())
        contents.addStretch(1)
        footer, footer_layout = card("footer", 0)
        actions = row()
        actions.setContentsMargins(24, 14, 24, 14)
        self.note = text("", 13, MUTED, 500, True)
        actions.addWidget(self.note, 1)
        self.save = button("Save settings", self.save_clicked, "primary", "check")
        actions.addWidget(self.save)
        footer_layout.addLayout(actions)
        shell.addWidget(footer)
        self.threshold.valueChanged.connect(self.changed)
        self.choices.buttonToggled.connect(self.changed)
        self.update_pairing()
        self.changed()
        self.refresh_usage()

    def threshold_card(self):
        panel, body = card()
        heading = row(12)
        heading.addWidget(symbol("bell", BLUE, "#ECF0FF"))
        copy = QVBoxLayout()
        copy.setSpacing(2)
        copy.addWidget(text("Alert threshold", 16, INK, 600))
        copy.addWidget(text("Notify me below this percentage remaining.", 13, MUTED, wrap=True))
        heading.addLayout(copy, 1)
        stepper = QFrame()
        stepper.setObjectName("stepper")
        steps = QHBoxLayout(stepper)
        steps.setContentsMargins(3, 3, 3, 3)
        steps.setSpacing(0)
        self.threshold = QSpinBox()
        self.threshold.setAccessibleName("Percentage remaining")
        self.threshold.setRange(1, 100)
        self.threshold.setValue(self.settings.get("threshold", 20))
        self.threshold.setSuffix("%")
        self.threshold.setAlignment(Qt.AlignCenter)
        self.threshold.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.threshold.setFixedSize(56, 32)
        self.threshold.lineEdit().setFixedWidth(56)
        less = button("", self.threshold.stepDown, "step", "minus")
        more = button("", self.threshold.stepUp, "step", "plus")
        for control, name in [(less, "Lower threshold"), (more, "Raise threshold")]:
            control.setAccessibleName(name)
            control.setFixedSize(30, 32)
            control.setAutoRepeat(True)
        steps.addWidget(less)
        steps.addWidget(self.threshold)
        steps.addWidget(more)
        heading.addWidget(stepper)
        body.addLayout(heading)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(1, 100)
        self.slider.setValue(self.threshold.value())
        self.slider.setAccessibleName("Alert threshold")
        self.slider.setFixedHeight(24)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.valueChanged.connect(self.threshold.setValue)
        self.threshold.valueChanged.connect(self.slider.setValue)
        body.addWidget(self.slider)
        limits = row()
        limits.addWidget(text("1%", 12, MUTED))
        limits.addStretch()
        limits.addWidget(text("100%", 12, MUTED))
        body.addLayout(limits)
        return panel

    def telegram_card(self):
        panel, body = card()
        controls = row(12)
        controls.addWidget(symbol("plane", "#147DBA", "#E3F4FF"))
        title = QVBoxLayout()
        title.setSpacing(2)
        title.addWidget(text("Telegram", 16, INK, 600))
        self.connection = text("", 13, MUTED, wrap=True)
        title.addWidget(self.connection)
        controls.addLayout(title, 1)
        self.guide = button("Setup guide", self.open_setup, "flat", "help")
        controls.addWidget(self.guide)
        self.test = button("Send test", self.test_clicked)
        controls.addWidget(self.test)
        body.addLayout(controls)
        self.delivery = text("", 13, MUTED, wrap=True)
        self.delivery.hide()
        body.addWidget(self.delivery)
        return panel

    def update_pairing(self):
        connected = bool(self.settings.get("token") and self.settings.get("chat_id"))
        self.connection.setText("Private chat connected" if connected else "Connect your phone")
        self.test.setEnabled(connected)
        self.guide.setText("Setup guide" if connected else "Connect bot")

    def open_setup(self):
        setup = TelegramSetup(self)
        if setup.exec() == QDialog.Accepted:
            self.update_pairing()
            self.changed()
            status(self.delivery, "Connected. Check your phone for the test message.")
        setup.deleteLater()

    def test_clicked(self):
        status(self.delivery, "Sending test…")
        self.guide.setEnabled(False)
        settings = self.settings.copy()

        def finished(message, error=False):
            self.guide.setEnabled(True)
            status(self.delivery, message, error)

        background(self, self.test, lambda: notify(settings, "Test from Codex Alerts. Telegram delivery is working."),
                   lambda _: finished("Telegram accepted your test. Check your bot chat."),
                   lambda error: finished(error, True))

    def power_card(self):
        panel, body = card()
        heading = row(12)
        heading.addWidget(symbol("power", "#7254C4", "#F1ECFF"))
        title = QVBoxLayout()
        title.setSpacing(2)
        title.addWidget(text("PC power at 0%", 16, INK, 600))
        self.power_summary = text("", 13, MUTED, wrap=True)
        title.addWidget(self.power_summary)
        heading.addLayout(title, 1)
        self.expand = button("Options", self.toggle_options, "flat", "down")
        self.expand.setCheckable(True)
        heading.addWidget(self.expand)
        body.addLayout(heading)
        self.options = QWidget()
        options = QVBoxLayout(self.options)
        options.setContentsMargins(0, 3, 0, 0)
        options.setSpacing(12)
        options.addWidget(divider())
        options.addWidget(text("When any current Codex limit reaches 0% remaining", 14, INK, 600, True))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.choices = QButtonGroup(self)
        available = available_actions()
        selected = self.settings.get("power", "none")
        if selected not in available:
            selected = "none"
        self.buttons = {}
        for index, (action, label) in enumerate(LABELS.items()):
            choice = QRadioButton(label)
            choice.setProperty("action", action)
            choice.setEnabled(action in available)
            if action not in available:
                choice.setText(label + " · unavailable")
                choice.setToolTip(f"Windows does not currently support {label.lower()} on this PC.")
            choice.setCursor(Qt.PointingHandCursor)
            self.choices.addButton(choice)
            self.buttons[action] = choice
            choice.setChecked(action == selected)
            grid.addWidget(choice, index // 2, index % 2)
        options.addLayout(grid)
        self.explain = text("", 13, MUTED, wrap=True)
        options.addWidget(self.explain)
        body.addWidget(self.options)
        self.options.hide()
        return panel

    def toggle_options(self, expanded):
        self.options.setVisible(expanded)
        self.expand.setText("Hide" if expanded else "Options")
        self.expand.setIcon(QIcon(artwork("up" if expanded else "down", BLUE, 17)))
        if expanded:
            QTimer.singleShot(0, self.reveal_options)

    def reveal_options(self):
        self.scroll.ensureWidgetVisible(self.explain, 0, 14)

    def selected_action(self):
        return self.choices.checkedButton().property("action")

    def changed(self):
        if not self.choices.checkedButton():
            return
        action = self.selected_action()
        self.power_summary.setText("Do nothing" if action == "none" else f"{LABELS[action]} after a 60-second countdown")
        saved_action = self.settings.get("power", "none")
        if action == "none" and saved_action in self.buttons and not self.buttons[saved_action].isEnabled():
            self.power_summary.setText(f"{LABELS[saved_action]} unavailable. Save to turn it off.")
        explanation = {
            "none": "Leave the PC running. Telegram alerts still follow your threshold.",
            "sleep": "Keep your session in memory and switch to low power.",
            "hibernate": "Save the current session to disk and power down.",
            "shutdown": "Close apps and turn off this PC. Save your work first. Open apps can block shutdown.",
        }[action]
        if action != "none":
            explanation += " If a limit is already at 0%, the next check starts the countdown. You can cancel until the timer ends."
        self.explain.setText(explanation)
        dirty = (self.threshold.value() != self.settings.get("threshold", 20)
                 or action != self.settings.get("power", "none"))
        self.save.setEnabled(dirty or not self.settings)
        if dirty:
            self.note.setStyleSheet("color: #85500D; font-size: 13px; font-weight: 500;")
            self.note.setText("Unsaved changes")
        else:
            self.note.setStyleSheet("color: #607089; font-size: 13px;")
            self.note.setText("Checks every minute" if action != "none" else "Checks every 10 minutes")

    def save_clicked(self):
        action = self.selected_action()
        if action not in available_actions():
            status(self.note, "That power option is unavailable. Choose another.", True)
            return
        try:
            saved = read_json(SETTINGS)
            saved.update(threshold=self.threshold.value(), power=action)
            write_json(SETTINGS, saved)
        except (ValueError, OSError):
            status(self.note, "Couldn’t save your settings. Please try again.", True)
            return
        self.settings = saved
        self.changed()
        status(self.note, "Settings saved. " + self.note.text() + ".")

    def refresh_usage(self):
        self.refresh.setText("Checking…")
        if self.readings.count() == 0:
            self.readings.addWidget(text("Reading Codex limits…", 17, "#E1ECFB", 600))

        def failure(message):
            self.refresh.setText("Refresh")
            self.clear_readings()
            self.readings.addWidget(text("Usage unavailable", 18, "white", 600))
            self.readings.addWidget(text(message, 14, "#CAD7EC", wrap=True))

        background(self, self.refresh, self.read_usage, self.render_usage, failure)

    def clear_readings(self):
        while self.readings.count():
            item = self.readings.takeAt(0)
            item.widget().hide()
            item.widget().deleteLater()

    def render_usage(self, windows):
        self.refresh.setText("Refresh")
        self.clear_readings()
        windows = sorted(windows, key=lambda w: w.remaining)
        for index, window in enumerate(windows):
            line = QWidget()
            info = QVBoxLayout(line)
            info.setContentsMargins(3, 0, 3, 0)
            info.setSpacing(4)
            if not index:
                header = row(22)
                header.addWidget(Gauge(window.remaining))
                detail = QVBoxLayout()
                detail.setSpacing(0)
                detail.addWidget(text(window.label, 15, "#BFCEE4", 600))
                amount = row(10)
                amount.addWidget(text(window.percent, 39, "white", 700))
                amount.addWidget(text("remaining", 16, "#DAE6F7", 500), 0, Qt.AlignVCenter)
                amount.addStretch()
                detail.addLayout(amount)
                detail.addWidget(text(window.reset_text, 14, "#BFCEE4"))
                header.addLayout(detail, 1)
                info.addLayout(header)
            else:
                line_sep = divider()
                line_sep.setStyleSheet("background: #354761;")
                info.addWidget(line_sep)
                info.addSpacing(6)
                secondary = row()
                secondary.addWidget(text(window.label, 14, "#BFCEE4", 500))
                secondary.addWidget(text(window.percent + " left", 14, "white", 600))
                secondary.addStretch()
                secondary.addWidget(text(window.reset_text, 13, "#BFCEE4"))
                info.addLayout(secondary)
            self.readings.addWidget(line)

    def closeEvent(self, event):
        self.worker.shutdown(wait=False)
        super().closeEvent(event)


def show_settings():
    from codex_quota_alert import read_windows

    APP.mkdir(parents=True, exist_ok=True)
    app = configure_app()
    lock = QLockFile(str(APP / "settings.lock"))
    if not lock.tryLock(0):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(None, "Codex Alerts", "Settings are already open. Switch to the existing window.")
        return 0
    window = SettingsWindow(read_windows, read_json(SETTINGS))
    window.show()
    return app.exec()


def confirm_countdown(action, seconds):
    app = configure_app()
    dialog = QDialog()
    dialog.setWindowTitle("Codex Alerts")
    dialog.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    dialog.setFixedWidth(430)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(28, 26, 28, 26)
    layout.setSpacing(14)
    layout.addWidget(symbol("power", BLUE, "#E4EAFE", 44))
    layout.addWidget(text("Codex has reached 0%", 22, INK, 700))
    time_left = text("", 17, INK, 600)
    layout.addWidget(time_left)
    layout.addWidget(text("Save any open work. Cancel to skip this action until your allowance resets.", 14, MUTED, wrap=True))
    cancel = button("Cancel power action", dialog.reject, "primary")
    layout.addWidget(cancel)
    deadline = time.monotonic() + seconds

    def tick():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            dialog.accept()
        else:
            time_left.setText(f"{LABELS[action]} in {int(remaining) + 1} seconds")

    timer = QTimer(dialog)
    timer.timeout.connect(tick)
    timer.start(200)
    tick()
    confirmed = dialog.exec() == QDialog.Accepted
    timer.stop()
    return confirmed
