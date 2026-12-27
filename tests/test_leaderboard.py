"""The ranking and what it measures."""
from decimal import Decimal as D
import math

import pytest

from src.arena import leaderboard
from src.arena.leaderboard import PERIODS_PER_YEAR, Leaderboard
from src.arena.order import FillEvent, OrderSide
from src.arena.portfolio import Portfolio

QUARTER = 900.0
MIXED = [100000, 101000, 99000, 102000, 98000, 103000]
UP = [100000, 101000, 102500, 104000, 105500]


def account(curve=(), pid="p", cash="100000.00") -> Portfolio:
    p = Portfolio(pid, pid, D(cash))
    p.equity_history = [(i * QUARTER, D(v)) for i, v in enumerate(curve)]
    return p


def ratios(p):
    return Leaderboard.calculate_sharpe_and_sortino(p)


def test_the_richest_seat_leads_and_ties_go_to_the_fitter_one():
    rich = {name: account(cash=cash, pid=name) for name, cash in (("a", "100000"), ("b", "105000"), ("c", "92000"), ("d", "118000"))}
    assert [(r.portfolio_id, r.rank) for r in Leaderboard.get_rankings(rich)] == [("d", 1), ("b", 2), ("a", 3), ("c", 4)]
    even = {"calm": account(pid="calm"), "wild": account(pid="wild")}
    even["wild"].max_drawdown_pct = D("9")
    assert [r.portfolio_id for r in Leaderboard.get_rankings(even)] == ["calm", "wild"]
    even["calm"].is_circuit_breaker_tripped = True
    assert [(r.portfolio_id, r.status) for r in Leaderboard.get_rankings(even)] == [("wild", "ACTIVE"), ("calm", "CIRCUIT_TRIPPED")]


def test_sharpe_and_sortino_are_what_the_textbook_says():
    curve = [100000, 101000, 99000, 101500, 98500, 100150]
    returns = [b / a - 1 for a, b in zip(curve, curve[1:])]
    mean = sum(returns) / len(returns)
    spread = math.sqrt(sum((r - mean) ** 2 for r in returns) / (len(returns) - 1))
    losses = math.sqrt(sum(r * r for r in returns if r < 0) / len(returns))
    year = math.sqrt(PERIODS_PER_YEAR)
    assert ratios(account(curve)) == (round(mean / spread * year, 2), round(mean / losses * year, 2))
    assert ratios(account(MIXED)) == (25.0, 25.0)  # more than that says nothing


def test_points_every_second_do_not_change_the_ratios():
    """Only the last value of each quarter of an hour counts, however often the price moved in between."""
    p = account(MIXED)
    fine = account()
    fine.equity_history = [(t + s, v + D(s % 7)) for t, v in p.equity_history for s in range(0, 800, 40)] + p.equity_history
    fine.equity_history = sorted((t if t % QUARTER else t + 899.0, v) for t, v in fine.equity_history)
    assert ratios(fine) == ratios(p)


def test_without_a_loss_sortino_is_unknown_and_counts_as_zero():
    sharpe, sortino = ratios(account(UP))
    assert sharpe > 0 and sortino is None
    row, = Leaderboard.get_rankings({"p": account(UP)})
    assert row.sortino_ratio == 0.0 and row.fitness_score == Leaderboard.calculate_fitness(0.0, 0.0, sharpe, 0.0, False)


@pytest.mark.parametrize("curve", [[], [100000], [100000] * 9, [100000, 101000]])
def test_a_quiet_account_has_no_ratios_yet(curve):
    assert ratios(account(curve)) == (0.0, 0.0)


def test_the_ratios_are_calculated_once_a_minute_or_after_a_trade(monkeypatch):
    clock, count = [1000.0], []
    monkeypatch.setattr(leaderboard.time, "monotonic", lambda: clock[0])
    original = leaderboard._returns
    monkeypatch.setattr(leaderboard, "_returns", lambda p: count.append(1) or original(p))
    p = account(MIXED)
    first = ratios(p)
    p.equity_history.append((9 * QUARTER, D("90000")))
    assert ratios(p) == first and len(count) == 1
    clock[0] += Leaderboard.METRICS_CACHE_TTL_SEC + 1
    second = ratios(p)
    assert second != first and len(count) == 2
    p.apply_fill(FillEvent("o", "p", "ETH/USD", OrderSide.BUY, D("0.01"), D("3500"), D("0.1"), 10 * QUARTER))
    ratios(p)
    assert len(count) == 3
    p.reset()
    assert ratios(p) == (0.0, 0.0)


def test_fitness_rewards_gains_and_punishes_risk():
    good = Leaderboard.calculate_fitness(5.0, 2.0, 1.0, 1.0, False)
    assert good > Leaderboard.calculate_fitness(5.0, 12.0, 1.0, 1.0, False)
    assert good > Leaderboard.calculate_fitness(5.0, 2.0, 1.0, 1.0, False, closed_trades=400)
    assert Leaderboard.calculate_fitness(5.0, 2.0, 1.0, 1.0, True) == good - 50


def test_trades_that_end_even_count_as_closed_but_not_as_decided():
    p = account()
    p.win_count, p.loss_count, p.breakeven_count = 3, 1, 6
    row, = Leaderboard.get_rankings({"p": p})
    assert (row.closed_trades, row.win_rate_pct) == (10, D("75.00"))
