"""Regenerates the logo, the still pictures (installer, splash) and the terms the installer shows.

Run after changing TERMS.md or the artwork below:

    .venv\\Scripts\\python.exe scripts\\build_installer_assets.py

The results are committed, so a normal build does not need Playwright or Edge.
"""
from __future__ import annotations

import base64
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "installer"
FONT = base64.b64encode((ROOT / "src/gui/assets/instrument-sans.woff2").read_bytes()).decode("ascii")


# --- Terms: Markdown to RTF ----------------------------------------------------

def _rtf_text(text: str) -> str:
    """Escapes RTF control characters and renders the inline Markdown we use."""
    text = re.sub(r"([\\{}])", r"\\\1", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"{\\b \1}", text)
    text = text.replace("`", "")
    return "".join(c if ord(c) < 128 else f"\\u{ord(c)}?" for c in text)


def terms_rtf(markdown: str) -> str:
    out = [r"{\rtf1\ansi\deff0{\fonttbl{\f0\fnil Segoe UI;}}\viewkind4\uc1\f0\fs19"]
    for raw in markdown.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if not line:
            continue
        if line.startswith("# "):
            out.append(rf"\pard\sa160{{\b\fs26 {_rtf_text(line[2:])}}}\par")
        elif line.startswith("## "):
            out.append(rf"\pard\sb180\sa60{{\b\fs21 {_rtf_text(line[3:])}}}\par")
        elif line.startswith("- "):
            out.append(rf"\pard\fi-220\li320\sa60\bullet\tab {_rtf_text(line[2:])}\par")
        else:
            out.append(rf"\pard\sa{0 if raw.endswith('  ') else 100} {_rtf_text(line)}\par")
    return "\r\n".join(out) + "\r\n}\r\n"


# --- Artwork ------------------------------------------------------------------

def _asset(name: str) -> str:
    return (ROOT / "src/gui/assets" / name).read_text(encoding="utf-8")


def still(path: Path, width: int, height: int, view: str, up: float, words: str = "", scale: float = 1, done: float = 1) -> None:
    """A still of the sky that the app and the setup window show, drawn by the same code (picture.js).

    view: sea level, place and radius of the sun and how far it rises. up: how high it stands, and
    done: how far its light reaches over the water, both from 0 to 1.
    """
    from playwright.sync_api import sync_playwright

    page_text = f"""<!doctype html><style>
      @font-face {{ font-family: Instrument; src: url(data:font/woff2;base64,{FONT}); font-weight: 400 700; }}
      body {{ margin: 0; overflow: hidden; color: #F4F9FA; font-family: Instrument, 'Segoe UI'; }} p {{ position: absolute; margin: 0; white-space: nowrap; }}
      </style><canvas id="sky" style="display:block;width:100vw;height:100vh"></canvas>{words}
      <script>{_asset("glass.js")}</script><script>{_asset("picture.js")}</script>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=scale, reduced_motion="reduce").new_page()
        page.set_content(page_text)
        page.evaluate(f"picture.show(document.getElementById('sky'), (pen) => sunrise(pen, {view}, {up}, 0, 1, {done})); document.fonts.ready.then(() => 0)")
        page.wait_for_timeout(500)
        if not page.evaluate("!!document.getElementById('sky').getContext('webgl2')"):
            raise SystemExit("These pictures need a computer with a graphics card.")
        page.screenshot(path=str(path), **({"type": "jpeg", "quality": 90} if path.suffix == ".jpg" else {}))
        browser.close()


# --- Logo ---------------------------------------------------------------------

# What Windows shows at 100, 125, 150, 200 and 250%: title bar, taskbar, desktop, and large previews
ICON_SIZES = (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 96, 128, 256)


# The lines of the logo, from the top: height on the left, at the peak and on the right, where the slopes
# turn (four places across), and how clear the line is. Few pixels need more room between the lines.
RIDGES = ((146, 62, 112, 78, 88, 124, 166, 1), (174, 114, 150, 86, 98, 128, 174, 0.78), (200, 166, 186, 96, 106, 134, 180, 0.56))
RIDGES_SMALL = ((138, 54, 104, 78, 88, 124, 166, 1), (176, 112, 150, 86, 98, 128, 174, 0.84), (212, 172, 196, 96, 106, 134, 180, 0.66))
RIDGES_TINY = ((144, 60, 112, 76, 84, 120, 164, 1), (196, 140, 176, 86, 98, 128, 174, 0.8))


def logo(size: int) -> str:
    """The mountains of the last 24 hours run down into a calm sea at dawn, as behind the chart.

    Small sizes get heavier lines with more room between them, and the smallest only two, so that they stay clear.
    """
    ridges = RIDGES if size >= 48 else RIDGES_SMALL if size >= 24 else RIDGES_TINY
    line = 13 if size >= 96 else 14 if size >= 48 else 17 if size >= 30 else 19 if size >= 24 else 23
    edge = 36 + line / 2  # the same margin for every weight of the lines
    lines = "".join(
        f'<path opacity="{clear}" d="M{edge} {left}C{a} {left} {b} {top} {peak} {top}S{c} {right} {256 - edge} {right}"/>'
        for left, top, right, a, b, peak, c, clear in ridges)
    rim = '<rect x="1.5" y="1.5" width="253" height="253" rx="56.5" fill="none" stroke="url(#rim)" stroke-width="3"/>' if size >= 48 else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="{size}" height="{size}">
      <defs><linearGradient id="dawn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1E3448"/><stop offset=".52" stop-color="#5E6677"/><stop offset=".8" stop-color="#B07A6E"/><stop offset="1" stop-color="#D98F70"/></linearGradient>
      <linearGradient id="rim" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".4"/><stop offset=".4" stop-color="#fff" stop-opacity=".08"/><stop offset="1" stop-color="#fff" stop-opacity=".22"/></linearGradient></defs>
      <rect width="256" height="256" rx="58" fill="url(#dawn)"/>{rim}
      <g fill="none" stroke="#F7FBFC" stroke-width="{line}" stroke-linecap="round">{lines}</g></svg>"""


def draw_logos() -> dict[int, tuple[bytes, bytes]]:
    """Every size as its pixels (red, green, blue, alpha, from the top) and as a PNG file."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        drawn = browser.new_page().evaluate("""async (logos) => Promise.all(logos.map(async ([size, svg]) => {
          const image = new Image(); image.src = 'data:image/svg+xml,' + encodeURIComponent(svg); await image.decode();
          const canvas = new OffscreenCanvas(size, size), c = canvas.getContext('2d'); c.drawImage(image, 0, 0, size, size);
          const png = new Uint8Array(await (await canvas.convertToBlob()).arrayBuffer());
          return [size, Array.from(c.getImageData(0, 0, size, size).data), Array.from(png)];
        }))""", [[size, logo(size)] for size in ICON_SIZES])
        browser.close()
    return {size: (bytes(pixels), bytes(png)) for size, pixels, png in drawn}


def ico(drawn: dict[int, tuple[bytes, bytes]]) -> bytes:
    """An icon file: the largest picture as PNG, the others as plain bitmaps, which every tool reads."""
    images = []
    for size, (pixels, png) in drawn.items():
        if size == 256:
            images.append(png)
            continue
        rows = [pixels[y * size * 4:(y + 1) * size * 4] for y in reversed(range(size))]
        colors = b"".join(bytes((row[x + 2], row[x + 1], row[x], row[x + 3])) for row in rows for x in range(0, size * 4, 4))
        clear = b"".join(
            int("".join("0" if row[x + 3] else "1" for x in range(0, size * 4, 4)).ljust(-(-size // 32) * 32, "0"), 2).to_bytes(-(-size // 32) * 4, "big")
            for row in rows)  # for programs that do not know transparency
        images.append(struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(colors) + len(clear), 0, 0, 0, 0) + colors + clear)
    head, at = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    for size, image in zip(drawn, images):
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), at)
        at += len(image)
    return head + b"".join(images)


SETUP_VIEW = "{ sea: 408, x: 368, r: 34, climb: 112 }"  # VIEW in installer/window/setup.js


def splash() -> None:
    still(ROOT / "src/gui/assets/splash_logo.png", 640, 360, "{ sea: 236, x: 452, r: 26, climb: 90 }", 0.22,
          '<p style="left:40px;top:46px;font:600 56px/74px Instrument;letter-spacing:-1.8px">TradeBot0</p>')


def main() -> int:
    OUT.mkdir(exist_ok=True)
    drawn = draw_logos()
    (ROOT / "src/gui/assets/app_icon.png").write_bytes(drawn[256][1])
    (ROOT / "src/gui/assets/app_icon.ico").write_bytes(ico(drawn))
    (OUT / "terms.rtf").write_bytes(terms_rtf((ROOT / "TERMS.md").read_text(encoding="utf-8")).encode("ascii"))
    # Shown by the setup window until its page is ready: at sunrise, and with the sun up for removing
    still(OUT / "window/setup.jpg", 940, 580, SETUP_VIEW, 0.24, scale=1.25)
    still(OUT / "window/setup.up.jpg", 940, 580, SETUP_VIEW, 1, scale=1.25)
    # Beside the ordinary wizard, on computers without WebView2
    still(OUT / "wizard-side.png", 534, 1022, "{ sea: 720, x: 267, r: 58, climb: 150 }", 1, (
        '<p style="left:48px;top:62px;font:600 62px/80px Instrument">TradeBot0</p>'
        '<p style="left:50px;top:152px;font-size:26px;line-height:36px">Five trading bots and you,<br>with virtual money</p>'))
    # Shown by Windows before Python has started, so before anybody knows the language: only the name. The app's opening
    # screen goes on from here.
    splash()
    print("Wrote", ", ".join(sorted(p.name for p in OUT.iterdir())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
