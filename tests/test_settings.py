"""The settings file, and above all the Gemini key in it.

PRIVACY.md promises that Windows encrypts the key. So a failed encryption must refuse to save, never fall back to
plain text; and a failed decryption must never let another save erase the stored key.
"""
from pathlib import Path
from unittest.mock import patch
import json

import pytest

from src.intelligence.config_manager import (
    ALLOWED_GEMINI_MODELS, DEFAULT_GEMINI_MODEL, DEFAULT_LOOK, DPAPI_PREFIX, ConfigManager, clean_key,
)

KEY, OTHER_KEY = "FakeKeyForStorageTests01", "FakeKeyForStorageTests02"


@pytest.fixture
def settings(tmp_path):
    return ConfigManager(tmp_path / "settings")


def again(settings) -> ConfigManager:
    """The same settings after a restart."""
    return ConfigManager(settings.data_dir)


def on_disk(settings) -> dict:
    return json.loads(settings.config_file.read_text(encoding="utf-8"))


def no_dpapi():
    """Windows neither encrypts nor decrypts."""
    return patch("ctypes.WinDLL", side_effect=OSError("simulated DPAPI failure"))


# --- The key --------------------------------------------------------------------------


def test_the_key_is_stored_encrypted_and_comes_back(settings):
    assert settings.set_gemini_api_key(f'  "{KEY}"\n') == {"ok": True}
    assert on_disk(settings)["gemini_api_key"].startswith(DPAPI_PREFIX) and KEY not in settings.config_file.read_text(encoding="utf-8")
    assert again(settings).get_gemini_api_key() == KEY
    assert settings.set_gemini_api_key(OTHER_KEY)["ok"] and again(settings).get_gemini_api_key() == OTHER_KEY
    assert settings.set_gemini_api_key("")["ok"] and on_disk(settings)["gemini_api_key"] == ""


@pytest.mark.parametrize("raw, key", [(None, ""), (5, ""), (" ' ' ", ""), ("ab\r\ncd", "abcd"), ("'x y'", "x y"), (f"\t{KEY} ", KEY)])
def test_a_pasted_key_loses_what_does_not_belong_to_it(raw, key):
    assert clean_key(raw) == key


def test_a_key_that_cannot_be_encrypted_is_not_stored(settings, caplog):
    assert settings.set_gemini_api_key(OTHER_KEY)["ok"]
    before = settings.config_file.read_bytes()
    with no_dpapi():
        answer = settings.set_gemini_api_key(KEY)
        assert settings.save_config({"gemini_api_key": KEY}) is False
    assert answer["ok"] is False and "encrypt" in answer["error"] and KEY not in answer["error"] + caplog.text
    assert settings.config_file.read_bytes() == before
    assert not any(KEY.encode() in f.read_bytes() for f in settings.data_dir.rglob("*") if f.is_file())


def test_a_key_that_cannot_be_read_now_survives_other_changes(settings):
    settings.set_gemini_api_key(KEY)
    before = on_disk(settings)["gemini_api_key"]
    later = again(settings)
    with no_dpapi():
        assert later.get_gemini_api_key() == ""
        assert later.save_config({"gemini_model": ALLOWED_GEMINI_MODELS[1]}) and later.save_look({"sky": "dark"})
    assert on_disk(settings)["gemini_api_key"] == before and later.get_gemini_api_key() == KEY


@pytest.mark.parametrize("stored", [KEY, "old prefix"])
def test_a_key_of_an_earlier_version_is_taken_over(settings, stored):
    if stored != KEY:
        settings.set_gemini_api_key(KEY)
        stored = on_disk(settings)["gemini_api_key"].replace("dpapi:v1:", "dpapi:")
    settings.config_file.write_text(json.dumps({"gemini_api_key": stored}), encoding="utf-8")
    if stored == KEY:
        with no_dpapi():
            assert settings.get_gemini_api_key() == KEY and settings.save_config({"load_articles_ahead": True})
            assert on_disk(settings)["gemini_api_key"] == KEY  # nothing is lost meanwhile
    assert again(settings).get_gemini_api_key() == KEY
    assert on_disk(settings)["gemini_api_key"].startswith(DPAPI_PREFIX)


def test_a_file_in_use_is_not_replaced_by_defaults(settings):
    settings.set_gemini_api_key(KEY)
    before = settings.config_file.read_bytes()
    with patch.object(Path, "read_text", side_effect=PermissionError("locked")):
        assert settings.save_config({"load_articles_ahead": True}) is False
        assert settings.set_gemini_api_key(OTHER_KEY)["ok"] is False
        assert settings.get_gemini_model() == DEFAULT_GEMINI_MODEL
    assert settings.config_file.read_bytes() == before


# --- The file --------------------------------------------------------------------------------


def test_a_damaged_file_starts_with_the_defaults(settings):
    for text in ("{broken", "[]", "null", ""):
        settings.config_file.write_text(text, encoding="utf-8")
        assert not settings.is_set_up() and settings.get_gemini_api_key() == "" and settings.get_look() == DEFAULT_LOOK
    assert settings.save_config({"has_completed_onboarding": True}) and again(settings).is_set_up()


def test_a_write_that_fails_leaves_the_file_as_it_was(settings):
    settings.save_look({"sky": "dark"})
    before = settings.config_file.read_bytes()
    with patch("src.intelligence.config_manager.os.replace", side_effect=OSError("disk full")):
        assert settings.save_look({"sky": "light"}) is False
    assert settings.config_file.read_bytes() == before and [f.name for f in settings.data_dir.iterdir()] == ["system_config.json"]


def test_what_a_later_version_stored_is_kept(settings):
    settings.config_file.write_text(json.dumps({"from_the_future": [1, 2]}), encoding="utf-8")
    settings.save_look({"averages": False})
    assert on_disk(settings)["from_the_future"] == [1, 2]


def test_a_model_that_is_no_longer_offered_becomes_the_default(settings):
    settings.save_config({"gemini_model": "gemini-3-flash-preview"})
    assert settings.get_gemini_model() == DEFAULT_GEMINI_MODEL
    settings.save_config({"gemini_model": ALLOWED_GEMINI_MODELS[-1]})
    assert settings.get_gemini_model() == ALLOWED_GEMINI_MODELS[-1]


def test_articles_are_loaded_ahead_until_the_user_switches_it_off(settings):
    assert settings.loads_articles_ahead()
    settings.config_file.write_text(json.dumps({"preload_intel_articles": False}), encoding="utf-8")  # what 4.1 wrote down for everybody
    assert settings.loads_articles_ahead()
    assert settings.save_config({"load_articles_ahead": False}) and not again(settings).loads_articles_ahead()


def test_only_what_was_chosen_is_written_down(settings):
    """Or a default could never be told from a choice, and never change in a later version."""
    settings.save_look({"sky": "dark"})
    assert set(on_disk(settings)) == {"look"}


def test_who_was_set_up_with_an_earlier_version_is_not_asked_again(settings):
    settings.save_config({"skip_ai_mode": True})
    assert settings.is_set_up()


# --- Display choices ---------------------------------------------------------------------------


def test_choices_are_kept_and_unknown_names_ignored(settings):
    assert settings.get_look() == DEFAULT_LOOK
    assert settings.save_look({"sky": "dark", "language": "zh-Hans", "averages": False, "candle_minutes": 15, "gemini_api_key": "x"})
    assert again(settings).get_look() == {**DEFAULT_LOOK, "sky": "dark", "language": "zh-Hans", "averages": False, "candle_minutes": 15}
    assert "gemini_api_key" not in on_disk(settings)


def test_whoever_competes_has_joined(settings):
    """Before 4.2 only the tick was stored. Taken off later on, it does not take the seat away."""
    settings.config_file.write_text(json.dumps({"look": {"compete": True}}), encoding="utf-8")
    assert settings.get_look()["seated"] and settings.save_look({"compete": False}) and settings.get_look()["seated"]


def test_the_last_commands_are_kept(settings):
    settings.save_look({"recent": ["trade", "<b>", 5, "not a name", "x" * 30, *(f"c{i}" for i in range(9))]})
    assert again(settings).get_look()["recent"] == ["trade", "c0", "c1", "c2", "c3", "c4"]
    settings.save_look({"recent": "trade"})
    assert settings.get_look()["recent"] == [] == DEFAULT_LOOK["recent"]


def test_wrong_kinds_of_values_fall_back(settings):
    for sky in ("noon", "en", True, 1, None, ["dark"]):
        settings.save_look({"sky": sky, "language": "dark" if sky == "en" else sky, "averages": "no", "compete": 0, "candle_minutes": float("nan")})
        assert settings.get_look() == DEFAULT_LOOK
    settings.config_file.write_text(json.dumps({"look": ["not", "a", "dict"]}), encoding="utf-8")
    assert settings.get_look() == DEFAULT_LOOK
