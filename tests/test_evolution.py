"""How the settings of the bots evolve."""
from dataclasses import asdict
from decimal import Decimal
import random

import numpy as np
import pytest

from src.arena import evolution
from src.arena.leaderboard import Leaderboard
from src.competitors.bots import ALL_BOTS, AggressiveCompetitor, ConservativeCompetitor
from src.competitors.signals import RULES, Candles, genes_of
from trading_helpers import rows


def _arena():
    """The five bots, the trend bot leading."""
    bots = [cls() for cls in ALL_BOTS]
    for bot, cash in zip(bots, ("79000.00", "105000.00", "118000.00", "101000.00", "99000.00")):
        bot.portfolio.cash = Decimal(cash)
        bot.portfolio.update_market_price(Decimal("2500.00"), timestamp=1000.0)
    return bots, Leaderboard.get_rankings({b.portfolio_id: b.portfolio for b in bots})


def _review(bots, history=None):
    return {b.portfolio_id: evolution.propose(b.portfolio_id, b.genome, history) for b in bots}


def test_the_next_generation_keeps_the_accounts_or_starts_them_anew():
    bots, rankings = _arena()
    before = {b.portfolio_id: (b.rule_genes, b.portfolio.total_equity) for b in bots}
    generation, records = evolution.next_generation(bots, rankings, _review(bots))
    assert generation == 2 and all(b.genome.generation == 2 for b in bots)
    assert {b.portfolio_id: (b.rule_genes, b.portfolio.total_equity) for b in bots} == before  # nothing to test on: all kept
    assert [r["portfolio_id"] for r in records] == [r.portfolio_id for r in rankings] and records[0]["name"] == "Trailing Guard"
    evolution.next_generation(bots, rankings, _review(bots), keep_accounts=False)
    assert all(b.portfolio.total_equity == Decimal("100000.00") for b in bots)


def test_a_bot_that_was_stopped_trades_again_in_the_next_generation():
    bots, _ = _arena()
    p = bots[2].portfolio
    p.peak_equity, p.max_drawdown_pct, p.is_circuit_breaker_tripped = Decimal("140000"), Decimal("16.00"), True
    evolution.next_generation(bots, Leaderboard.get_rankings({b.portfolio_id: b.portfolio for b in bots}), _review(bots))
    assert (p.is_circuit_breaker_tripped, p.max_drawdown_pct, p.peak_equity, p.total_equity) == (False, Decimal("0.00"), Decimal("118000.00"), Decimal("118000.00"))
    p.update_market_price(Decimal("2500.00"), timestamp=2000.0)
    assert p.max_drawdown_pct == Decimal("0.00")  # and it stays that way


# --- What a review may change ---------------------------------------------------

DAY = 1_767_225_600.0
HISTORY = Candles.of(rows([3000.0 + (i % 7) for i in range(95 * 96)], DAY))
END = DAY + 95 * 86400.0


def _fake_results(monkeypatch, older, newer):
    """Makes the replay report the given average result per trade for each set of genes."""
    middle = END - 80 * 86400 * 0.4
    tested = []

    def fake(pid, candles, genes):
        tested.append(dict(genes))
        assert candles.t[-1] + 900 == END and candles.t[0] >= END - 91 * 86400  # nothing but the past
        spread = np.array([-0.1, 0.1] * 5)
        old = np.column_stack([np.linspace(middle - 86400, middle - 1, 10), older(genes) + spread])
        new = np.column_stack([np.linspace(middle + 1, middle + 86400, 10), newer(genes) + spread])
        return np.vstack([old, new])

    monkeypatch.setattr("src.arena.evolution.backtest", fake)
    return tested


def test_a_variant_that_wins_on_both_parts_is_adopted(monkeypatch):
    default = genes_of("comp_agg")
    better = lambda g: 0.0 if g == default else 0.5  # noqa: E731
    _fake_results(monkeypatch, better, better)
    comp = AggressiveCompetitor()
    plan = evolution.propose("comp_agg", comp.genome, HISTORY)
    assert plan.changed and set(plan.changed) == {k for k in default if plan.genes[k] != default[k]}
    for k, g in RULES["comp_agg"].genes.items():
        assert g.low <= plan.genes[k] <= g.high
        assert abs(plan.genes[k] - default[k]) <= 2 * g.step + 1e-9  # a small move, not a jump
    assert "better on older and newer prices" in plan.note


def test_a_variant_that_only_wins_on_the_older_part_is_refused(monkeypatch):
    default = genes_of("comp_agg")
    _fake_results(monkeypatch, lambda g: 0.0 if g == default else 0.9, lambda g: 0.0)
    plan = evolution.propose("comp_agg", AggressiveCompetitor().genome, HISTORY)
    assert plan.changed == () and plan.genes == default
    assert "failed on newer prices" in plan.note


def test_a_small_advantage_is_not_enough(monkeypatch):
    default = genes_of("comp_agg")
    _fake_results(monkeypatch, lambda g: 0.0 if g == default else 0.05, lambda g: 0.0 if g == default else 0.05)
    assert evolution.propose("comp_agg", AggressiveCompetitor().genome, HISTORY).changed == ()


def test_evolving_again_on_the_same_day_tests_the_same_variants(monkeypatch):
    """Otherwise pressing the button often enough would let a lucky variant win."""
    tested = _fake_results(monkeypatch, lambda g: 0.0, lambda g: 0.0)
    genome = AggressiveCompetitor().genome
    evolution.propose("comp_agg", genome, HISTORY)
    first, tested[:] = list(tested), []
    evolution.propose("comp_agg", genome, HISTORY)
    assert tested == first and 2 <= len(first) <= 8
    assert evolution.seed_for(END) == evolution.seed_for(END + 3600) != evolution.seed_for(END + 86400)


@pytest.mark.parametrize("days", [0, 5, 40])
def test_short_history_changes_nothing(days):
    history = Candles.of(rows([3000.0] * max(1, days * 96), DAY)) if days else None
    plan = evolution.propose("comp_cons", ConservativeCompetitor().genome, history)
    assert (plan.changed, plan.tested) == ((), 0)
    assert "not enough price history" in plan.note


def test_a_bot_only_ever_changes_its_own_rule(monkeypatch):
    """Size, risk, leverage and the other bots stay untouched."""
    default = genes_of("comp_agg")
    better = lambda g: 0.5 if set(g) == set(default) and g != default else 0.0  # noqa: E731
    _fake_results(monkeypatch, better, better)
    bots, rankings = _arena()
    before = {b.portfolio_id: asdict(b.genome) for b in bots}
    _, records = evolution.next_generation(bots, rankings, _review(bots, HISTORY))
    for bot in bots:
        now = asdict(bot.genome)
        assert all(now[k] == before[bot.portfolio_id][k] for k in ("position_ratio", "risk_per_trade_pct", "leverage", "news_sensitivity"))
        assert now["generation"] == 2
    assert {r["portfolio_id"]: bool(r["changed_genes"]) for r in records} == {b.portfolio_id: b.portfolio_id == "comp_agg" for b in bots}


def test_real_replay_runs_on_a_full_history():
    """No fakes: a review on 95 days of made-up prices stays inside the rule's ranges."""
    rng, price, closes = random.Random(8), 3000.0, []
    for i in range(95 * 96):
        price *= 1.0 + rng.gauss(0.0, 0.0025) + (0.0004 if (i // 200) % 2 else -0.0004)
        closes.append(price)
    history = Candles.of(rows(closes, DAY, wick=3.0))
    for bot in ALL_BOTS[:3]:
        plan = evolution.propose(bot.portfolio_id, bot.GENOME, history)
        assert plan.tested >= 2
        assert all(RULES[bot.portfolio_id].genes[k].low <= v <= RULES[bot.portfolio_id].genes[k].high for k, v in plan.genes.items())
