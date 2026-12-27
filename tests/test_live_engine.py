"""The live arena from one second to the next. Prices come from the tests, never from an exchange."""
from dataclasses import replace
from decimal import Decimal as D
import json
import sqlite3
import threading
import time

import pytest

from src.arena import evolution
from src.arena.order import ExecutionReason
from src.competitors.base import RULE_GENES
from src.competitors.signals import RULES
from src.data import live_engine
from src.data.live_engine import EVOLVE_PAUSE_SEC, LiveArenaEngine
from src.data.persistence import ArenaStorage
from trading_helpers import DAY, made_up_market, open_all, quote, rows

AGG = "comp_agg"


@pytest.fixture
def engine():
    """An arena that trades. step() makes a second pass."""
    made = LiveArenaEngine()
    made.is_bootstrapped = made.live_orders_enabled = True
    yield made
    made.stop()


def step(engine, *prices, ts=None, stream=True):
    now = time.time() if ts is None else ts
    for price in prices:
        engine._hear(quote(price, now))
    engine._step(now)
    return now


def by_hand(engine, qty=1, side=1, **levels):
    answer = engine.trade_by_hand("open", order={"side": side, "qty": qty, **levels})
    assert answer["ok"], answer
    return answer


def wait_for(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.01)


# --- Prices --------------------------------------------------------------------------------


def test_trading_waits_for_the_history_and_for_the_page(monkeypatch):
    asked = []
    monkeypatch.setattr(live_engine, "fetch_candles", lambda minutes, days: asked.append((minutes, days)) or [])
    engine = LiveArenaEngine()
    assert engine.start_live_trading() is False and not engine.state["live_orders_enabled"]
    engine._hear(quote(3000))
    engine.start_live_loop()
    try:
        wait_for(lambda: engine.state["is_bootstrapped"] and engine.state["market_online"])
        assert not engine.live_orders_enabled and engine.broker.last_seq == 0
        assert engine.start_live_trading() is True and engine.state["live_orders_enabled"]
        wait_for(lambda: len(asked) >= 2)
        assert asked[:2] == [(1, 1), (15, live_engine.SIGNAL_DAYS)]
    finally:
        engine.stop()
    assert not engine.running


def test_no_price_is_ever_made_up(engine):
    step(engine)
    assert engine.quote is None and not engine.market_online and not engine.state["quote"]["price"]
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    fills = engine.broker.last_seq
    step(engine, ts=now + 20)  # the last price is 20 seconds old
    assert not engine.market_online and not engine.state["market_online"] and engine.broker.last_seq == fills
    assert engine.trade_by_hand("close", percent=100) == {"ok": False, "error": "There is no live price right now"}


def test_a_stop_is_hit_by_the_best_and_worst_price_of_the_second(engine):
    now = step(engine, 3000)
    by_hand(engine, stop=2990, target=3010)
    step(engine, 3001, 2989, 3002, ts=now + 1)  # it was there only for a moment
    fill = engine.fill_records[-1]
    assert (fill.reason, engine.you.portfolio.direction) == (ExecutionReason.STOP_LOSS, 0)
    assert D("2989") < fill.price <= D("2990")


def test_after_a_break_a_stop_is_filled_where_the_market_is_now(engine):
    now = step(engine, 3000)
    by_hand(engine, stop=2950)
    engine.toggle_pause()
    step(engine, 2800, ts=now + 1)
    assert engine.you.portfolio.direction == 1 and engine.state["paused"]
    engine.toggle_pause()
    step(engine, 2900, ts=now + 100)
    fill = engine.fill_records[-1]
    assert fill.reason == ExecutionReason.STOP_LOSS and D("2899") < fill.price < D("2900")


def test_the_stream_never_waits_for_the_arena(engine):
    with engine.lock:
        done = threading.Event()
        threading.Thread(target=lambda: (engine._hear(quote(3000)), done.set()), daemon=True).start()
        assert done.wait(1.0)


def test_a_missing_candle_is_fetched_again(engine, monkeypatch):
    begun = []
    monkeypatch.setattr(engine, "_begin", lambda name, work: begun.append(name) or True)
    engine.evolve_clock, engine._news_at = 0.0, time.time() + 9e9
    monkeypatch.setattr(engine.book, "tick", lambda *a: True)
    step(engine, 3000)
    assert begun == ["history"]


def test_only_what_is_missing_of_the_history_is_fetched(engine, monkeypatch):
    asked = []
    monkeypatch.setattr(live_engine, "fetch_candles", lambda minutes, days: asked.append(days) or rows([3000.0] * 100, int(time.time() // 900 - 99) * 900.0))
    engine._load_history()
    assert len(engine.book.closed) == 99
    engine._load_history()
    assert asked == [live_engine.SIGNAL_DAYS, 1]


def test_an_error_in_one_second_does_not_end_the_next(monkeypatch):
    engine = LiveArenaEngine()
    steps = []

    def fail(now):
        steps.append(now)
        raise RuntimeError("once")

    monkeypatch.setattr(engine, "_step", fail)
    engine.start_live_loop()
    try:
        wait_for(lambda: len(steps) >= 2)
    finally:
        engine.stop()


# --- Trades -------------------------------------------------------------------------------------


def test_every_trade_is_noted_once_and_written_down(engine):
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    step(engine, 3001, ts=now + 1)
    step(engine, 3002, ts=now + 2)
    assert [f.fill_seq for f in engine.fill_records] == [1, 2, 3, 4, 5]
    header, written = engine.storage.journal()
    assert [row[0] for row in written] == [1, 2, 3, 4, 5] and written[0][2] == "Aggressive" and len(header) == len(written[0])


def test_trades_are_kept_when_the_database_fails(engine, monkeypatch, caplog):
    def fail(*_):
        raise OSError("disk full")

    now = step(engine, 3000)
    monkeypatch.setattr(engine.storage, "record_fills", fail)
    open_all(engine, 3000, now)
    step(engine, 3001, ts=now + 1)
    assert "5 trades were not written down" in caplog.text and len(engine.fill_records) == 5


def test_positions_close_only_for_a_reason(engine):
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    for i in range(1, 30):
        step(engine, 3000 + i, ts=now + i)
    assert all(bot.portfolio.direction for bot in engine.bots) and engine.broker.last_seq == 5


def test_the_numbers_of_trades_go_on_after_a_restart(engine):
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    step(engine, 3000, ts=now + 1)
    engine.stop()
    again = LiveArenaEngine()
    assert again.broker.last_seq == 5 and again.fill_records == []  # nothing was saved, but no number comes twice
    again.stop()


def test_starting_the_accounts_anew_keeps_what_was_learned(engine):
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    assert by_hand(engine, side=-1, limit=3100)["waiting"]
    genomes = [bot.genome for bot in engine.bots]
    engine.reset_accounts()
    assert all(seat.portfolio.total_equity == D("100000.00") and not seat.portfolio.direction for seat in engine.seats)
    assert not (engine.broker.active_stops or engine.broker.active_targets or engine.broker.pending_orders or engine.position_entry_ts)
    assert [bot.genome for bot in engine.bots] == genomes and len(engine.fill_records) == 5
    assert all(shown["side"] == 0 for shown in engine.state["strategies"]) and engine.state["you"]["order"] is None


def test_a_bot_that_lost_too_much_stops_until_the_next_generation(engine):
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    engine.broker.active_stops.clear()
    step(engine, 2300, ts=now + 1)
    bot = engine.bot(AGG)
    assert engine.fill_records[-1].reason == ExecutionReason.CIRCUIT_BREAKER
    assert not bot.portfolio.direction and [shown["id"] for shown in engine.state["strategies"] if shown["stopped"]] == [AGG]
    engine._evolve()
    assert not bot.portfolio.is_circuit_breaker_tripped and bot.portfolio.total_equity < D("86000")


def test_many_seconds_do_not_make_the_arena_grow(engine, monkeypatch):
    monkeypatch.setattr(engine, "_begin", lambda name, work: False)
    now = step(engine, 3000)
    for i in range(1, 1500):
        price = 3000 + (i * 37 % 101) - 50
        if i % 50 == 0 and not engine.bot(AGG).portfolio.is_circuit_breaker_tripped:
            for bot in engine.bots:
                engine._close_position(bot, now + i)
            open_all(engine, price, now + i)
        engine._hear(quote(price, now + i))
        with engine.lock:
            engine._take_prices(now + i)
            engine._harvest_fills()
    assert len(engine.broker.execution_audit) <= 500 and len(engine.fill_records) <= 200 and len(engine._heard) == 0
    assert all(len(seat.portfolio.equity_history) < 170 for seat in engine.seats)


# --- Evolution --------------------------------------------------------------------------------------


def due(engine, seconds=0.0, closed=0):
    engine.evolve_clock, engine.closed_since_evolve = seconds, closed
    return engine._evolution_is_due()


def test_evolution_comes_after_its_time_or_after_enough_trades(engine):
    interval, trades = engine.auto_evolve_interval_sec, engine.trades_per_evolution
    assert due(engine, interval) and due(engine, EVOLVE_PAUSE_SEC, trades)
    assert not due(engine, interval - 1) and not due(engine, EVOLVE_PAUSE_SEC - 1, trades) and not due(engine, EVOLVE_PAUSE_SEC, trades - 1)
    assert engine.toggle_auto_evolve() is False and not due(engine, interval * 9, 999)
    assert engine.toggle_auto_evolve() is True
    engine.set_auto_evolve_interval(3600)
    assert due(engine, 3600) and engine.state["evolution"]["interval_sec"] == 3600
    engine.set_auto_evolve_interval(1)
    assert engine.auto_evolve_interval_sec == 60


def test_only_seconds_of_trading_count(engine):
    now = step(engine, 3000)
    assert engine.evolve_clock == 1.0
    engine.toggle_pause()
    step(engine, 3000, ts=now + 1)
    engine.toggle_pause()
    step(engine, ts=now + 60)  # no prices
    engine.toggle_auto_evolve()
    step(engine, 3000, ts=now + 61)
    assert engine.evolve_clock == 1.0


def test_only_closed_trades_of_the_bots_count(engine):
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    by_hand(engine)
    engine.trade_by_hand("close", percent=100)
    assert engine.closed_since_evolve == 0
    engine._close_position(engine.bot(AGG), now + 1)
    step(engine, 3000, ts=now + 1)
    assert engine.closed_since_evolve == 1


def test_evolution_keeps_accounts_and_trades_and_is_recorded(engine, monkeypatch):
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    step(engine, 3000, ts=now + 1)
    before = {b.portfolio_id: (b.portfolio.total_equity, b.portfolio.position_qty) for b in engine.bots}
    better = evolution.propose

    def propose(pid, genome, history):
        plan = better(pid, genome, history)
        genes = {**{g: getattr(genome, g) for g in RULE_GENES}, "stop_atr": genome.stop_atr + 0.5}
        return replace(plan, genes=genes) if pid == AGG else plan

    monkeypatch.setattr(evolution, "propose", propose)
    assert engine.evolve_now() is True
    wait_for(lambda: engine.generation == 2 and not engine._runs("evolution"))
    assert {b.portfolio_id: (b.portfolio.total_equity, b.portfolio.position_qty) for b in engine.bots} == before
    assert len(engine.fill_records) == 5 and engine.evolve_clock == 0.0 == engine.closed_since_evolve
    assert engine.state["evolution"]["events"][-1]["to_gen"] == 2
    saved = engine.storage._run(lambda db: db.execute("SELECT generation, records FROM generations").fetchall())
    assert [row[0] for row in saved] == [2] and len(json.loads(saved[0][1])) == 5


def test_evolution_works_on_real_candles_beside_the_market(engine):
    engine.book.load_quarters(made_up_market(days=20), DAY + 21 * 86400)
    began = time.monotonic()
    assert engine.evolve_now() and not engine.evolve_now()  # one at a time
    with engine.lock:
        pass  # the market does not wait for the review
    assert time.monotonic() - began < 1.0
    wait_for(lambda: engine.generation == 2, 60)
    assert all(RULES[b.portfolio_id].genes[k].low <= v <= RULES[b.portfolio_id].genes[k].high for b in engine.bots for k, v in b.rule_genes.items())


# --- Saving -------------------------------------------------------------------------------------------


def test_the_session_is_saved_every_minute_and_after_what_the_user_does(engine, monkeypatch):
    saved = []
    save = engine.storage.save_session_snapshot
    monkeypatch.setattr(engine.storage, "save_session_snapshot", lambda s: saved.append(1) or save(s))
    now = step(engine, 3000)
    assert not saved
    step(engine, 3000, ts=now + live_engine.AUTOSAVE_SEC + 1)
    assert len(saved) == 1
    by_hand(engine)
    step(engine, 3000)
    assert len(saved) == 2


def test_a_failed_save_is_reported_and_tried_again(engine, monkeypatch, caplog):
    def fail(_):
        raise OSError("disk full")

    monkeypatch.setattr(engine.storage, "save_session_snapshot", fail)
    assert engine.save_session_state() is False and "disk full" in caplog.text


def test_a_stopped_arena_changes_nothing_any_more(engine):
    now = step(engine, 3000)
    open_all(engine, 3000, now)
    engine.stop()
    assert len(engine.storage.db_path.read_bytes()) > 0
    assert engine.save_session_state() is False  # it can never write over the session of the arena that took its place
    assert engine.evolve_now() is False and engine.refresh_news() is False
    storage = ArenaStorage()
    assert storage.last_fill_seq() == 5 and storage.load_session_snapshot() is None  # its trades were written down at the end
    storage.close()


def test_stopping_does_not_wait_for_slow_work(engine, monkeypatch):
    monkeypatch.setattr(live_engine, "STOP_WAIT_SEC", 0.3)
    release = threading.Event()
    engine._begin("news", release.wait)
    began = time.monotonic()
    engine.stop()
    release.set()
    assert time.monotonic() - began < 1.0


# --- The database ------------------------------------------------------------------------------------------


def test_a_broken_connection_is_opened_again(engine):
    first, tries = engine.storage._connection, []

    def work(db):
        tries.append(db)
        if len(tries) == 1:
            raise sqlite3.OperationalError("disk I/O error")
        return db.execute("SELECT 7").fetchone()[0]

    assert engine.storage._run(work) == 7 and tries[0] is first and tries[1] is engine.storage._connection is not first


def test_the_table_with_old_candles_goes_away(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE candles_1m (timestamp REAL)")
    db.close()
    storage = ArenaStorage(path)
    assert storage._run(lambda db: db.execute("SELECT name FROM sqlite_master WHERE name = 'candles_1m'").fetchall()) == []
    storage.close()
