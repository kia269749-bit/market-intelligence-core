import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import pytest
from signal_lab_runner import boot
from signal_lab_6b import _asset_exposure, exposure_matched_test, ASSETS


def test_section_6b_reuses_locked_boot_function():
    import signal_lab_6b
    assert signal_lab_6b.boot is boot


def test_exposure_and_daily_return_use_beginning_capital():
    day = 86_400_000
    trades = [
        {"entry_time": 10, "exit_time": day + 20, "notional": 100.0, "pnl_usd": 10.0},
        {"entry_time": day + 30, "exit_time": day * 2 + 20, "notional": 50.0, "pnl_usd": -5.0},
    ]
    mean, by_day, returns = _asset_exposure(trades, 0, 1, 500.0)
    assert by_day[0] == pytest.approx(0.2)
    assert by_day[1] == pytest.approx(0.3)
    assert mean == pytest.approx(0.25)
    assert returns[0] == pytest.approx(0.0)
    assert returns[1] == pytest.approx(10.0 / 500.0)


def test_nonpositive_beginning_capital_fails_closed():
    day = 86_400_000
    trades = [
        {"entry_time": 1, "exit_time": day - 1, "notional": 100.0, "pnl_usd": -500.0}
    ]
    with pytest.raises(ValueError, match="non-positive beginning-of-day capital"):
        _asset_exposure(trades, 1, 1, 500.0)


def test_initial_capital_must_be_positive():
    with pytest.raises(ValueError, match="initial_capital"):
        exposure_matched_test({}, {}, initial_capital=0)


def test_comparator_cost_day_and_locked_bootstrap_are_fixed():
    day = 86_400_000
    daily = {}
    trades = {}
    for asset in ASSETS:
        daily[asset] = [
            {"open_time": i * day, "close": 100.0 + i}
            for i in range(6)
        ]
        trades[asset] = [
            {"entry_time": 1, "exit_time": 5 * day - 1,
             "notional": 50.0, "pnl_usd": 0.0}
        ]
    result = exposure_matched_test(trades, daily)
    assert result["evaluation_days"] == 5
    assert result["one_time_cost_day_utc"] == "1970-01-02"
    assert all(value > 0.0 for value in result["exposure_per_asset"].values())
    assert result["bootstrap"] == {
        "implementation": "tools/signal_lab_runner.py:boot",
        "type": "moving_block",
        "block_calendar_days": 5,
        "repetitions": 10000,
        "seed": 20261109,
        "tail": "one_sided",
    }
