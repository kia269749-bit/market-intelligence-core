# Signal Lab measurement methods

## Development trade-log persistence

Every development-segment run that reports protocol metrics persists raw trades as JSON Lines under `signal_lab/reports/dev_multi_<timeframe>_trades.jsonl`. Each row includes asset, timeframe, entry/exit timestamps, side, PnL, notional, entry/exit prices, and exit reason. The audit log is separate from the aggregate economic report.

For the previously recorded development baseline, whose raw trade intervals were not retained, use:

```bash
python tools/signal_lab_runner.py capture-trades
python tools/signal_lab_runner.py diagnose
```

`capture-trades` replays only the first chronological 60% development segment using the already-locked baseline implementation. It writes trade logs only; it does not rewrite `dev_multi.json`, compute Buy & Hold comparisons, or access the sealed holdout. `diagnose` is read-only: it reads the JSONL files and never executes a strategy.

## Independent trade count (MIS)

For each timeframe, the diagnostic counts trades from the five acceptance assets (BTCUSDT, ETHUSDT, ADAUSDT, SOLUSDT, XRPUSDT). Auxiliary assets are retained in the log but excluded from the acceptance count.

The protocol reports all three values:

- `total_entries`: raw number of acceptance-asset trade intervals.
- `cluster_count`: connected components in the interval-overlap graph.
- `independent_trades`: maximum cardinality set of pairwise non-overlapping trade intervals, computed by the optimal interval-scheduling greedy algorithm.

MIS algorithm:

1. Sort intervals by `exit_time` ascending.
2. Start with `last_exit = -infinity`.
3. Select an interval exactly when `entry_time >= last_exit`, then set `last_exit = exit_time`.
4. The number selected is `independent_trades`.

For clusters, sort by `entry_time` ascending and track the maximum exit time in the current component. Start a new component when `entry_time >= current_end`; otherwise extend the current component's end.

### Boundary convention

Two trades overlap if and only if their time intervals overlap in their interiors. A boundary touch is not overlap: if one trade exits at exactly the timestamp another enters, `entry_time == prior_exit_time` is eligible for selection and starts a new cluster. MIS and cluster calculations use this same boundary convention.

The protocol trade-count gate passes only when `independent_trades >= 200`. Raw entries and cluster count are diagnostic values and cannot substitute for the independent count.

## Exposure-matched test 6b

`BLOCKED_ON_SPEC`. No 6b implementation is included in this change. The full authoritative specification has not yet been independently recovered from a separate protocol source and verified. Do not infer or implement the exposure formula, comparator, bootstrap statistic, or acceptance decision from partial notes. The locked Amendment 2 record remains unchanged.
