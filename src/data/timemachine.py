"""Backtest: replays past 15-minute candles through the five bots.

Entries, stops, filters, sizing and fees are the same code as in live trading. Only the news are missing: there is
no archive of scored news.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Dict, List

from src.arena import evolution
from src.arena.broker_sim import BrokerSim
from src.arena.leaderboard import CompetitorStats, Leaderboard
from src.competitors.base import START_CASH
from src.competitors.bots import ALL_BOTS
from src.competitors.signals import BASE_SEC, MAX_COST_R, RULES, Candles, atr, cost_in_r, setups, trend_filters, trend_stop
from src.data.history import Candle, fetch_candles


def _price(value: float) -> Decimal:
    return Decimal(f"{value:.2f}")


class TimeMachineArena:
    """Five fresh accounts on an exchange of their own."""

    def __init__(self, initial_cash: Decimal = START_CASH) -> None:
        self.bots = [cls(initial_cash) for cls in ALL_BOTS]
        self.blocked = 0  # entries the trend filters kept out
        self._open_exchange()

    def _open_exchange(self) -> None:
        self.broker = BrokerSim(slippage_pct=Decimal("0.0002"), max_audit_size=5000)
        for bot in self.bots:
            self.broker.register_portfolio(bot.portfolio, bot.max_position_ratio)

    def run_simulation(self, rows: List[Candle], trend_gate: bool = True) -> List[CompetitorStats]:
        """Replays the candles and returns the final ranking.

        A setup is decided on a closed candle and filled at that candle's close. Stops and targets act on the
        following candles only. trend_gate=False switches the trend filters off for comparison.
        """
        self.blocked = 0
        base = Candles.of(rows)
        hours = base.every(3600)
        plans = {bot.portfolio_id: setups(bot.portfolio_id, base, bot.rule_genes) for bot in self.bots}
        allowed, ranges = trend_filters(base, hours), atr(base)
        guard = next(bot for bot in self.bots if bot.portfolio_id == "comp_trail").rule_genes
        ends = (hours.t + hours.sec).tolist()
        trail = {side: dict(zip(ends, trend_stop(hours, guard, side).tolist())) for side in (1, -1)}
        opened: Dict[str, float] = {}
        rest_until: Dict[str, float] = {}

        for i, row in enumerate(rows):
            ts, end = row["t"], row["t"] + BASE_SEC
            open_, high, low, close = (_price(row[name]) for name in "ohlc")
            self.broker.current_atr = _price(ranges[i])
            closed = {f.portfolio_id for f in self.broker.on_tick(close, high, low, ts, open_) if f.is_closing_fill}
            for bot in self.bots:
                pid, rule, way = bot.portfolio_id, RULES[bot.portfolio_id], bot.portfolio.direction
                if pid in closed:
                    rest_until[pid] = end + rule.rest_sec
                if way:
                    bot.follow_price(self.broker, high if way > 0 else low, ts)
                    level = trail[way].get(end) if pid == "comp_trail" else None
                    if level is not None:
                        bot.tighten_stop(self.broker, _price(level), ts)
                    if rule.hold_sec is not None and end - opened[pid] >= rule.hold_sec:
                        self.broker.submit_order(bot.exit_ticket(self.broker, ts))
                        rest_until[pid] = end + rule.rest_sec
                    continue
                setup = plans[pid].get(end)
                if setup is None or end < rest_until.get(pid, 0.0) or cost_in_r(row["c"], setup.stop) > MAX_COST_R:
                    continue
                if trend_gate and rule.filtered and not allowed[setup.side][i]:
                    self.blocked += 1
                    continue
                ticket = bot.entry_ticket(setup, close, self.broker, ts)
                fill = self.broker.submit_order(ticket) if ticket is not None else None
                if fill is not None:
                    bot.start_trail(setup, fill.price)
                    opened[pid] = end
        return Leaderboard.get_rankings(self.broker.portfolios)

    def evolve(self, rankings: List[CompetitorStats], rows: List[Candle]) -> List[str]:
        """Reviews every bot's settings on the candles and starts the next generation with fresh accounts."""
        history = Candles.of(rows)
        proposals = {bot.portfolio_id: evolution.propose(bot.portfolio_id, bot.genome, history) for bot in self.bots}
        generation, records = evolution.next_generation(self.bots, rankings, proposals, keep_accounts=False)
        self._open_exchange()
        return [f"Generation {generation}: {r['name']} {r['note']}" for r in records]


def run(generations: int = 1) -> List[CompetitorStats]:
    """The backtest of the command line: the past month, or 95 days with evolution in between."""
    rows = fetch_candles(minutes=15, days=95 if generations > 1 else 30)
    if not rows:
        raise SystemExit("No exchange returned past prices. Check the connection and try again.")
    arena = TimeMachineArena()
    rankings: List[CompetitorStats] = []
    for generation in range(1, generations + 1):
        print(f"Generation {generation}: replaying {len(rows)} candles of ETH/USD")
        rankings = arena.run_simulation(rows)
        for r in rankings:
            print(
                f"  #{r.rank} {r.name:<15} ${r.equity:>12,.2f}  {r.roi_pct:+7.2f}%  worst drop {r.max_drawdown_pct:5.2f}%  "
                f"won {r.win_rate_pct:5.1f}% of {r.closed_trades:<3}  Sharpe {r.sharpe_ratio:6.2f}  Sortino {r.sortino_ratio:6.2f}  fitness {r.fitness_score:+.2f}"
            )
        if generation < generations:
            print("\n".join(f"  {line}" for line in arena.evolve(rankings, rows)))
    print("Past results do not promise future results.")
    return rankings
