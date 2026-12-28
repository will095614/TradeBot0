"""How large the window is and where it stands, and how it comes back from full screen.

Sizes are in the pixels of the page. Windows shows them larger on many screens: at 125%, which it suggests for most
full HD laptops, a window for 1540x940 of them takes 1925x1175 of the 1920x1080 there are.
"""
from __future__ import annotations

from ctypes import wintypes
from typing import Any, Dict, NamedTuple, Optional
import ctypes
import logging

logger = logging.getLogger(__name__)

WANTED, SMALLEST = (1540, 940), (960, 640)
SHARE = 0.9  # of the screen that the window takes at most, so that it can be told from a maximized one
_NEAREST_MONITOR = 2


class Room(NamedTuple):
    """The part of a screen that windows can have: all but the taskbar."""

    left: int
    top: int
    width: int
    height: int


def that_fits(room: Room) -> Dict[str, Any]:
    """Where the window stands and how large it is while it is not maximized, and the smallest it can be made there."""
    smallest = (min(SMALLEST[0], room.width), min(SMALLEST[1], room.height))
    width, height = (max(least, min(wanted, int(there * SHARE))) for least, wanted, there in zip(smallest, WANTED, room[2:]))
    return {
        "x": room.left + (room.width - width) // 2, "y": room.top + (room.height - height) // 2,
        "width": width, "height": height, "min_size": smallest,
    }


class _Monitor(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("whole", wintypes.RECT), ("free", wintypes.RECT), ("flags", wintypes.DWORD)]


def room_on_screen() -> Room:
    """The room on the screen with the pointer: there somebody has just started the app. When Windows does not say, a
    screen that is large enough."""
    try:
        user32 = ctypes.WinDLL("user32")
        user32.MonitorFromPoint.argtypes, user32.MonitorFromPoint.restype = [wintypes.POINT, wintypes.DWORD], wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
        user32.SetProcessDPIAware()  # as pywebview does for its window: from then on Windows counts in the pixels of the screen
        pointer, screen = wintypes.POINT(), _Monitor(size=ctypes.sizeof(_Monitor))
        user32.GetCursorPos(ctypes.byref(pointer))
        if user32.GetMonitorInfoW(user32.MonitorFromPoint(pointer, _NEAREST_MONITOR), ctypes.byref(screen)):
            free, scale = screen.free, user32.GetDpiForSystem() / 96
            return Room(*(int(v / scale) for v in (free.left, free.top, free.right - free.left, free.bottom - free.top)))
    except (AttributeError, OSError) as e:
        logger.warning("The size of the screen is not known: %s", type(e).__name__)
    return Room(0, 0, 2048, 1104)


class Placement(ctypes.Structure):
    """What Windows knows about a window: whether it is maximized, and where it goes when it no longer is."""

    _fields_ = [
        ("length", wintypes.UINT), ("flags", wintypes.UINT), ("shown", wintypes.UINT),
        ("minimized", wintypes.POINT), ("maximized", wintypes.POINT), ("normal", wintypes.RECT),
    ]


def placement(handle: int) -> Optional[Placement]:
    """How the window with this handle is now. None when Windows does not say."""
    now = Placement(length=ctypes.sizeof(Placement))
    return now if ctypes.windll.user32.GetWindowPlacement(wintypes.HWND(handle), ctypes.byref(now)) else None


def put_back(handle: int, before: Placement) -> None:
    """Puts the window back to how it was."""
    ctypes.windll.user32.SetWindowPlacement(wintypes.HWND(handle), ctypes.byref(before))
