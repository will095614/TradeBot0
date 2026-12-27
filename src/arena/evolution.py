"""Evolution of the bots' settings.

Each bot changes only its own rule. Variants near its present settings are replayed on the past 80 days, with
the same rules, filters and costs as in live trading. A variant replaces the present settings only if it scores
clearly better on the older 60% and again on the newer 40%, which played no part in choosing it. Otherwise
nothing changes.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple
import random

import numpy as np

from src.arena.leaderboard import CompetitorStats
from src.competitors.signals import RULES, Candles, backtest, genes_of

if TYPE_CHECKING:
    from src.competitors.base import BaseCompetitor, CompetitorGenome

DAY = 86400.0
TEST_DAYS = 80  # past days every variant is replayed on
WARMUP_DAYS = 11  # candles before that, so the averages have settled
TRAIN_SHARE = 0.6  # the older part finds the variant, the newer part has to confirm it
MIN_TEST_DAYS = 30
MIN_TRADES = 10
MARGIN = 0.6  # how much better a variant must score, on both parts
VARIANTS = 6
SEED_SALT = 20261113


@dataclass(frozen=True)
class Proposal:
    """What a review of one bot found. changed: the genes that move, none when it keeps its settings."""
    portfolio_id: str
    genes: Dict[str, float]
    changed: Tuple[str, ...]
    tested: int
    note: str


def seed_for(end: float) -> int:
    """The variants depend only on the bot and the date of the newest candle. Evolving ten times a day
    therefore tests the same few variants, instead of trying until one of them wins by luck."""
    return SEED_SALT + int(end // DAY) * 97


def score(results: np.ndarray) -> float:
    """Average result per trade in R against its spread, growing with the number of trades."""
    n = len(results)
    return float(results.mean() / (results.std() + 0.5) * n ** 0.5) if n > 1 else -9.0


def _variant(pid: str, genes: Dict[str, float], rng: random.Random) -> Dict[str, float]:
    """Moves one or two genes by one or two steps, inside the ranges of the rule."""
    out = dict(genes)
    for name in rng.sample(list(genes), rng.choice([1, 2])):
        g = RULES[pid].genes[name]
        out[name] = round(min(g.high, max(g.low, out[name] + rng.choice([-2, -1, 1, 2]) * g.step)), 4)
    return out


def propose(pid: str, genome: CompetitorGenome, history: Optional[Candles]) -> Proposal:
    """Tests variants of one bot on past candles. Changes nothing itself."""
    now = genes_of(pid, genome)
    end = float(history.t[-1]) + history.sec if history is not None and len(history) else 0.0
    begin = max(end - TEST_DAYS * DAY, float(history.t[0]) + WARMUP_DAYS * DAY) if end else 0.0
    if end - begin < MIN_TEST_DAYS * DAY:
        return Proposal(pid, now, (), 0, "kept its settings (not enough price history to test changes)")
    first = int(np.searchsorted(history.t, begin - WARMUP_DAYS * DAY))
    window = Candles(history.sec, *(getattr(history, name)[first:] for name in "tohlc"))
    middle = begin + (end - begin) * TRAIN_SHARE

    def results(genes: Dict[str, float]) -> Tuple[np.ndarray, np.ndarray]:
        rows = backtest(pid, window, genes)
        rows = rows[rows[:, 0] >= begin]
        older = rows[:, 0] < middle
        return rows[older, 1], rows[~older, 1]

    rng = random.Random(seed_for(end) + sum(map(ord, pid)))
    variants = [_variant(pid, now, rng) for _ in range(VARIANTS)] + [genes_of(pid)]
    variants = [v for k, v in enumerate(variants) if v != now and v not in variants[:k]]
    old_train, old_check = map(score, results(now))
    best: Optional[Tuple[float, float, Dict[str, float], int]] = None
    for genes in variants:
        train, check = results(genes)
        trades = len(train) + len(check)
        if trades >= MIN_TRADES and score(train) > old_train + MARGIN and (best is None or score(train) > best[0]):
            best = (score(train), score(check), genes, trades)
    if best is None or best[1] <= old_check + MARGIN:
        why = "none was clearly better" if best is None else "the best one failed on newer prices"
        return Proposal(pid, now, (), len(variants), f"kept its settings (tested {len(variants)} variants, {why})")
    changed = tuple(k for k in now if now[k] != best[2][k])
    moves = ", ".join(f"{RULES[pid].genes[k].shown_as} {now[k]:g} -> {best[2][k]:g}" for k in changed)
    return Proposal(pid, best[2], changed, len(variants), f"changed {moves} (better on older and newer prices, {best[3]} test trades)")


def next_generation(
    bots: Sequence[BaseCompetitor], rankings: Sequence[CompetitorStats], proposals: Dict[str, Proposal], keep_accounts: bool = True
) -> Tuple[int, List[Dict[str, Any]]]:
    """Every bot takes over what its review found. Returns the number of the new generation and one record
    for each bot, in the order of the ranking."""
    generation = max(b.genome.generation for b in bots) + 1
    by_id = {b.portfolio_id: b for b in bots}
    records: List[Dict[str, Any]] = []
    for place in rankings:
        bot, plan = by_id[place.portfolio_id], proposals[place.portfolio_id]
        bot.start_generation(replace(bot.genome, generation=generation, **(plan.genes if plan.changed else {})), keep_accounts)
        records.append({
            "portfolio_id": bot.portfolio_id,
            "name": bot.title,
            "rank": place.rank,
            "roi_pct": float(place.roi_pct),
            "max_dd_pct": float(place.max_drawdown_pct),
            "sharpe": place.sharpe_ratio,
            "fitness": place.fitness_score,
            "changed_genes": list(plan.changed),
            "variants_tested": plan.tested,
            "note": plan.note,
            "genome": {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(bot.genome).items()},
        })
    return generation, records
