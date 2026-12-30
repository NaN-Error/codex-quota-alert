import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


APP = Path(os.environ["LOCALAPPDATA"]) / "CodexQuotaAlert"
SETTINGS = APP / "settings.json"
STATE = APP / "sent-alerts.json"
CODEX_LOCATION = APP / "codex-location.json"


class AlertError(Exception):
    pass


class DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def protect(data, decrypt=False):
    """Use Windows DPAPI with the current Windows user's credentials."""
    buffer = ctypes.create_string_buffer(data)
    source = DataBlob(len(data), ctypes.addressof(buffer))
    result = DataBlob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    release = ctypes.WinDLL("kernel32").LocalFree
    release.argtypes = (ctypes.c_void_p,)
    release.restype = ctypes.c_void_p
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    operation.argtypes = (
        ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
    )
    operation.restype = wintypes.BOOL
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise AlertError("Windows could not access the Telegram token for this user.")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        release(result.data)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.stem, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def threshold_changed(settings, state):
    # A missing revision means the original, pre-upgrade threshold. Keep any
    # successful alerts already recorded by earlier versions of the watcher.
    return settings.get("alert_revision", 0) != state.get("alert_revision", 0)


def alert_sent(window, settings, state):
    return (not threshold_changed(settings, state)
            and window.slot in state and state[window.slot] == window.reset)


def telegram(token, method, **params):
    request = Request(
        f"https://api.telegram.org/bot{token}/{method}",
        json.dumps(params).encode("utf-8"),
        {"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=8) as response:
            reply = json.load(response)
    except HTTPError as error:
        if error.code in (401, 404):
            raise AlertError("Telegram rejected the token. Check the token from BotFather.") from None
        if error.code == 409:
            raise AlertError("Telegram reports another service is using this bot. Use a dedicated bot.") from None
        raise AlertError(f"Telegram returned HTTP {error.code}. Please try again.") from None
    except (URLError, TimeoutError, ValueError):
        raise AlertError("Could not reach Telegram. Check your connection and try again.") from None
    if not reply.get("ok"):
        raise AlertError("Telegram did not accept the request. Please try again.")
    return reply["result"]


def send_message(token, chat_id, message):
    telegram(token, "sendMessage", chat_id=chat_id, text=message, allow_paid_broadcast=False)


def notify(settings, message):
    token = protect(bytes.fromhex(settings["token"]), decrypt=True).decode("utf-8")
    send_message(token, settings["chat_id"], message)


def find_bot(token):
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{15,}", token):
        raise AlertError("Paste the full token from BotFather, including the colon.")
    username = telegram(token, "getMe").get("username", "")
    if not re.fullmatch(r"[A-Za-z0-9_]+", username):
        raise AlertError("Telegram did not provide a bot username.")
    return username, secrets.token_urlsafe(15)


def pair_bot(token, username, code):
    # Only the private chat that received this local, random challenge can pair.
    updates = telegram(token, "getUpdates", timeout=0, limit=100, allowed_updates=["message"])
    for update in reversed(updates):
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        if chat.get("type") != "private" or chat.get("id") != (message.get("from") or {}).get("id"):
            continue
        if message.get("text", "").strip() not in (f"/start {code}", f"/start@{username} {code}"):
            continue
        encrypted = protect(token.encode("utf-8")).hex()
        send_message(token, chat["id"], "Codex Alerts is connected. Your test message arrived.")
        return {"token": encrypted, "chat_id": chat["id"], "bot_username": username}
    raise AlertError("Open the QR link and tap Start, or send the exact /start line to your bot. Then try again.")


def codex_executable():
    executable = shutil.which("codex.exe")
    if executable:
        return executable

    try:
        saved = read_json(CODEX_LOCATION)
        cached_path = saved.get("path") if isinstance(saved, dict) else None
        if isinstance(cached_path, str) and Path(cached_path).is_file():
            return cached_path
    except (OSError, ValueError):
        pass

    try:
        install_location = subprocess.run(
            [r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
             "-NoProfile", "-Command",
             "Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1 -ExpandProperty InstallLocation"],
            text=True, capture_output=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout.strip()
    except subprocess.TimeoutExpired:
        raise AlertError("Windows timed out while locating the Codex executable.") from None

    executable = Path(install_location) / "app" / "resources" / "codex.exe"
    if not install_location or not executable.is_file():
        raise AlertError("Windows could not find the Codex executable.")
    try:
        write_json(CODEX_LOCATION, {"path": str(executable)})
    except OSError:
        pass
    return str(executable)


def read_rate_limits():
    with subprocess.Popen(
        [codex_executable(), "app-server", "--listen", "stdio://"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
    ) as server:
        messages = queue.Queue()

        def read_output():
            for line in server.stdout:
                try:
                    messages.put(json.loads(line))
                except ValueError:
                    continue
            messages.put(None)

        reader = threading.Thread(target=read_output, daemon=True)
        reader.start()
        deadline = time.monotonic() + 35

        def send(method, request_id=None, params=None):
            message = {"method": method}
            if request_id is not None:
                message["id"] = request_id
            if params is not None:
                message["params"] = params
            server.stdin.write(json.dumps(message) + "\n")
            server.stdin.flush()

        def read_reply(request_id):
            while True:
                response = messages.get(timeout=max(0, deadline - time.monotonic()))
                if response is None:
                    raise AlertError("The Codex App Server closed before returning usage.")
                if isinstance(response, dict) and response.get("id") == request_id:
                    if "result" not in response:
                        raise AlertError("Codex could not read account usage. Check your Codex sign-in.")
                    return response["result"]

        try:
            send("initialize", 1, {"clientInfo": {"name": "codex_quota_alert", "version": "2.0.0"}})
            read_reply(1)
            send("initialized")
            send("account/rateLimits/read", 2)
            return read_reply(2)
        except queue.Empty:
            raise AlertError("Codex did not return account usage within 35 seconds.") from None
        finally:
            if server.poll() is None:
                server.kill()
            reader.join(timeout=3)
