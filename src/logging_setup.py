"""The log file. The installed app has no console, so without it nothing would tell what went wrong."""
from __future__ import annotations

from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import List, Optional
import logging
import sys
import time

from src import paths

LOG_FILENAME = "tradebot0.log"
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
MAX_BYTES, BACKUPS = 5 * 1024 * 1024, 5


class _PatientFileHandler(RotatingFileHandler):
    """Goes on with the full file for a while when Windows does not let it start a new one."""

    _again_at = 0.0

    def shouldRollover(self, record: logging.LogRecord) -> int:
        return 0 if time.monotonic() < self._again_at else super().shouldRollover(record)

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except OSError:
            self._again_at = time.monotonic() + 30.0
            if self.stream is None:
                self.stream = self._open()


def configure_logging(log_dir: Optional[Path] = None) -> Path:
    """Logs to a file in this folder, and to the console if there is one. A folder that cannot be used never
    keeps the app from starting."""
    folder = Path(log_dir) if log_dir is not None else paths.log_dir()
    handlers: List[logging.Handler] = []
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handlers.append(_PatientFileHandler(folder / LOG_FILENAME, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8", errors="replace"))
    except OSError:
        pass
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, handlers=handlers or [logging.NullHandler()], force=True)
    return folder
