"""The database: every trade, every generation, and the session to go on from."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, TypeVar
import json
import logging
import sqlite3
import threading
import time

from src import paths
from src.arena.order import FillEvent

logger = logging.getLogger(__name__)
T = TypeVar("T")

_TABLES = """
CREATE TABLE IF NOT EXISTS execution_ledger (
    fill_seq INTEGER PRIMARY KEY, timestamp REAL NOT NULL, portfolio_id TEXT NOT NULL, strategy TEXT NOT NULL,
    symbol TEXT NOT NULL, side TEXT NOT NULL, action_label TEXT NOT NULL, qty REAL NOT NULL, price REAL NOT NULL,
    entry_price REAL, realized_pnl REAL, fee REAL NOT NULL, reason TEXT NOT NULL, is_live INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS generations (generation INTEGER PRIMARY KEY, timestamp REAL NOT NULL, records TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS session_snapshot (key TEXT PRIMARY KEY, timestamp REAL NOT NULL, data TEXT NOT NULL);
DROP TABLE IF EXISTS candles_1m;
"""


class ArenaStorage:
    """One SQLite file with one open connection. After close() it takes nothing more, so that an engine that was
    replaced can never write over what the new one saves."""

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else paths.data_dir() / "arena_history.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection: Optional[sqlite3.Connection] = None
        self._closed = False
        self._run(lambda db: db.executescript(_TABLES))

    def _open(self) -> sqlite3.Connection:
        if self._connection is None:
            self._connection = sqlite3.connect(self.db_path, timeout=5.0, check_same_thread=False)
            self._connection.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;")
        return self._connection

    def _drop_connection(self) -> None:
        connection, self._connection = self._connection, None
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error as e:
                logger.debug("The database did not close cleanly: %s", e)

    def _run(self, work: Callable[[sqlite3.Connection], T]) -> T:
        """Does work in one transaction. If the connection turns out to be broken, once more with a new one."""
        with self._lock:
            if self._closed:
                raise sqlite3.ProgrammingError("The database is closed")
            try:
                with self._open() as db:
                    return work(db)
            except sqlite3.OperationalError as e:
                logger.debug("Trying the database again: %s", e)
                self._drop_connection()
                with self._open() as db:
                    return work(db)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._drop_connection()

    # --- Trades and generations ----------------------------------------------------------

    def record_fills(self, fills: Sequence[FillEvent], names: Dict[str, str]) -> None:
        """Writes trades down for good. names: of the seats."""
        rows = [
            (
                f.fill_seq, f.timestamp, f.portfolio_id, names.get(f.portfolio_id, f.portfolio_id), f.symbol, f.side.value,
                f.action_label, float(f.qty), float(f.price), float(f.entry_price) if f.entry_price else None,
                float(f.realized_pnl) if f.is_closing_fill else None, float(f.fee), f.reason.value, 1,
            )
            for f in fills
        ]
        self._run(lambda db: db.executemany(f"INSERT OR REPLACE INTO execution_ledger VALUES ({','.join('?' * 14)})", rows))

    def last_fill_seq(self) -> int:
        """The number of the newest trade, 0 when there is none."""
        return int(self._run(lambda db: db.execute("SELECT MAX(fill_seq) FROM execution_ledger").fetchone()[0]) or 0)

    def journal(self) -> Tuple[List[str], List[tuple]]:
        """Every trade there ever was, the oldest first: the names of the columns, and the rows."""
        rows = self._run(lambda db: db.execute(
            "SELECT fill_seq, datetime(timestamp, 'unixepoch', 'localtime'), strategy, action_label, qty, price, entry_price, realized_pnl, fee, reason"
            " FROM execution_ledger ORDER BY fill_seq"
        ).fetchall())
        return ["number", "time", "seat", "trade", "eth", "price", "entry_price", "result_usd", "fee_usd", "reason"], rows

    def save_generation(self, generation: int, records: List[Dict[str, Any]]) -> None:
        row = (generation, time.time(), json.dumps(records))
        self._run(lambda db: db.execute("INSERT OR REPLACE INTO generations VALUES (?, ?, ?)", row))

    # --- The session -------------------------------------------------------------------------

    def save_session_snapshot(self, snapshot: Dict[str, Any]) -> None:
        row = ("latest_session", time.time(), json.dumps(snapshot))
        self._run(lambda db: db.execute("INSERT OR REPLACE INTO session_snapshot VALUES (?, ?, ?)", row))

    def load_session_snapshot(self) -> Optional[Dict[str, Any]]:
        """The session that was saved last. None when there is none, or it cannot be read."""
        row = self._run(lambda db: db.execute("SELECT data FROM session_snapshot WHERE key = 'latest_session'").fetchone())
        try:
            snapshot = json.loads(row[0]) if row else None
        except ValueError as e:
            logger.warning("The saved session cannot be read: %s", e)
            return None
        return snapshot if isinstance(snapshot, dict) else None

    def clear_session_snapshot(self) -> None:
        self._run(lambda db: db.execute("DELETE FROM session_snapshot"))
