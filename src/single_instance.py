"""One running copy of TradeBot0 per Windows user session.

Two copies would write the same database and settings file and overwrite each
other's session. The installer waits on the same mutex (``AppMutex`` in
TradeBot0.iss) so it never replaces files that are in use.
"""
from __future__ import annotations

import logging
import sys
from typing import Optional

logger = logging.getLogger(__name__)

MUTEX_NAME = "TradeBot0.QuantArena.Running"
_ERROR_ALREADY_EXISTS = 183
_SW_RESTORE = 9
_TOPMOST, _NOT_TOPMOST = -1, -2
_NO_MOVE_NO_SIZE = 0x0003

# Held until the process exits; Windows releases it even after a crash.
_mutex_handle: Optional[int] = None


def claim(name: str = MUTEX_NAME) -> bool:
    """True when this is the only copy running. Never blocks startup on an error."""
    global _mutex_handle
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.CreateMutexW(None, False, name)
        already_running = ctypes.get_last_error() == _ERROR_ALREADY_EXISTS
        if handle and already_running:
            kernel32.CloseHandle(handle)
            return False
        _mutex_handle = handle
    except Exception as exc:
        logger.debug("Single-instance check skipped: %s", exc)
    return True


def bring_to_front(title_prefix: str = "TradeBot0 V") -> bool:
    """Puts the TradeBot0 window over all others, once: any other can cover it again."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
        for fn in ("GetWindowTextW", "GetClassNameW"):
            getattr(user32, fn).argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        for fn in ("IsWindowVisible", "IsIconic", "SetForegroundWindow"):
            getattr(user32, fn).argtypes = [wintypes.HWND]
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
        found: list[int] = []

        def visit(hwnd, _):
            title, cls = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(128)
            user32.GetWindowTextW(hwnd, title, 128)
            user32.GetClassNameW(hwnd, cls, 128)
            # The class check skips File Explorer windows opened on a TradeBot0 folder.
            if title.value.startswith(title_prefix) and cls.value.startswith("WindowsForms") and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
                return False
            return True

        user32.EnumWindows(enum_proc(visit), 0)
        if not found:
            return False
        if user32.IsIconic(found[0]):
            user32.ShowWindow(found[0], _SW_RESTORE)
        for place in (_TOPMOST, _NOT_TOPMOST):
            user32.SetWindowPos(found[0], place, 0, 0, 0, 0, _NO_MOVE_NO_SIZE)
        return bool(user32.SetForegroundWindow(found[0]))
    except Exception as exc:
        logger.debug("Could not bring the window to the front: %s", exc)
        return False
