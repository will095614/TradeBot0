"""What the user has copied. The window has no menu of the right mouse button, so the page offers a button to paste."""
from __future__ import annotations

import ctypes
import logging
import sys
import time
from ctypes import wintypes

logger = logging.getLogger(__name__)

UNICODE_TEXT = 13  # CF_UNICODETEXT
TRIES, WAIT_SEC = 5, 0.03  # another program may have it open at this moment


def text() -> str:
    """The text in the clipboard, "" when there is none."""
    if sys.platform != "win32":
        return ""
    user32, kernel32 = (ctypes.WinDLL(name, use_last_error=True) for name in ("user32", "kernel32"))
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.GetClipboardData.argtypes, user32.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
    kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = [wintypes.HGLOBAL], ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalSize.argtypes, kernel32.GlobalSize.restype = [wintypes.HGLOBAL], ctypes.c_size_t
    for _ in range(TRIES):
        if user32.OpenClipboard(None):
            break
        time.sleep(WAIT_SEC)
    else:
        logger.info("The clipboard is in use by another program")
        return ""
    try:
        handle = user32.GetClipboardData(UNICODE_TEXT)
        place = kernel32.GlobalLock(handle) if handle else None
        if not place:
            return ""
        try:
            return ctypes.string_at(place, kernel32.GlobalSize(handle)).decode("utf-16-le", "replace").split("\0", 1)[0]
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
