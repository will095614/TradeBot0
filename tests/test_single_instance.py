"""Only one TradeBot0 may run at a time: two would overwrite each other's data."""
from pathlib import Path
import subprocess
import sys
import uuid

import main
from src import single_instance

ROOT = Path(__file__).resolve().parent.parent


def test_a_second_copy_is_refused_until_the_first_one_exits():
    name = f"TradeBot0.Test.{uuid.uuid4().hex}"
    first = subprocess.Popen(
        [sys.executable, "-c", f"from src import single_instance as s; print(s.claim({name!r}), flush=True); input()"],
        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    try:
        assert first.stdout.readline().strip() == "True"
        assert single_instance.claim(name) is False
    finally:
        first.communicate("\n", timeout=20)
    assert single_instance.claim(name) is True


def test_the_second_copy_shows_the_first_and_touches_no_data(monkeypatch):
    shown = []
    monkeypatch.setattr(sys, "argv", ["main.py"])
    monkeypatch.setattr(single_instance, "claim", lambda: False)
    monkeypatch.setattr(single_instance, "bring_to_front", lambda: shown.append(1))
    monkeypatch.setattr(main.dashboard, "ArenaDashboard", lambda: 1 / 0)
    main.main()
    assert shown == [1]


def test_without_webview2_the_user_is_told(monkeypatch):
    told = []
    monkeypatch.setattr(sys, "argv", ["main.py"])
    monkeypatch.setattr(single_instance, "claim", lambda: True)
    monkeypatch.setattr(main, "has_webview2", lambda: False)
    monkeypatch.setattr(main, "ask_for_webview2", lambda: told.append(1))
    monkeypatch.setattr(main.dashboard, "ArenaDashboard", lambda: 1 / 0)
    main.main()
    assert told == [1]


def test_looking_for_a_window_that_is_not_there_is_harmless():
    assert single_instance.bring_to_front(f"No such window {uuid.uuid4().hex}") is False
