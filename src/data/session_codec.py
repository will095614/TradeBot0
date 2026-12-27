"""A session as it is saved between two starts, and how the engine goes on from it."""
from __future__ import annotations

from dataclasses import asdict, replace
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, Dict, List, Optional
import logging
import math
import time

from src.arena.order import ExecutionReason, FillEvent, OrderSide, OrderTicket, OrderType, PositionSide
from src.arena.portfolio import ZERO
from src.competitors.base import RULE_GENES

if TYPE_CHECKING:
    from src.data.live_engine import LiveArenaEngine

logger = logging.getLogger(__name__)

SCHEMA = 2
MONEY = (
    "initial_cash", "cash", "position_qty", "avg_entry_price", "open_position_entry_fee", "margin_locked", "current_market_price",
    "realized_pnl", "total_fees_paid", "gross_profit", "gross_loss", "peak_equity", "max_drawdown_pct",
)
CAN_BE_NEGATIVE = ("cash", "realized_pnl", "peak_equity")
COUNTS = ("win_count", "loss_count", "breakeven_count", "total_fills")
SAVED_POINTS = 1000  # of each equity curve: the last ten days
SAVED_FILLS = 200


def _plain(value: Any) -> Any:
    """Decimals as text, so that not a cent is lost."""
    return str(value) if isinstance(value, Decimal) else getattr(value, "value", value)


def _record(thing: Any) -> Dict[str, Any]:
    """An order or a trade as plain values."""
    return {name: _plain(value) for name, value in asdict(thing).items()}


def _money(raw: Any, negative: bool = False) -> Decimal:
    """A number of a saved session. Raises ValueError for anything that is not one."""
    try:
        value = Decimal(str(raw))
    except InvalidOperation:
        raise ValueError(f"not a number: {raw!r}") from None
    if not value.is_finite() or value < ZERO and not negative:
        raise ValueError(f"impossible number: {raw!r}")
    return value


def _moment(raw: Any) -> float:
    ts = float(raw)
    if not math.isfinite(ts) or ts < 0.0:
        raise ValueError(f"impossible time: {raw!r}")
    return ts


def _level(raw: Any) -> Optional[Decimal]:
    """A price that may be missing."""
    return _money(raw) or None if raw is not None else None


def _order(data: Dict[str, Any]) -> OrderTicket:
    return OrderTicket(
        portfolio_id=str(data["portfolio_id"]),
        symbol=str(data["symbol"]),
        side=OrderSide(data["side"]),
        order_type=OrderType(data["order_type"]),
        qty=_money(data["qty"]),
        price=_level(data["price"]),
        stop_loss=_level(data.get("stop_loss")),
        take_profit=_level(data.get("take_profit")),
        reason=ExecutionReason(data["reason"]),
        order_id=str(data["order_id"]),
        timestamp=_moment(data["timestamp"]),
    )


def _fill(data: Dict[str, Any]) -> FillEvent:
    return FillEvent(
        order_id=str(data["order_id"]),
        portfolio_id=str(data["portfolio_id"]),
        symbol=str(data["symbol"]),
        side=OrderSide(data["side"]),
        qty=_money(data["qty"]),
        price=_money(data["price"]),
        fee=_money(data["fee"]),
        timestamp=_moment(data["timestamp"]),
        realized_pnl=_money(data["realized_pnl"], negative=True),
        reason=ExecutionReason(data["reason"]),
        fill_seq=int(data["fill_seq"]),
        entry_price=_level(data.get("entry_price")),
        position_side=PositionSide(data["position_side"]),
    )


def _event(data: Dict[str, Any]) -> Dict[str, Any]:
    return {"ts": _moment(data["ts"]), "to_gen": int(data["to_gen"]), "summary": str(data["summary"])}


def _read(make: Any, raw: Any) -> List[Any]:
    """Every readable entry of a list. A damaged one is left out."""
    out = []
    for data in raw if isinstance(raw, list) else []:
        try:
            out.append(make(data))
        except (KeyError, TypeError, ValueError) as e:
            logger.debug("Left out of the restored session: %s", e)
    return out


# --- Saving ---------------------------------------------------------------------------------


def snapshot_of(engine: LiveArenaEngine) -> Dict[str, Any]:
    """Everything needed to go on later. The caller holds the engine's lock."""
    broker = engine.broker
    seats = []
    for seat in engine.seats:
        p = seat.portfolio
        seats.append({
            "portfolio_id": seat.portfolio_id,
            **{name: str(getattr(p, name)) for name in MONEY},
            **{name: getattr(p, name) for name in COUNTS},
            "position_side": p.position_side.value,
            "is_circuit_breaker_tripped": p.is_circuit_breaker_tripped,
            "equity_history": [[ts, str(equity)] for ts, equity in p.equity_history[-SAVED_POINTS:]],
            "genome": {name: _plain(value) for name, value in asdict(seat.genome).items()},
            "trail": {"distance": str(seat.trail_distance), "best_price": str(seat.best_price)},
        })
    return {
        "schema_version": SCHEMA,
        "saved_at": time.time(),
        "generation": engine.generation,
        "competitors": seats,
        "active_stops": {pid: _record(order) for pid, order in broker.active_stops.items()},
        "active_targets": {pid: _record(order) for pid, order in broker.active_targets.items()},
        "pending_orders": {oid: _record(order) for oid, order in broker.pending_orders.items()},
        "position_entry_ts": dict(engine.position_entry_ts),
        "fill_records": [_record(f) for f in engine.fill_records[-SAVED_FILLS:]],
        "evolution_events": list(engine.evolution_events),
        "auto_evolve_enabled": engine.auto_evolve_enabled,
        "auto_evolve_interval_sec": engine.auto_evolve_interval_sec,
        "evolve_clock_sec": engine.evolve_clock,
        "closed_trades_since_evolve": engine.closed_since_evolve,
    }


# --- Going on -----------------------------------------------------------------------------------


def _seat_values(seat: Any, saved: Dict[str, Any]) -> Dict[str, Any]:
    """The checked values for one account, in the names of its attributes."""
    fresh = seat.portfolio
    values: Dict[str, Any] = {name: _money(saved.get(name, getattr(fresh, name)), name in CAN_BE_NEGATIVE) for name in MONEY}
    values.update({name: max(0, int(saved.get(name, 0))) for name in COUNTS})
    values["is_circuit_breaker_tripped"] = bool(saved.get("is_circuit_breaker_tripped"))
    side = PositionSide(saved["position_side"])
    if values["position_qty"] > ZERO:
        values["position_side"] = PositionSide.LONG if side == PositionSide.FLAT else side
    else:  # a flat account locks nothing
        values.update(position_side=PositionSide.FLAT, avg_entry_price=ZERO, open_position_entry_fee=ZERO, margin_locked=ZERO)
    values["equity_history"] = _read(lambda point: (_moment(point[0]), _money(point[1], negative=True)), saved.get("equity_history"))
    return values


def _genome(seat: Any, saved: Dict[str, Any]) -> Any:
    """The settings to go on with. Size and risk belong to the seat; only what evolution or the user changed is
    taken over. Before version 4 the bots had other rules, so from those sessions only the generation is."""
    genes = {name: float(saved.get(name, 0.0)) for name in RULE_GENES} if "stop_atr" in saved else {}
    leverage = _money(saved.get("leverage", 1)) if seat.portfolio_id == "you" else seat.genome.leverage
    try:
        return replace(seat.genome, generation=int(saved.get("generation", 1)), leverage=leverage, **genes)
    except (TypeError, ValueError) as e:
        logger.warning("%s keeps its own settings, the saved ones are damaged: %s", seat.title, e)
        return seat.genome


def restore(engine: LiveArenaEngine, snapshot: Dict[str, Any]) -> bool:
    """Puts a saved session back. Everything is read and checked first, so a damaged one changes nothing."""
    try:
        saved = {s["portfolio_id"]: s for s in snapshot["competitors"]}
        accounts = []
        for seat in engine.seats:
            data = saved.get(seat.portfolio_id)
            if data is not None:
                trail = data.get("trail") or {}
                accounts.append((
                    seat, _seat_values(seat, data), _genome(seat, data.get("genome") or {}),
                    _money(trail.get("distance", 0)), _money(trail.get("best_price", 0)),
                ))
        holding = {seat.portfolio_id for seat, values, *_ in accounts if values["position_qty"] > ZERO}

        def orders(name: str) -> Dict[str, OrderTicket]:
            return {o.portfolio_id: o for o in _read(_order, list((snapshot.get(name) or {}).values())) if o.portfolio_id in holding}

        stops, targets = orders("active_stops"), orders("active_targets")
        waiting = {o.order_id: o for o in _read(_order, list((snapshot.get("pending_orders") or {}).values()))}
        entered = {pid: _moment(ts) for pid, ts in (snapshot.get("position_entry_ts") or {}).items() if pid in holding}
        interval = max(60, int(snapshot.get("auto_evolve_interval_sec") or engine.auto_evolve_interval_sec))
        clock = _moment(snapshot.get("evolve_clock_sec", 0.0))
        closed = max(0, int(snapshot.get("closed_trades_since_evolve") or 0))
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        logger.error("The saved session is damaged and was not restored: %s", e)
        return False

    for seat, values, genome, distance, best in accounts:
        for name, value in values.items():
            setattr(seat.portfolio, name, value)
        seat.genome, seat.portfolio.leverage, seat.portfolio.metrics_cache = genome, genome.leverage, None
        seat.trail_distance, seat.best_price = distance, best
    broker = engine.broker
    broker.active_stops, broker.active_targets, broker.pending_orders = stops, targets, waiting
    broker.current_price = max((values["current_market_price"] for _, values, *_ in accounts), default=ZERO)
    engine.position_entry_ts = entered
    engine.fill_records = _read(_fill, snapshot.get("fill_records"))
    engine.evolution_events = _read(_event, snapshot.get("evolution_events"))[-24:]
    engine.auto_evolve_enabled = bool(snapshot.get("auto_evolve_enabled", True))
    engine.auto_evolve_interval_sec, engine.evolve_clock, engine.closed_since_evolve = interval, clock, closed
    broker.reset_seq(max((f.fill_seq for f in engine.fill_records), default=0))
    logger.info("Going on with generation %d of the saved session", engine.generation)
    return True
