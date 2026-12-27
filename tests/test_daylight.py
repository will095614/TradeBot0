"""The background that follows the sun: its times against an almanac, worked out without a location or the internet."""
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_ui_browser import browser  # noqa: E402, F401

SCRIPT = (Path(__file__).resolve().parents[1] / "src/gui/assets/daylight.js").read_text(encoding="utf-8")


@pytest.fixture
def at_home(browser):  # noqa: F811
    """A page whose computer is set to this time zone."""
    contexts = []

    def open_page(zone: str):
        contexts.append(browser.new_context(timezone_id=zone))
        page = contexts[-1].new_page()
        page.add_script_tag(content=SCRIPT + "; window.daylight = daylight;")
        return page

    yield open_page
    for context in contexts:
        context.close()


def _ms(zone: str, *when: int) -> int:
    return int(datetime(*when, tzinfo=ZoneInfo(zone)).timestamp() * 1000)


def _minutes(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:])


# Published sunrise and sunset times, on both halves of the earth, with and without summer time
@pytest.mark.parametrize("zone, city, day, rise, set_", [
    ("Asia/Taipei", "Taipei", (2024, 1, 1), "06:39", "17:15"),
    ("Europe/London", "London", (2024, 6, 21), "04:43", "21:21"),
    ("America/New_York", "New York", (2023, 12, 21), "07:16", "16:32"),
    ("Australia/Sydney", "Sydney", (2023, 12, 21), "05:41", "20:05"),
])
def test_sunrise_and_sunset_match_the_almanac(at_home, zone, city, day, rise, set_):
    today = at_home(zone).evaluate("(now) => daylight.today(now)", _ms(zone, *day, 15))
    assert today["city"] == city
    assert abs(_minutes(today["rise"]) - _minutes(rise)) <= 2
    assert abs(_minutes(today["set"]) - _minutes(set_)) <= 2


def test_it_gets_dark_and_light_little_by_little(at_home):
    page, zone = at_home("Asia/Taipei"), "Asia/Taipei"
    night = lambda *clock: page.evaluate("(now) => daylight.night(now)", _ms(zone, 2026, 12, 27, *clock))  # noqa: E731
    assert (night(0, 0), night(5, 30), night(7, 30), night(12, 0), night(16, 20), night(18, 10), night(23, 59)) == (1, 1, 0, 0, 0, 1, 1)
    assert 0.35 < night(6, 38) < 0.65 and 0.35 < night(17, 11) < 0.65  # half way when the sun rises and sets
    dusk = [night(16 + m // 60, m % 60) for m in range(30, 120)]
    assert dusk == sorted(dusk)
    assert max(b - a for a, b in zip(dusk, dusk[1:])) < 0.05  # never a jump


def test_places_where_the_sun_does_not_rise_or_set(at_home):
    page = at_home("Arctic/Longyearbyen")
    noon = [_ms("Arctic/Longyearbyen", 2026, month, 21, 12) for month in (6, 12)]
    assert [page.evaluate("(now) => [daylight.night(now), daylight.today(now).rise]", now) for now in noon] == [[0, 0], [1, 0]]


def test_a_time_zone_without_a_city_is_light_from_six_to_six(at_home):
    today = at_home("UTC").evaluate("(now) => daylight.today(now)", _ms("UTC", 2026, 3, 20, 12))
    assert today["city"] == "" and abs(_minutes(today["rise"]) - 364) < 12 and abs(_minutes(today["set"]) - 1091) < 12


def test_every_time_zone_has_its_city():
    known = dict(re.findall(r"(\w+): `([^`]+)`", SCRIPT))
    places = {f"{area}/{line.split()[0]}": [float(v) for v in line.split()[1:]] for area, text in known.items() for line in text.split(",")}
    assert len(places) > 430
    assert all(len(at) == 2 and abs(at[0]) <= 90 and abs(at[1]) <= 180 for at in places.values())
    listed = Path(pytest.importorskip("tzdata").__file__).parent / "zoneinfo/zone.tab"
    names = {line.split("\t")[2] for line in listed.read_text(encoding="utf-8").splitlines() if line and line[0] != "#"}
    assert names <= set(places)
