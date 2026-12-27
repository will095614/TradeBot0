"""Runs a command on a desktop of its own, so its windows never show up in front of the user.

    .venv\\Scripts\\python.exe scripts\\run_out_of_sight.py SECONDS COMMAND [ARGUMENTS...]

Windows gives every desktop its own windows and focus. Programs the command starts stay
there too, and can be driven as usual, for example through a browser debugging port.
The command is stopped after SECONDS. The exit code is that of the command.
"""
from __future__ import annotations

import ctypes
import msvcrt
import subprocess
import sys
from ctypes import wintypes as w

NEW_DESKTOP = "TradeBot0.OutOfSight"
GENERIC_ALL = 0x10000000
USE_STD_HANDLES = 0x100
BELOW_NORMAL_PRIORITY = 0x4000
NO_CONSOLE_WINDOW = 0x8000000
INHERIT = 1


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("size", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
        *((name, w.DWORD) for name in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")),
        ("show", w.WORD), ("reserved_size", w.WORD), ("reserved_data", ctypes.c_void_p),
        ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE),
    ]


class ProcessInfo(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("thread_id", w.DWORD)]


def run(seconds: float, command: list[str]) -> int:
    """Runs the command to its end, or stops it with everything it started."""
    user32, kernel32 = (ctypes.WinDLL(name, use_last_error=True) for name in ("user32", "kernel32"))
    user32.CreateDesktopW.restype = w.HANDLE
    user32.CreateDesktopW.argtypes = [w.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p]
    kernel32.CreateProcessW.argtypes = [
        w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR,
        ctypes.c_void_p, ctypes.c_void_p,
    ]
    kernel32.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.c_void_p]
    kernel32.SetHandleInformation.argtypes = [w.HANDLE, w.DWORD, w.DWORD]

    if not user32.CreateDesktopW(NEW_DESKTOP, None, None, 0, GENERIC_ALL, None):
        raise ctypes.WinError(ctypes.get_last_error())
    out, err = (msvcrt.get_osfhandle(stream.fileno()) for stream in (sys.stdout, sys.stderr))
    for handle in (out, err):
        kernel32.SetHandleInformation(handle, INHERIT, INHERIT)
    start = StartupInfo(size=ctypes.sizeof(StartupInfo), desktop=NEW_DESKTOP, flags=USE_STD_HANDLES, stdout=out, stderr=err)
    info, line = ProcessInfo(), ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
    if not kernel32.CreateProcessW(
        None, line, None, None, True, BELOW_NORMAL_PRIORITY | NO_CONSOLE_WINDOW, None, None, ctypes.byref(start), ctypes.byref(info)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    if kernel32.WaitForSingleObject(info.process, int(seconds * 1000)) != 0:
        print(f"Stopped after {seconds:g} seconds", file=sys.stderr)
        subprocess.run(["taskkill", "/PID", str(info.pid), "/T", "/F"], capture_output=True)
    code = w.DWORD()
    kernel32.GetExitCodeProcess(info.process, ctypes.byref(code))
    return code.value


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    sys.exit(min(run(float(sys.argv[1]), sys.argv[2:]), 255))
