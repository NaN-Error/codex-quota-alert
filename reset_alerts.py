"""Compare successive quota readings. Codex does not report the reason for a refill."""

from hashlib import sha256
import json


# Leave a margin around the reported boundary and skip early guesses after
# missed checks. The normal polling interval is ten minutes or less.
BOUNDARY_MARGIN = 60
MAX_EARLY_GAP = 15 * 60

TITLES = {
    "scheduled": "Codex usage refreshed on schedule",
    "global": "Possible global reset detected",
}


def fingerprint(values):
    # Only equality matters. Keep account and credit identifiers out of state.
    return sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def banked_balance(summary):
    """A matching count alone cannot rule out a redemption plus a new grant."""
    if not isinstance(summary, dict):
        return None
    count = summary.get("availableCount")
    if type(count) is not int or count < 0:
        return None
    credits = summary.get("credits")
    if count == 0 and credits is None:
        credits = []
    if not isinstance(credits, list) or len(credits) != count:
        return None
    ids = set()
    for credit in credits:
        if not isinstance(credit, dict) or credit.get("status") != "available":
            return None
        identifier = credit.get("id")
        if not isinstance(identifier, str) or not identifier:
            return None
        ids.add(identifier)
    return fingerprint(sorted(ids)) if len(ids) == count else None


def snapshot(windows, result, now):
    account = result.get("accountId")
    if not account:
        return None
    bucket = (result.get("rateLimitsByLimitId") or {}).get("codex") or result.get("rateLimits") or {}
    credits = result.get("rateLimitResetCredits")
    count = credits.get("availableCount") if isinstance(credits, dict) else None
    return {
        "account": fingerprint([account, bucket.get("planType")]),
        "at": now,
        "banked": banked_balance(credits),
        "banked_count": count if type(count) is int else None,
        "windows": {
            w.slot: {"minutes": w.minutes, "remaining": w.remaining, "reset": w.reset}
            for w in windows if w.minutes
        },
    }


def classify(old, new, before, current):
    previous_end = old["reset"]
    now = current["at"]
    if (previous_end is None or old["minutes"] != new["minutes"] or new["remaining"] <= old["remaining"]
            or not before["at"] < now or previous_end <= before["at"]):
        return None
    # A changed inventory may mean a banked reset, even near a scheduled
    # boundary. Do not guess across a grant, expiration or redemption.
    if before["banked"] != current["banked"] or before["banked_count"] != current["banked_count"]:
        return None
    if previous_end <= now:
        # A fresh, unused allowance may have no next deadline yet.
        if new["reset"] is None:
            return "scheduled" if new["remaining"] == 100 else None
        if new["reset"] > previous_end:
            return "scheduled"
        return None

    if (new["reset"] is None or before["banked"] is None or now - before["at"] > MAX_EARLY_GAP
            or previous_end - now <= BOUNDARY_MARGIN):
        return None
    # A timestamp shift alone is not a reset. Allow a little usage between
    # checks if the refresh time also advanced and the recovery was substantial.
    gain = new["remaining"] - old["remaining"]
    if new["remaining"] == 100 or (new["remaining"] >= 95 and gain >= 5 and new["reset"] > previous_end):
        return "global"
    return None


def observe(windows, result, now, settings, state):
    """Update the baseline and prepare one message containing all eligible resets."""
    before = state.get("reset_watch")
    current = snapshot(windows, result, now)
    state["reset_watch"] = current
    if (not current or not before or current["account"] != before["account"]
            or not settings.get("token") or not settings.get("chat_id")):
        state.pop("pending_resets", None)
        return None

    # Keep undelivered events across watcher restarts. Discard them when
    # disabled, superseded or expired, and never replay a delivered reset.
    pending = state.pop("pending_resets", {})
    for slot, event in list(pending.items()):
        if event["end"] <= now or not settings.get("notify_" + event["kind"], True):
            del pending[slot]
    for window in windows:
        slot = window.slot
        old = before["windows"].get(slot)
        new = current["windows"].get(slot)
        if not old or not new or old["minutes"] != new["minutes"]:
            continue
        if new["reset"] and old.get("reported_end") == new["reset"]:
            new["reported_end"] = new["reset"]
            continue
        kind = classify(old, new, before, current)
        if not kind or not settings.get("notify_" + kind, True):
            continue
        if kind == "global":
            new["reported_end"] = new["reset"]
        pending[slot] = {
            "kind": kind, "end": new["reset"] or now + new["minutes"] * 60,
            "text": f"{window.label}: {old['remaining']:g}% → {window.percent} remaining. {window.reset_text}.",
        }
    if not pending:
        return None
    state["pending_resets"] = pending
    sections = []
    for kind, title in TITLES.items():
        lines = [event["text"] for event in pending.values() if event["kind"] == kind]
        if lines:
            sections.append("\n".join([title, *lines]))
    return "\n\n".join(sections)
