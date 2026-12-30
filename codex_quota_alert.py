"""Codex Alerts. Run without arguments for settings, or --watch from Task Scheduler."""

from dataclasses import dataclass
from datetime import datetime
import logging
from logging.handlers import RotatingFileHandler
import math
import msvcrt
import sys
import time

from power import LABELS, available_actions, request_power
from reset_alerts import observe
from services import (
    APP, SETTINGS, STATE, AlertError, alert_sent, notify, read_json, read_rate_limits,
    threshold_changed, write_json,
)


LOG = logging.getLogger("codex-alerts")
COUNTDOWN = 60


@dataclass(frozen=True)
class Window:
    slot: str
    remaining: float
    minutes: int | None
    reset: int | None

    @property
    def label(self):
        if self.minutes == 10080:
            return "Weekly limit"
        if self.minutes == 1440:
            return "Daily limit"
        if self.minutes and self.minutes % 60 == 0:
            return f"{self.minutes // 60}-hour limit"
        if self.minutes:
            return f"{self.minutes}-minute limit"
        return f"{self.slot.capitalize()} limit"

    @property
    def percent(self):
        return "<1%" if 0 < self.remaining < 1 else f"{self.remaining:g}%"

    @property
    def reset_text(self):
        if self.reset is None:
            return "Reset time unavailable"
        local = datetime.fromtimestamp(self.reset)
        return local.strftime("Resets %b %d at %H:%M")


def quota_windows(result, now):
    by_id = result.get("rateLimitsByLimitId") or {}
    bucket = by_id.get("codex") or result.get("rateLimits") or {}
    if bucket.get("limitId") not in (None, "codex"):
        return []
    windows = []
    for slot in ("primary", "secondary"):
        raw = bucket.get(slot) or {}
        used = raw.get("usedPercent")
        reset = raw.get("resetsAt")
        minutes = raw.get("windowDurationMins")
        if type(used) not in (float, int) or not math.isfinite(used) or not 0 <= used <= 100:
            continue
        if reset is not None and (type(reset) is not int or not now < reset < 253402214400):
            continue
        if type(minutes) is not int or minutes < 1:
            minutes = None
        windows.append(Window(slot, 100 - used, minutes, reset))
    return windows


def read_usage():
    result = read_rate_limits()
    windows = quota_windows(result, time.time())
    if not windows:
        raise AlertError("No current Codex limits were returned. Check your sign-in and refresh.")
    return windows, result


def read_windows():
    return read_usage()[0]


def send_threshold_alerts(windows, settings, state):
    if threshold_changed(settings, state):
        # Only the watcher writes state. Keep the independent power history,
        # and retire old alerts even for a limit absent from this reading.
        for slot in ("primary", "secondary"):
            state.pop(slot, None)
        state["alert_revision"] = settings.get("alert_revision", 0)
    if not settings.get("notify_low", True) or not settings.get("chat_id") or not settings.get("token"):
        return 0
    threshold = settings["threshold"]
    pending = []
    for window in windows:
        if window.remaining >= threshold:
            if state.get(window.slot) is None:
                state.pop(window.slot, None)
        elif not alert_sent(window, settings, state):
            pending.append(window)
    if not pending:
        return 0
    message = [f"Codex is below your {threshold}% alert threshold."]
    message.extend(f"{w.label}: {w.percent} remaining. {w.reset_text}." for w in pending)
    notify(settings, "\n".join(message))
    for window in pending:
        state[window.slot] = window.reset
    write_json(STATE, state)
    return len(pending)


def zero_windows(windows):
    return {window.slot: window.reset for window in windows if window.remaining == 0}


def handle_power(windows, settings, state):
    exhausted = zero_windows(windows)
    handled = state.get("handled_zero", {})
    # Retain a latch across a restart or wake. Missing readings never re-arm it.
    for window in windows:
        if window.remaining > 0:
            handled.pop(window.slot, None)
    state["handled_zero"] = handled
    write_json(STATE, state)
    action = settings.get("power", "none")
    if action == "none" or not exhausted:
        return
    if any(slot in handled and handled[slot] == reset for slot, reset in exhausted.items()):
        handled.update(exhausted)
        write_json(STATE, state)
        return
    if action not in available_actions():
        raise AlertError("The configured power option is unavailable. Review PC power settings.")
    if read_json(SETTINGS).get("power") != action:
        return

    from interface import confirm_countdown

    LOG.info("Quota exhausted. Showing %s warning.", action)
    decision = confirm_countdown(action, COUNTDOWN)
    if decision is None:
        LOG.warning("Could not show the warning in front. Deferring power until the next check.")
        return
    if not decision:
        handled.update(exhausted)
        write_json(STATE, state)
        LOG.info("Power action cancelled for this quota window.")
        return

    # Revalidate on the live account after the countdown. A reset, a stale
    # response, a settings change or an unavailable account must fail closed.
    confirmed = zero_windows(read_windows())
    if not any(slot in confirmed and confirmed[slot] == reset for slot, reset in exhausted.items()):
        LOG.info("The exhausted window changed. Skipping the power request.")
        return
    if read_json(SETTINGS).get("power") != action or action not in available_actions():
        LOG.info("The selected power action changed or became unavailable.")
        return
    handled.update(confirmed)
    write_json(STATE, state)
    LOG.info("Requesting %s from Windows.", action)
    try:
        request_power(action)
    except Exception:
        LOG.error("Windows power request failed. Suppressed repeats for this window.")
        raise


def run_check():
    settings = read_json(SETTINGS)
    if not settings:
        return 0
    state = read_json(STATE)
    action = settings.get("power", "none")
    if action not in LABELS:
        raise AlertError("Unknown power option. Save a new selection.")
    # A one-minute trigger allows quick power checks without polling Codex
    # every minute when only notifications are enabled.
    now = time.time()
    if (action == "none" and not threshold_changed(settings, state)
            and 0 <= now - state.get("last_check", 0) < 575):
        return 0
    windows, result = read_usage()
    # A settings save can finish while the Codex request is in flight.
    settings = read_json(SETTINGS)
    if not settings:
        return 0
    state["last_check"] = now
    failed = False
    try:
        message = observe(windows, result, time.time(), settings, state)
        if message:
            notify(settings, message)
            state.pop("pending_resets", None)
            LOG.info("Reset notification sent.")
    except Exception as error:
        failed = True
        state.pop("last_check", None)
        LOG.error("Reset alert check failed (%s). Will retry.", type(error).__name__)
    try:
        count = send_threshold_alerts(windows, settings, state)
        LOG.info("Usage checked. %d quota window(s) alerted.", count)
    except Exception as error:
        failed = True
        state.pop("last_check", None)
        LOG.error("Telegram delivery failed (%s). Will retry.", type(error).__name__)
    handle_power(windows, settings, state)
    return int(failed)


def watch():
    APP.mkdir(parents=True, exist_ok=True)
    with (APP / "watch.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return 0
        handler = RotatingFileHandler(APP / "activity.log", maxBytes=100_000, backupCount=1, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        LOG.addHandler(handler)
        LOG.setLevel(logging.INFO)
        try:
            return run_check()
        except AlertError as error:
            LOG.error("%s", error)
        except Exception as error:
            LOG.error("Check failed (%s).", type(error).__name__)
        return 1


def main():
    if sys.argv[1:] == ["--watch"]:
        return watch()
    if sys.argv[1:] == ["--check"]:
        print(f"Current quota windows: {len(read_windows())}")
        return 0
    from interface import show_settings
    return show_settings()


if __name__ == "__main__":
    sys.exit(main())
