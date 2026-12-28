"""The Windows installer, exercised for real but fully isolated.

The lifecycle tests compile a trial build of TradeBot0.iss (see TestRoot there) around
a few dummy files. It has its own app ID, data folder, and "old version", so nothing
here can touch a TradeBot0 that is installed on this computer.
"""
from __future__ import annotations

import contextlib
import importlib.util
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ISS = (ROOT / "TradeBot0.iss").read_text(encoding="utf-8")
ISCC = next(
    (p for p in (
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Inno Setup 6/ISCC.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6/ISCC.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6/ISCC.exe",
    ) if p.is_file()),
    None,
)
UNINSTALL_ROOT = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
TEST_KEY = UNINSTALL_ROOT + r"\{7E57A000-0000-4000-8000-7B0757E57001}_is1"
LEGACY_KEY = UNINSTALL_ROOT + r"\{7E57A000-0000-4000-8000-7B0757E57002}_is1"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]

needs_inno = pytest.mark.skipif(
    sys.platform != "win32" or ISCC is None, reason="Inno Setup 6 is not installed"
)


# --- Static contracts ---------------------------------------------------------

def test_installer_shows_the_current_terms():
    """installer/terms.rtf is generated; rerun scripts/build_installer_assets.py if this fails."""
    spec = importlib.util.spec_from_file_location("assets", ROOT / "scripts/build_installer_assets.py")
    assets = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(assets)
    expected = assets.terms_rtf((ROOT / "TERMS.md").read_text(encoding="utf-8"))
    shown = (ROOT / "installer/terms.rtf").read_text(encoding="ascii")  # either line ending is fine
    assert shown == expected.replace("\r\n", "\n")
    assert r"InfoBeforeFile=installer\terms.rtf" in ISS


def test_the_terms_have_the_same_hash_on_every_pc():
    """Else an update says that the terms changed when only the ends of their lines did."""
    assert "#define TermsHash GetSHA256OfFile(\"TERMS.md\")" in ISS
    assert b"\r" not in (ROOT / "TERMS.md").read_bytes()
    assert "TERMS.md text eol=lf" in (ROOT / ".gitattributes").read_text(encoding="utf-8")


def test_installer_packages_what_the_spec_builds():
    spec = (ROOT / "TradeBot0_Arena.spec").read_text(encoding="utf-8")
    assert spec.count("name='TradeBot0_Arena'") == 2  # the exe and its folder
    assert r'#define SourceDir "dist\TradeBot0_Arena"' in ISS
    assert '#define MyAppExeName "TradeBot0_Arena.exe"' in ISS


def test_installer_and_app_agree_on_the_running_signal():
    from src.single_instance import MUTEX_NAME

    assert f'#define RunningMutex "{MUTEX_NAME}"' in ISS
    assert "AppMutex={#RunningMutex}" in ISS


def test_trial_build_shares_nothing_with_a_real_install():
    trial, real = re.search(r"#ifdef TestRoot(.*?)#else(.*?)#endif", ISS, re.S).groups()
    names = lambda block: dict(re.findall(r"#define (\w+) (.+?)\r?\n", block))
    trial, real = names(trial), names(real)
    assert trial.keys() == real.keys()
    assert all(trial[name] != real[name] for name in real)


def test_setup_window_is_told_everything_it_asks_for():
    """TradeBot0.iss writes the facts; the page and its window read them by name."""
    told = set(re.findall(r"'(\w+)=", ISS.split("Facts := [")[1].split("];")[0]))
    window = ROOT / "installer/window"
    page = set(re.findall(r"SETUP\.(\w+)", (window / "setup.js").read_text(encoding="utf-8")))
    host = set(re.findall(r'info\["(\w+)"\]', (window / "SetupWindow.cs").read_text(encoding="utf-8")))
    assert page - {"TERMS", "language"} <= told  # the window adds the texts of the terms and the language of the app itself
    assert host <= told
    assert told <= page | host


# --- Lifecycle ----------------------------------------------------------------

def _registry(key: str, name: str) -> str | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def _delete_key(key: str) -> None:
    import winreg

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except OSError:
        pass


@pytest.fixture(scope="module")
def setup_exe(tmp_path_factory):
    root = tmp_path_factory.mktemp("installer")
    (root / "app/_internal").mkdir(parents=True)
    (root / "app/TradeBot0_Arena.exe").write_bytes(b"placeholder")
    (root / "app/_internal/current.dll").write_bytes(b"new")
    done = subprocess.run(
        [str(ISCC), "/Q", f"/DTestRoot={root}", f"/O{root}", "/Fsetup", str(ROOT / "TradeBot0.iss")],
        capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Warning" not in done.stdout + done.stderr
    return root / "setup.exe"


@pytest.fixture
def machine(setup_exe):
    """A clean slate before and after each test."""
    root = setup_exe.parent
    app, data = root / "installed", root / "userdata"

    def install(tasks: str | None = "!desktopicon") -> int:
        """Runs Setup silently. tasks=None leaves the choice of shortcuts to Setup."""
        choice = [] if tasks is None else [f"/MERGETASKS={tasks}"]
        return subprocess.run([str(setup_exe), *SILENT, f"/DIR={app}", *choice], timeout=60).returncode

    def uninstall() -> int:
        code = subprocess.run([str(app / "unins000.exe"), *SILENT], timeout=60).returncode
        for _ in range(50):  # the uninstaller finishes from a temporary copy of itself
            if not (app / "unins000.exe").exists():
                break
            time.sleep(0.1)
        return code

    shutil.rmtree(data, ignore_errors=True)
    data.mkdir()
    (data / "arena.db").write_text("history")
    _delete_key(TEST_KEY)
    yield type("Machine", (), dict(app=app, data=data, root=root, install=staticmethod(install), uninstall=staticmethod(uninstall)))
    if (app / "unins000.exe").exists():
        uninstall()
    shutil.rmtree(app, ignore_errors=True)
    _delete_key(TEST_KEY)
    _delete_key(LEGACY_KEY)


@needs_inno
def test_install_update_uninstall_keeps_user_data(machine):
    assert machine.install() == 0
    assert (machine.app / "TradeBot0_Arena.exe").exists()
    assert (machine.app / "PRIVACY.md").exists()
    assert _registry(TEST_KEY, "DisplayVersion") == re.search(r'MyAppVersion "V(.+?)"', ISS)[1]

    # A library left over from an older version must not survive an update.
    (machine.app / "_internal/stale.dll").write_bytes(b"old")
    assert machine.install() == 0
    assert (machine.app / "_internal/current.dll").exists()
    assert not (machine.app / "_internal/stale.dll").exists()

    (machine.root / "cache/window").mkdir(parents=True)  # what the app's window keeps for the next start
    assert machine.uninstall() == 0
    assert not (machine.root / "cache").exists()
    assert not (machine.app / "TradeBot0_Arena.exe").exists()
    assert _registry(TEST_KEY, "DisplayVersion") is None
    assert (machine.data / "arena.db").read_text() == "history"


@needs_inno
def test_installing_into_a_shared_folder_leaves_its_files_alone(machine):
    """_internal is a common name: another program's copy must not be cleared."""
    other = machine.app / "_internal/other_program.dll"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"not ours")
    assert machine.install() == 0
    assert other.exists()


def _register_old_version(machine, script: str) -> None:
    """Pretends version 3.3.0 is installed for all users, without a desktop shortcut."""
    import winreg

    uninstaller = machine.root / "old uninstaller.cmd"
    uninstaller.write_text("@echo off\n" + script, encoding="ascii")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, LEGACY_KEY) as key:
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, "V3.3.0")
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstaller}"')
        winreg.SetValueEx(key, "Inno Setup: Selected Tasks", 0, winreg.REG_SZ, "")


@needs_inno
def test_old_all_users_version_is_removed_silently_first(machine):
    called = machine.root / "called.txt"
    _register_old_version(machine, f'echo %*>"{called}"\nreg delete "HKCU\\{LEGACY_KEY}" /f >nul\n')
    assert machine.install(tasks=None) == 0
    # Silent matters: only then does the old uninstaller leave user data alone.
    assert called.read_text().split() == SILENT
    # The old version had no desktop shortcut: neither this update nor the next may add one.
    assert _registry(TEST_KEY, "Inno Setup: Deselected Tasks") == "desktopicon"
    assert machine.install(tasks=None) == 0
    assert _registry(TEST_KEY, "Inno Setup: Deselected Tasks") == "desktopicon"
    assert (machine.app / "TradeBot0_Arena.exe").exists()
    assert (machine.data / "arena.db").exists()


@needs_inno
def test_nothing_is_installed_when_the_old_version_stays(machine):
    """For example because the Windows permission prompt was declined."""
    _register_old_version(machine, "exit /b 1\n")
    assert machine.install() != 0
    assert not (machine.app / "TradeBot0_Arena.exe").exists()


@needs_inno
def test_install_waits_for_the_running_app(machine):
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, "TradeBot0.InstallerTest.Running")
    try:
        assert machine.install() != 0
        assert not machine.app.exists()
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


@needs_inno
def test_saved_data_is_deleted_only_when_asked(machine):
    assert machine.install() == 0
    assert (machine.data / "arena.db").exists()
    subprocess.run([str(machine.app / "unins000.exe"), *SILENT, "/WIPE=1"], timeout=60)
    for _ in range(50):
        if not machine.data.exists():
            break
        time.sleep(0.1)
    assert not machine.data.exists()


# --- The setup window ---------------------------------------------------------

@contextlib.contextmanager
def _window(program: Path, *arguments: str):
    """Starts Setup or the uninstaller like a user and hands over the page of its window."""
    from playwright.sync_api import Error, sync_playwright

    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = {
        **os.environ,
        "TB0_UNSEEN": "1",  # never take the focus away from whoever is using this computer
        "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={port} --disable-backgrounding-occluded-windows",
    }
    process = subprocess.Popen([str(program), *arguments], env=env)
    try:
        with sync_playwright() as playwright:
            deadline = time.monotonic() + 30
            while True:
                try:
                    page = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}").contexts[0].pages[0]
                    break
                except (Error, IndexError):
                    assert time.monotonic() < deadline, "the setup window did not open"
                    time.sleep(0.1)
            page.set_default_timeout(20_000)
            problems: list[str] = []
            page.on("pageerror", lambda error: problems.append(str(error)))
            yield page
            assert not problems
            page.get_by_role("button", name=re.compile("^(Close|關閉|关闭)$")).last.click()
        process.wait(timeout=20)
    finally:
        if process.poll() is None:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)


def _button(page, name: str):
    return page.get_by_role("button", name=name, exact=True)


@needs_inno
def test_install_update_and_remove_through_the_window(machine):
    import ctypes

    setup = machine.root / "setup.exe"
    with _window(setup, f"/DIR={machine.app}") as page:
        _button(page, "繁體中文").click()
        assert _button(page, "安裝").is_disabled()  # until the terms are accepted
        _button(page, "閱讀").click()
        page.get_by_text("只有模擬，沒有真實資金").wait_for()
        _button(page, "接受").click()
        page.get_by_role("switch", name="桌面捷徑").click()
        _button(page, "刪除").click()
        _button(page, "安裝").click()
        _button(page, "開啟 TradeBot0").wait_for()
    assert (machine.app / "TradeBot0_Arena.exe").exists()
    note = machine.app / "setup/language.txt"
    assert note.read_text(encoding="utf-8") == "zh-Hant"  # the app takes it over from here
    assert _registry(TEST_KEY, "Inno Setup: Deselected Tasks") == "desktopicon"
    assert not (machine.data / "arena.db").exists()

    (machine.data / "data").mkdir(parents=True, exist_ok=True)
    (machine.data / "data/system_config.json").write_text('{"look": {"language": "en", "sky": "dark"}}', encoding="utf-8")  # changed in the app since then
    (machine.data / "arena.db").write_text("new history")
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    running = kernel32.CreateMutexW(None, False, "TradeBot0.InstallerTest.Running")
    with _window(setup) as page:  # finds the folder and the language by itself
        _button(page, "Install again").click()
        page.get_by_text("TradeBot0 is still open").wait_for()
        kernel32.CloseHandle(ctypes.c_void_p(running))  # goes on as soon as the app is closed
        _button(page, "Open TradeBot0").wait_for()
    assert _registry(TEST_KEY, "Inno Setup: Deselected Tasks") == "desktopicon"
    assert (machine.data / "arena.db").read_text() == "new history" and note.read_text(encoding="utf-8") == "en"

    (machine.data / "data/system_config.json").write_text('{"look": {"language": "zh-Hans"}}', encoding="utf-8")
    with _window(machine.app / "unins000.exe") as page:
        _button(page, "移除 TradeBot0").click()
        page.get_by_text("留到下次安装").wait_for()
    assert not machine.app.exists()
    assert (machine.data / "arena.db").exists()
    copy = Path(os.environ["TEMP"]) / "TradeBot0 Installer Test Setup"
    for _ in range(100):  # the uninstaller clears away the copy of the window it ran from
        if not copy.exists():
            break
        time.sleep(0.1)
    assert not copy.exists()


@needs_inno
def test_window_replaces_the_old_version_or_changes_nothing(machine):
    _register_old_version(machine, "exit /b 1\n")
    with _window(machine.root / "setup.exe", f"/DIR={machine.app}") as page:
        _button(page, "English").click()  # the old version knew no other language, so this is asked first
        page.get_by_text("Windows asks once").wait_for()
        assert page.get_by_text("Gemini key and shortcuts").is_visible()  # it moves from Program Files to the user's own folder
        _button(page, "Update").click()
        page.get_by_text("Nothing was changed").wait_for()
        assert not (machine.app / "TradeBot0_Arena.exe").exists()
        # This time the permission is given. The old version is gone when its files are, even if its remover seems to run on.
        remover = machine.root / "old uninstaller.cmd"
        remover.write_text(f'@(reg delete "HKCU\\{LEGACY_KEY}" /f >nul & del "%~f0" & ping -n 60 127.0.0.1 >nul)\n', encoding="ascii")
        _button(page, "Try again").click()
        _button(page, "Open TradeBot0").wait_for(timeout=25_000)
    assert (machine.app / "TradeBot0_Arena.exe").exists()
    assert _registry(TEST_KEY, "Inno Setup: Deselected Tasks") == "desktopicon"  # as the old version had it
