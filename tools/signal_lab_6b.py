"""Locked Signal Lab section 6b exposure-matched test.

Reuses the exact moving-block bootstrap function from signal_lab_runner.py.
No strategy execution, holdout access, parameter tuning, or network access occurs.
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path

from signal_lab_runner import boot

DAY_MS = 86_400_000
CAPITAL_USD = 500.0
ROUND_TRIP_COST = 0.0012
ASSETS = ("BTCUSDT", "ETHUSDT", "ADAUSDT", "SOLUSDT", "XRPUSDT")


def _utc_day(ms: int) -> int:
    return int(ms) // DAY_MS


def _validate_trade(row: dict, asset: str) -> None:
    required = ("entry_time", "exit_time", "notional", "pnl_usd")
    missing = [key for key in required if key not in row]
    if missing:
        raise ValueError(f"{asset} trade missing required fields: {', '.join(missing)}")
    entry, exit_ = int(row["entry_time"]), int(row["exit_time"])
    notional, pnl = float(row["notional"]), float(row["pnl_usd"])
    if exit_ < entry:
        raise ValueError(f"{asset} trade exit_time precedes entry_time")
    if not isfinite(notional) or notional < 0 or not isfinite(pnl):
        raise ValueError(f"{asset} trade has invalid notional or pnl_usd")


def _asset_exposure(trades: list[dict], first_day: int, last_day: int,
                    initial_capital: float) -> tuple[float, dict, dict]:
    """Return mean ē, daily ē, and realized daily net returns for one asset."""
    for row in trades:
        _validate_trade(row, "asset")

    exposure_by_day = {}
    strategy_return_by_day = {}
    for day in range(first_day, last_day + 1):
        day_start, day_end = day * DAY_MS, (day + 1) * DAY_MS
        realized_before = sum(
            float(t["pnl_usd"]) for t in trades
            if int(t["exit_time"]) < day_start
        )
        beginning_capital = float(initial_capital) + realized_before
        if not isfinite(beginning_capital) or beginning_capital <= 0:
            raise ValueError(
                f"non-positive beginning-of-day capital for UTC day {day}: "
                f"{beginning_capital}"
            )

        open_notional = sum(
            float(t["notional"]) for t in trades
            if int(t["entry_time"]) < day_end and int(t["exit_time"]) >= day_start
        )
        exposure_by_day[day] = open_notional / beginning_capital

        realized_today = sum(
            float(t["pnl_usd"]) for t in trades
            if day_start <= int(t["exit_time"]) < day_end
        )
        strategy_return_by_day[day] = realized_today / beginning_capital

    mean_exposure = (
        sum(exposure_by_day.values()) / len(exposure_by_day)
        if exposure_by_day else 0.0
    )
    return mean_exposure, exposure_by_day, strategy_return_by_day


def exposure_matched_test(trades_by_asset: dict[str, list[dict]],
                          daily_rows_by_asset: dict[str, list[dict]],
                          initial_capital: float = CAPITAL_USD) -> dict:
    """Compute section 6b on the equal-weight five-asset portfolio.

    The one-time comparator cost is charged on the first common evaluation
    return day. This convention is fixed in code before any candidate result.
    """
    if not isfinite(float(initial_capital)) or float(initial_capital) <= 0:
        raise ValueError("initial_capital must be finite and strictly positive")

    close_by_asset = {}
    ranges = []
    for asset in ASSETS:
        rows = daily_rows_by_asset.get(asset, [])
        if len(rows) < 2:
            raise ValueError(f"{asset}: at least two daily candles are required")
        closes = {}
        for row in rows:
            day = _utc_day(row["open_time"])
            close = float(row["close"])
            if not isfinite(close) or close <= 0:
                raise ValueError(f"{asset}: invalid daily close on UTC day {day}")
            if day in closes:
                raise ValueError(f"{asset}: duplicate daily candle date {day}")
            closes[day] = close
        days = sorted(closes)
        close_by_asset[asset] = closes
        ranges.append((days[0], days[-1]))

    first_day = max(start for start, _ in ranges)
    last_day = min(end for _, end in ranges)
    valid_days = [
        day for day in range(first_day + 1, last_day + 1)
        if all(day in close_by_asset[a] and day - 1 in close_by_asset[a]
               for a in ASSETS)
    ]
    if len(valid_days) < 2:
        raise ValueError("insufficient common daily return observations")

    exposures = {}
    strategy_returns_by_asset = {}
    for asset in ASSETS:
        exposure, _, strategy_returns = _asset_exposure(
            trades_by_asset.get(asset, []), first_day, last_day,
            float(initial_capital)
        )
        exposures[asset] = exposure
        strategy_returns_by_asset[asset] = strategy_returns

    diffs = []
    for day in valid_days:
        portfolio_diff = 0.0
        for asset in ASSETS:
            asset_return = (
                close_by_asset[asset][day] / close_by_asset[asset][day - 1] - 1.0
            )
            comparator_return = exposures[asset] * asset_return
            if day == valid_days[0]:
                comparator_return -= exposures[asset] * ROUND_TRIP_COST
            strategy_return = strategy_returns_by_asset[asset].get(day, 0.0)
            portfolio_diff += strategy_return - comparator_return
        diffs.append(portfolio_diff / len(ASSETS))

    observed, p_value = boot(diffs, B=10000, L=5, seed=20261109)
    return {
        "status": "COMPUTED",
        "section": "6b",
        "exposure_per_asset": exposures,
        "evaluation_days": len(valid_days),
        "one_time_cost_day_utc": datetime.fromtimestamp(
            valid_days[0] * 86400, tz=timezone.utc
        ).date().isoformat(),
        "mean_daily_strategy_minus_comparator": observed,
        "p_one_sided": p_value,
        "bootstrap": {
            "implementation": "tools/signal_lab_runner.py:boot",
            "type": "moving_block",
            "block_calendar_days": 5,
            "repetitions": 10000,
            "seed": 20261109,
            "tail": "one_sided"
        },
        "research_only": True,
        "live_orders": False
    }


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in ("15m", "1h", "4h", "1d"):
        raise SystemExit("usage: python tools/signal_lab_6b.py <15m|1h|4h|1d>")
    timeframe = sys.argv[1]
    trade_path = Path("signal_lab/reports") / f"dev_multi_{timeframe}_trades.jsonl"
    if not trade_path.exists():
        raise FileNotFoundError(f"missing candidate trade log: {trade_path}")
    trades_by_asset = {asset: [] for asset in ASSETS}
    with trade_path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            asset = row.get("asset")
            if asset not in trades_by_asset:
                continue
            _validate_trade(row, asset)
            trades_by_asset[asset].append(row)

    daily_rows_by_asset = {}
    for asset in ASSETS:
        path = Path("signal_lab/data") / f"{asset}_1d.csv"
        if not path.exists():
            raise FileNotFoundError(f"missing daily OHLC file: {path}")
        with path.open(newline="", encoding="utf-8") as handle:
            daily_rows_by_asset[asset] = [
                {"open_time": int(row["open_time"]), "close": float(row["close"])}
                for row in csv.DictReader(handle)
            ]

    result = exposure_matched_test(trades_by_asset, daily_rows_by_asset)
    result["timeframe"] = timeframe
    result["trade_log"] = str(trade_path)
    result["research_only"] = True
    result["live_orders"] = False
    output = Path("signal_lab/reports") / f"exposure_matched_6b_{timeframe}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
