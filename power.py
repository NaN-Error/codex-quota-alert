"""Windows power capabilities and user-selected power requests."""

import ctypes
import os
from pathlib import Path
import subprocess

import win32api
import win32con
import win32security

from services import AlertError


LABELS = {"none": "Do nothing", "sleep": "Sleep", "hibernate": "Hibernate", "shutdown": "Shut down"}


class PowerCapabilities(ctypes.Structure):
    """Windows 10+ SYSTEM_POWER_CAPABILITIES, grouped around fields used below."""

    _fields_ = [
        ("buttons", ctypes.c_ubyte * 3),
        ("system_s1", ctypes.c_ubyte),
        ("system_s2", ctypes.c_ubyte),
        ("system_s3", ctypes.c_ubyte),
        ("system_s4", ctypes.c_ubyte),
        ("system_s5", ctypes.c_ubyte),
        ("hiber_file_present", ctypes.c_ubyte),
        ("wake_throttle_and_alarm", ctypes.c_ubyte * 11),
        ("modern_standby", ctypes.c_ubyte),
        ("disk_spin_down", ctypes.c_ubyte),
        ("hiber_file_type", ctypes.c_ubyte),
        ("connectivity_reserved_and_battery", ctypes.c_ubyte * 9),
        ("battery_scales_and_wake_states", ctypes.c_uint32 * 11),
    ]


def available_actions():
    available = {"none", "shutdown"}
    power = ctypes.WinDLL("powrprof", use_last_error=True)
    caps = PowerCapabilities()
    get_caps = power.GetPwrCapabilities
    get_caps.argtypes = [ctypes.POINTER(PowerCapabilities)]
    get_caps.restype = ctypes.c_ubyte
    if get_caps(ctypes.byref(caps)):
        if caps.modern_standby or caps.system_s1 or caps.system_s2 or caps.system_s3:
            available.add("sleep")
        # A reduced hibernation file supports Fast Startup only.
        if caps.system_s4 and caps.hiber_file_present and caps.hiber_file_type == 2:
            available.add("hibernate")
    return available


def request_power(action):
    if action == "none" or action not in available_actions():
        raise AlertError("The selected power action is unavailable in Windows.")
    if action == "shutdown":
        # The countdown has already elapsed. A positive /t would imply /f.
        shutdown = Path(os.environ["SystemRoot"]) / "System32" / "shutdown.exe"
        subprocess.run([str(shutdown), "/s", "/t", "0"], check=True, timeout=15,
                       creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True)
        return

    rights = win32con.TOKEN_ADJUST_PRIVILEGES | win32con.TOKEN_QUERY
    privilege = win32security.LookupPrivilegeValue(None, "SeShutdownPrivilege")
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), rights)
    try:
        previous = win32security.AdjustTokenPrivileges(
            token, False, [(privilege, win32con.SE_PRIVILEGE_ENABLED)]
        )
        try:
            suspend = ctypes.WinDLL("powrprof", use_last_error=True).SetSuspendState
            suspend.argtypes = [ctypes.c_ubyte] * 3
            suspend.restype = ctypes.c_ubyte
            if not suspend(action == "hibernate", False, False):
                raise AlertError("Windows declined the requested power action.")
        finally:
            win32security.AdjustTokenPrivileges(token, False, previous)
    finally:
        token.Close()
