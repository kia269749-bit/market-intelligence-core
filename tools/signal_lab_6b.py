"""Locked Signal Lab section 6b exposure-matched test.

Consumes an explicit candidate trade-log path, restricts all observations to the
chronological development interval, and reuses the locked moving-block bootstrap.
No strategy execution, holdout access, parameter tuning, or network access occurs.
"""
from __future__ import annotations

import argparse
import csv
import json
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
    """Time-weighted daily open notional / beginning-of-day capital."""
    for row in trades:
        _validate_trade(row, "asset")

    exposure_by_day = {}
    strategy_return_by_day = {}
    for day in range(first_day, last_day + 1):
        day_start, day_end = day * DAY_MS, (day + 1) * DAY_MS
        realized_before = sum(
            float(t["pnl_usd"]) for t in trades
            if int(t["exit_time"]) <= day_start
        )
        beginning_capital = float(initial_capital) + realized_before
        if not isfinite(beginning_capital) or beginning_capital <= 0:
            raise ValueError(
                f"non-positive beginning-of-day capital for UTC day {day}: "
                f"{beginning_capital}"
            )

        open_notional_ms = 0.0
        for trade in trades:
            overlap_ms = max(
                0,
                min(int(trade["exit_time"]), day_end)
                - max(int(trade["entry_time"]), day_start),
            )
            open_notional_ms += float(trade["notional"]) * overlap_ms
        average_open_notional = open_notional_ms / DAY_MS
        exposure_by_day[day] = average_open_notional / beginning_capital

        realized_today = sum(
            float(t["pnl_usd"]) for t in trades
            if day_start < int(t["exit_time"]) <= day_end
        )
        strategy_return_by_day[day] = realized_today / beginning_capital

    mean_exposure = (
        sum(exposure_by_day.values()) / len(exposure_by_day)
        if exposure_by_day else 0.0
    )
    return mean_exposure, exposure_by_day, strategy_return_by_day


def exposure_matched_test(
    trades_by_asset: dict[str, list[dict]],
    daily_rows_by_asset: dict[str, list[dict]],
    initial_capital: float = CAPITAL_USD,
    evaluation_start_day: int | None = None,
    evaluation_end_day: int | None = None,
) -> dict:
    """Compute section 6b only inside the explicitly supplied dev interval."""
    if not isfinite(float(initial_capital)) or float(initial_capital) <= 0:
        raise ValueError("initial_capital must be finite and strictly positive")
    if evaluation_start_day is None or evaluation_end_day is None:
        raise ValueError("explicit development evaluation day bounds are required")
    if evaluation_end_day <= evaluation_start_day:
        raise ValueError("development evaluation interval must contain at least two days")

    close_by_asset = {}
    for asset in ASSETS:
        rows = daily_rows_by_asset.get(asset, [])
        closes = {}
        for row in rows:
            day = _utc_day(row["open_time"])
            close = float(row["close"])
            if not isfinite(close) or close <= 0:
                raise ValueError(f"{asset}: invalid daily close on UTC day {day}")
            if day in closes:
                raise ValueError(f"{asset}: duplicate daily candle date {day}")
            closes[day] = close
        required_days = range(evaluation_start_day - 1, evaluation_end_day + 1)
        missing_days = [day for day in required_days if day not in closes]
        if missing_days:
            raise ValueError(f"{asset}: missing daily candles inside development interval")
        close_by_asset[asset] = closes

    exposures = {}
    strategy_returns_by_asset = {}
    for asset in ASSETS:
        asset_trades = trades_by_asset.get(asset, [])
        for trade in asset_trades:
            _validate_trade(trade, asset)
            if (int(trade["entry_time"]) < evaluation_start_day * DAY_MS
                    or int(trade["exit_time"]) > (evaluation_end_day + 1) * DAY_MS):
                raise ValueError(f"{asset}: candidate trade lies outside development interval")
        exposure, _, strategy_returns = _asset_exposure(
            asset_trades, evaluation_start_day, evaluation_end_day,
            float(initial_capital)
        )
        exposures[asset] = exposure
        strategy_returns_by_asset[asset] = strategy_returns

    valid_days = list(range(evaluation_start_day + 1, evaluation_end_day + 1))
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
        "evaluation_start_day_utc": datetime.fromtimestamp(
            evaluation_start_day * 86400, tz=timezone.utc
        ).date().isoformat(),
        "evaluation_end_day_utc": datetime.fromtimestamp(
            evaluation_end_day * 86400, tz=timezone.utc
        ).date().isoformat(),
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


def _development_day_bounds(timeframe: str, data_dir: Path) -> tuple[int, int]:
    starts, ends = [], []
    for asset in ASSETS:
        path = data_dir / f"{asset}_{timeframe}.csv"
        if not path.exists():
            raise FileNotFoundError(f"missing timeframe OHLC file: {path}")
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        split = int(len(rows) * 0.6)
        if split < 2:
            raise ValueError(f"{asset}: insufficient development candles")
        starts.append(_utc_day(int(rows[0]["open_time"])))
        ends.append(_utc_day(int(rows[split - 1]["close_time"])))
    start, end = max(starts), min(ends)
    if end <= start:
        raise ValueError("no common development date interval across assets")
    return start, end


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("timeframe", choices=("15m", "1h", "4h", "1d"))
    parser.add_argument("candidate_trade_log", type=Path)
    args = parser.parse_args()
    trade_path = args.candidate_trade_log
    if not trade_path.is_file():
        raise FileNotFoundError(f"missing candidate trade log: {trade_path}")

    start_day, end_day = _development_day_bounds(args.timeframe, Path("signal_lab/data"))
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
                if start_day - 1 <= _utc_day(int(row["open_time"])) <= end_day
            ]

    result = exposure_matched_test(
        trades_by_asset, daily_rows_by_asset,
        evaluation_start_day=start_day, evaluation_end_day=end_day,
    )
    result["timeframe"] = args.timeframe
    result["trade_log"] = str(trade_path)
    output = Path("signal_lab/reports") / f"exposure_matched_6b_{args.timeframe}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
