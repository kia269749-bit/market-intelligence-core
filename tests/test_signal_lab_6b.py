import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import pytest
from signal_lab_runner import boot
from signal_lab_6b import _asset_exposure, exposure_matched_test, ASSETS


DAY = 86_400_000


def test_section_6b_reuses_locked_boot_function():
    import signal_lab_6b
    assert signal_lab_6b.boot is boot


def test_exposure_is_time_weighted_for_intraday_positions():
    trades = [
        {"entry_time": 0, "exit_time": DAY // 2, "notional": 100.0, "pnl_usd": 10.0},
        {"entry_time": DAY // 2, "exit_time": DAY, "notional": 200.0, "pnl_usd": -5.0},
    ]
    mean, by_day, returns = _asset_exposure(trades, 0, 0, 500.0)
    assert by_day[0] == pytest.approx(0.3)
    assert mean == pytest.approx(0.3)
    assert returns[0] == pytest.approx(0.01)


def test_nonpositive_beginning_capital_fails_closed():
    trades = [
        {"entry_time": 0, "exit_time": DAY - 1,
         "notional": 100.0, "pnl_usd": -500.0}
    ]
    with pytest.raises(ValueError, match="non-positive beginning-of-day capital"):
        _asset_exposure(trades, 1, 1, 500.0)


def test_initial_capital_and_dev_bounds_are_required():
    with pytest.raises(ValueError, match="initial_capital"):
        exposure_matched_test({}, {}, initial_capital=0)
    with pytest.raises(ValueError, match="explicit development evaluation day bounds"):
        exposure_matched_test({}, {})


def test_section_6b_uses_explicit_dev_window_and_locked_bootstrap():
    daily = {}
    trades = {}
    for asset in ASSETS:
        daily[asset] = [
            {"open_time": i * DAY, "close": 100.0 + i}
            for i in range(8)
        ]
        trades[asset] = [
            {"entry_time": DAY, "exit_time": 7 * DAY - 1,
             "notional": 50.0, "pnl_usd": 0.0}
        ]
    result = exposure_matched_test(
        trades, daily, evaluation_start_day=1, evaluation_end_day=6
    )
    assert result["evaluation_days"] == 5
    assert result["evaluation_start_day_utc"] == "1970-01-02"
    assert result["evaluation_end_day_utc"] == "1970-01-07"
    assert result["one_time_cost_day_utc"] == "1970-01-03"
    assert all(value > 0.0 for value in result["exposure_per_asset"].values())
    assert result["bootstrap"] == {
        "implementation": "tools/signal_lab_runner.py:boot",
        "type": "moving_block",
        "block_calendar_days": 5,
        "repetitions": 10000,
        "seed": 20261109,
        "tail": "one_sided",
    }


def test_candidate_trade_outside_dev_window_is_rejected():
    daily = {
        asset: [{"open_time": i * DAY, "close": 100.0 + i} for i in range(7)]
        for asset in ASSETS
    }
    trades = {
        asset: [{"entry_time": 0, "exit_time": DAY,
                 "notional": 50.0, "pnl_usd": 0.0}]
        for asset in ASSETS
    }
    with pytest.raises(ValueError, match="outside development interval"):
        exposure_matched_test(
            trades, daily, evaluation_start_day=1, evaluation_end_day=5
        )


def test_holdout_price_rows_do_not_change_section_6b_result():
    dev_daily = {
        asset: [{"open_time": i * DAY, "close": 100.0 + i}
                for i in range(8)]
        for asset in ASSETS
    }
    trades = {
        asset: [{"entry_time": DAY, "exit_time": 7 * DAY - 1,
                 "notional": 50.0, "pnl_usd": 0.0}]
        for asset in ASSETS
    }
    with_holdout_rows = {
        asset: rows + [
            {"open_time": 8 * DAY, "close": 10_000.0},
            {"open_time": 9 * DAY, "close": 0.01},
        ]
        for asset, rows in dev_daily.items()
    }

    without_holdout = exposure_matched_test(
        trades, dev_daily, evaluation_start_day=1, evaluation_end_day=6
    )
    with_holdout = exposure_matched_test(
        trades, with_holdout_rows, evaluation_start_day=1, evaluation_end_day=6
    )

    assert with_holdout == without_holdout
