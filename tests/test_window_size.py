"""The window fits the screen, however large Windows shows things. No window is opened."""
import sys

import pytest

from src.gui.window_size import Room, room_on_screen, that_fits

# Screens as people have them, with a taskbar of 48 pixels, as large as Windows shows things
FULL_HD = [(1920, 1080, 1.0), (1920, 1080, 1.25), (1920, 1080, 1.5), (1920, 1080, 1.75)]
OTHERS = [(1366, 768, 1.0), (1600, 900, 1.0), (2560, 1440, 1.0), (2560, 1440, 1.25), (2560, 1440, 1.5), (3840, 2160, 1.5), (3840, 2160, 2.0)]


@pytest.mark.parametrize("wide, high, scale", FULL_HD + OTHERS)
@pytest.mark.parametrize("left, top", [(0, 0), (48, 0), (-1920, 200)])  # a taskbar at the side, and a second screen to the left
def test_all_of_the_window_is_on_the_screen(wide, high, scale, left, top):
    room = Room(left, top, int(wide / scale), int(high / scale) - 48)
    size = that_fits(room)
    assert room.left <= size["x"] and size["x"] + size["width"] <= room.left + room.width
    assert room.top <= size["y"] and size["y"] + size["height"] <= room.top + room.height
    assert all(least <= now for least, now in zip(size["min_size"], (size["width"], size["height"])))


def test_a_large_screen_gets_the_size_the_page_was_made_for():
    assert that_fits(Room(0, 0, 2048, 1104)) == {"x": 254, "y": 82, "width": 1540, "height": 940, "min_size": (960, 640)}
    assert that_fits(Room(0, 0, 1920, 1032))["width"] == 1540


def test_a_full_hd_laptop_keeps_the_buttons_for_settings_and_leaving_on_its_screen():
    """At 125% the page has 1536x816 of it, and they stand at the foot of the window."""
    size = that_fits(Room(0, 0, 1536, 816))
    assert size["width"] < 1500 and 640 <= size["height"] < 780


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
def test_windows_says_how_much_room_there_is():
    room = room_on_screen()
    assert 640 <= room.width <= 16000 and 360 <= room.height <= 16000
