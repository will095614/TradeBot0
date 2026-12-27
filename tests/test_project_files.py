"""What must hold between the files of the project: versions, pictures, packaging, and what stays out of git."""
from pathlib import Path
from types import ModuleType
import ctypes
import importlib.metadata
import os
import re
import shutil
import struct
import subprocess
import sys

import pytest

from src.data import ws_feed
from src.gui.dashboard import close_native_splash
from src.intelligence import gemini_client
from src.intelligence.ingestion import FEED_REGISTRY
from src.version import APP_VERSION

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "src/gui/assets"


def text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_the_version_is_the_same_everywhere():
    """src/version.py decides; the installer and the download links follow it."""
    assert f'#define MyAppVersion "{APP_VERSION}"' in text("TradeBot0.iss")
    assert f"VersionInfoVersion={APP_VERSION[1:]}\n" in text("TradeBot0.iss")
    links = re.findall(r"TradeBot0Setup-(V[\d.]+)\.exe", text("README.md"))
    assert links and set(links) == {APP_VERSION}


def test_the_docs_are_english():
    for name in ("README.md", "PRIVACY.md", "TERMS.md", "THIRD_PARTY_LICENSES.md", "CLAUDE.md"):
        assert not re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", text(name)), name


def test_the_privacy_policy_names_every_address_the_app_talks_to():
    hosts = lambda words: set(re.findall(r"(?:https|wss)://([\w.-]+)", words))  # noqa: E731
    used = hosts(" ".join([*ws_feed.URLS, gemini_client.BASE_URL, *(entry["url"] for entry in FEED_REGISTRY), text("src/data/quotes.py"), text("src/data/history.py")]))
    named = hosts(text("PRIVACY.md")) - {"github.com", "aistudio.google.com"}  # opened in the browser, or by the Android app
    assert named == used and len(used) > 20


def test_what_belongs_to_this_pc_never_gets_into_git():
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not there")
    private = ["data/system_config.json", "data/arena_history.db", "data/arena_history.db-wal", "data/logs/tradebot0.log", ".env"]
    ignored = subprocess.run([git, "check-ignore", *private], cwd=ROOT, capture_output=True, text=True, timeout=60).stdout.split()
    assert ignored == private
    assert subprocess.run([git, "ls-files", "data", "logs", ".env"], cwd=ROOT, capture_output=True, text=True, timeout=60).stdout == ""


def test_requirements_name_what_is_used():
    wanted = dict(re.findall(r"^([\w-]+)==(\S+)$", text("requirements.txt"), re.M))
    assert {name: importlib.metadata.version(name) for name in wanted} == wanted
    code = "\n".join(p.read_text(encoding="utf-8") for folder in ("src", "tests", "scripts") for p in (ROOT / folder).rglob("*.py")) + text("main.py") + text("build_exe.ps1")
    imported = {"pywebview": "import webview", "pyinstaller": "-m PyInstaller"}
    for name in wanted:
        assert imported.get(name, f"{name}") in code, f"{name} is not used any more"
    windows = text("THIRD_PARTY_LICENSES.md").split("## 2. Windows", 1)[1].split("## 3.", 1)[0]
    shipped = {name: version for name, version in re.findall(r"^\| `([\w-]+)` \| `(\S+)` \|", windows, re.M)}
    assert {name: importlib.metadata.version(name) for name in shipped} == shipped
    assert {name for name in wanted if name not in ("pytest", "playwright")} <= set(shipped) and "aiohttp" not in shipped


# --- Pictures ------------------------------------------------------------------------------


def test_the_icon_is_sharp_at_every_size():
    raw = (ASSETS / "app_icon.ico").read_bytes()
    reserved, kind, count = struct.unpack("<HHH", raw[:6])
    sizes = {raw[6 + i * 16] or 256 for i in range(count)}
    assert (reserved, kind) == (0, 1) and {16, 20, 24, 30, 32, 40, 48, 60, 64, 128, 256} <= sizes  # 20, 30, 40 and 60: at 125%
    for size in (16, 32, 256):
        icon = ctypes.windll.user32.LoadImageW(None, str(ASSETS / "app_icon.ico"), 1, size, size, 0x0010)
        assert icon and ctypes.windll.user32.DestroyIcon(icon)


def test_the_pictures_have_the_form_windows_needs():
    def png(name):
        raw = (ASSETS / name).read_bytes()
        assert raw[:8] == b"\x89PNG\r\n\x1a\n"
        return (*struct.unpack(">II", raw[16:24]), raw[25])

    assert png("app_icon.png") == (256, 256, 6)
    width, height, kind = png("splash_logo.png")
    assert width <= 760 and height <= 480 and kind == 2  # without transparency, or Windows draws a fringe around it


# --- Starting and packaging -------------------------------------------------------------------


def test_packaging_uses_the_pictures_and_tells_the_user():
    spec, installer = text("TradeBot0_Arena.spec"), text("TradeBot0.iss")
    assert "icon=['src/gui/assets/app_icon.ico']" in spec and "'src/gui/assets/splash_logo.png'" in spec and "TradeBot0_Arena.spec" in text("build_exe.ps1")
    assert "SetupIconFile=src\\gui\\assets\\app_icon.ico" in installer
    launch = installer.split("[Run]", 1)[1].split("[", 1)[0]
    assert r'Filename: "{app}\{#MyAppExeName}"' in launch and "postinstall" in launch and "unchecked" not in launch.lower()
    assert "SetCurrentProcessExplicitAppUserModelID(APP_ID)" in text("main.py")  # one button in the taskbar


def test_the_picture_at_the_start_goes_away(monkeypatch):
    close_native_splash()  # from source there is none
    closed, splash = [], ModuleType("pyi_splash")
    splash.close = lambda: closed.append(1)
    monkeypatch.setitem(sys.modules, "pyi_splash", splash)
    close_native_splash()
    assert closed == [1]


def test_the_app_starts_light():
    """Neither packages nobody needs, nor the 32 MB for each processor core that numpy would reserve."""
    code = (
        "import ctypes, sys, main\n"
        "from ctypes import wintypes as w\n"
        "unwanted = {'pandas', 'aiohttp', 'asyncio', 'PIL', 'matplotlib', 'webview'} & set(sys.modules)\n"
        "assert not unwanted, unwanted\n"
        "class M(ctypes.Structure): _fields_ = [('cb', w.DWORD), ('pf', w.DWORD)] + [(n, ctypes.c_size_t) for n in 'abcdefghi']\n"
        "k = ctypes.WinDLL('kernel32'); p = ctypes.WinDLL('psapi'); k.GetCurrentProcess.restype = w.HANDLE\n"
        "p.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(M), w.DWORD]; m = M(); m.cb = ctypes.sizeof(m)\n"
        "assert p.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(m), m.cb); print('MB', m.i // 2**20)\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-1500:]
    assert int(out.stdout.split()[-1]) < 150


def test_the_self_test_passes_and_keeps_to_its_folder(tmp_path):
    env = {**os.environ, "TRADEBOT0_DATA_DIR": str(tmp_path / "saved")}
    out = subprocess.run([sys.executable, "main.py", "--self-test"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and "SELF_TEST_OK" in out.stdout, out.stderr[-1500:]
    assert (tmp_path / "saved/data/arena_history.db").is_file()


def test_the_start_menu_for_developers_is_a_batch_file_windows_can_read():
    raw = (ROOT / "dev_test.bat").read_bytes()
    assert raw.isascii() and b"\n" not in raw.replace(b"\r\n", b"")
    for command in ("gui", "self-test", "cli", "evolve", "pytest"):
        assert f'if "%TASK%"=="{command}"'.encode() in raw, command
