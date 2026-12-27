"""The folder with what the browser engine compiled for the graphics card, kept between two starts."""
from pathlib import Path
from types import SimpleNamespace
import importlib.util

from src import paths
from src.gui.window_cache import WindowCache


class FakeEngine:
    """Stands in for pywebview's EdgeChrome, which deletes the folder when the window closes."""

    def __init__(self) -> None:
        self.deleted = 0

    def clear_user_data(self) -> None:
        self.deleted += 1


def _deleted(cache: WindowCache) -> int:
    """How often the folder is deleted when the window closes."""
    engine = type("Engine", (FakeEngine,), {})
    cache.keep(SimpleNamespace(EdgeChrome=engine))
    view = engine()
    view.clear_user_data()
    return view.deleted


def test_the_folder_is_used_again_at_the_next_start(tmp_path):
    folder = tmp_path / "TradeBot0" / "window"
    first = WindowCache(folder)
    assert first.open() == str(folder)
    first.page_is_up()
    (folder / "compiled").write_text("x")
    assert _deleted(first) == 0
    assert WindowCache(folder).open() == str(folder)
    assert (folder / "compiled").exists()


def test_a_folder_that_never_showed_the_page_is_replaced(tmp_path):
    """A damaged folder must not keep the app from opening forever."""
    folder = tmp_path / "TradeBot0" / "window"
    WindowCache(folder).open()
    (folder / "damaged").write_text("x")
    assert WindowCache(folder).open() == str(folder)
    assert not (folder / "damaged").exists()


def test_without_a_folder_pywebview_uses_and_deletes_its_own(tmp_path):
    assert WindowCache(None).open() is None
    assert _deleted(WindowCache(None)) == 1

    blocked = WindowCache(tmp_path / "TradeBot0" / "window")
    (tmp_path / "TradeBot0").write_text("a file where the folder should be")
    assert blocked.open() is None
    assert _deleted(blocked) == 1


def test_deleting_all_data_deletes_the_folder_too(tmp_path):
    folder = tmp_path / "TradeBot0" / "window"
    cache = WindowCache(folder)
    cache.open()
    cache.unwanted = True
    assert _deleted(cache) == 1  # when the window closes; until then the engine uses it
    cache.close()
    assert not folder.parent.exists()


def test_only_the_installed_app_keeps_a_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delattr("sys.frozen", raising=False)
    assert paths.window_cache_dir() is None
    monkeypatch.setattr("sys.frozen", True, raising=False)
    assert paths.window_cache_dir() == tmp_path / "TradeBot0" / "window"


def test_pywebview_still_works_the_way_this_relies_on():
    """Private mode with a folder of our own, which pywebview deletes at the end."""
    package = Path(importlib.util.find_spec("webview").origin).parent
    engine = (package / "platforms/edgechromium.py").read_text(encoding="utf-8")
    assert "class EdgeChrome" in engine and "def clear_user_data(self)" in engine
    assert "set_IsInPrivateModeEnabled(_state['private_mode'])" in engine
    assert "'private_mode': True" in (package / "__init__.py").read_text(encoding="utf-8")
