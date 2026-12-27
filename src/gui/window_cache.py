"""The folder where the browser engine of the window (Edge WebView2) keeps what it compiled for the graphics card.

pywebview gives every start a new folder and deletes it at the end. The engine then had to compile everything again
each time, and the window stood still meanwhile. The installed app keeps one folder instead. The window still runs
in private mode, so cookies, history and typed text are never written to it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional
import logging
import shutil

logger = logging.getLogger(__name__)


class WindowCache:
    """The folder of one run. Set ``unwanted`` to have it deleted when the window closes."""

    def __init__(self, folder: Optional[Path]) -> None:
        self.folder = folder
        self.unwanted = False
        self._in_use = False

    @property
    def _mark(self) -> Path:
        """Exists from the start of the window until its page is up."""
        assert self.folder is not None
        return self.folder.with_name("window-opening")

    def open(self) -> Optional[str]:
        """The folder for this run, or None to let pywebview use a temporary one.

        A folder with which the last start never got to its page may be damaged, so it is
        thrown away first.
        """
        if self.folder is None:
            return None
        try:
            if self._mark.exists():
                logger.warning("The last start never showed the page; starting with a new window cache.")
                shutil.rmtree(self.folder)
            self.folder.mkdir(parents=True, exist_ok=True)
            self._mark.touch()
        except OSError as e:
            logger.warning("The window cache cannot be used, taking a temporary one: %s", type(e).__name__)
            return None
        self._in_use = True
        return str(self.folder)

    def page_is_up(self) -> None:
        """The page has asked for its first data, so the folder is good."""
        if self._in_use:
            try:
                self._mark.unlink(missing_ok=True)
            except OSError as e:
                logger.debug("Window cache mark not removed: %s", type(e).__name__)

    def keep(self, engine: Any) -> None:
        """Stops pywebview (its module ``platforms.edgechromium``) from deleting the folder when
        the window closes, unless the user has deleted all data."""
        delete = engine.EdgeChrome.clear_user_data
        engine.EdgeChrome.clear_user_data = lambda view: delete(view) if self.unwanted or not self._in_use else None

    def close(self) -> None:
        """After the window has closed: leaves nothing behind once the user has deleted all data."""
        if self.unwanted and self.folder is not None:
            shutil.rmtree(self.folder.parent, ignore_errors=True)
