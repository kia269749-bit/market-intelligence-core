# Candle Intelligence Engine v1
## Technical specification and implementation plan

**Status:** DESIGN ONLY. Not implemented, not executed, not connected to signal generation.
**Target repository:** `kia269749-bit/market-intelligence-core`
**Design branch:** `design/candle-intelligence-engine-v1`
**Baseline:** created from `research/signal-lab-v1-20261124`.
**Safety:** `research_only=true`; `live_orders=false`. No exchange credentials, order placement, testnet, or service control.

## 1. Purpose

Build an independently testable engine that inspects every completed OHLCV candle, describes its geometry and context, detects formal candle patterns, retrieves comparable historical contexts, and produces a probabilistic forecast for the next candle.

The engine is a research component, not a trading strategy. Pattern recognition or directional accuracy alone is not evidence of a profitable edge. It must not be connected to the Master Brain as an actionable signal until a separate, pre-registered out-of-sample validation gate passes.

## 2. Scope and non-goals

### In scope
- Per-candle OHLCV validation and feature extraction.
- Single-, double-, triple-, and multi-candle pattern recognition.
- Context over configurable candle-count and calendar-time windows.
- Multi-timeframe context using only candles that were closed and available at the prediction timestamp.
- Probabilistic next-candle direction, return, range, and morphology forecasts.
- Historical analogue retrieval and auditable explanations.
- Walk-forward evaluation, calibration, uncertainty, and data-leakage tests.

### Explicitly out of scope for v1
- Live orders, testnet, private exchange APIs, and credential handling.
- Automatic strategy execution or trade sizing.
- Modifying Signal Lab, its locked 6b implementation, bootstrap, candidate registry, Kronos benchmark, costs, or existing reports.
- Treating a named candle pattern as a buy/sell instruction.
- Using unfinished candles as confirmed observations.

## 3. Proposed package layout

The following is a target layout, not a statement that these files already exist:

```text
mi_core/candle_intelligence/
  __init__.py
  schemas.py             # typed input/output contracts
  validation.py          # OHLCV and timestamp checks
  morphology.py          # per-candle numeric geometry
  patterns.py            # deterministic pattern definitions
  context.py             # trend, volatility, volume and levels
  windows.py             # count/time lookback selection
  analogues.py           # historical comparable contexts
  labels.py              # next-candle targets
  forecasting.py         # baseline and ML forecast adapters
  calibration.py         # probability calibration and intervals
  evaluation.py          # walk-forward metrics
  reporting.py           # JSON reports and explanations
tests/
  test_candle_validation.py
  test_candle_morphology.py
  test_candle_patterns.py
  test_candle_no_lookahead.py
  test_candle_windows.py
  test_candle_forecast.py
  test_candle_evaluation.py
docs/
  CANDLE_INTELLIGENCE_ENGINE_SPEC_V1.md
```

Keep the initial implementation modular and dependency-light. Do not add a heavy ML dependency until a baseline experiment demonstrates that it is needed.

## 4. Input contract and data integrity

Each observation must contain:
- `asset`, `timeframe`, `open_time`, `close_time`
- `open`, `high`, `low`, `close`, `volume`
- optional source and data-quality metadata.

Validation rules:
1. All prices must be finite and strictly positive; volume must be finite and non-negative.
2. `high >= max(open, close, low)` and `low <= min(open, close, high)`.
3. Timestamps must be ordered, unique, timezone-consistent, and consistent with the timeframe.
4. Missing candles, duplicates, gaps, and suspicious zero-volume rows must be reported, not silently repaired.
5. A candle is usable only after its close timestamp is at or before the forecast as-of timestamp.
6. All input files and manifests must be hash-verifiable. Preserve original raw data.

No synthetic or forward-filled candle may be represented as a real observation.

## 5. Per-candle morphology features

For candle t, define:
- `range = high - low`
- `body = abs(close - open)`
- `upper_wick = high - max(open, close)`
- `lower_wick = min(open, close) - low`
- `body_ratio = body / max(range, epsilon)`
- `upper_wick_ratio = upper_wick / max(range, epsilon)`
- `lower_wick_ratio = lower_wick / max(range, epsilon)`
- `close_location = (close - low) / max(range, epsilon)`
- `direction = sign(close - open)`.

Also compute scale-aware values:
- body, range, and wicks divided by lagged ATR;
- log return and gap from previous close;
- volume z-score and volume ratio against trailing history;
- range and body percentile against a trailing, past-only window;
- close location and wick asymmetry;
- rolling volatility and recent return context.

Use a documented epsilon and explicit zero-range handling. Every rolling statistic must exclude future rows and must state its minimum warm-up length. Raw price-scale features must not be compared across assets without normalization.

## 6. Pattern catalogue

Implement deterministic definitions with explicit thresholds and unit tests. Categories:
- Single-candle: Doji variants, Hammer, Hanging Man, Inverted Hammer, Shooting Star, Marubozu, Spinning Top, high/low wave candles.
- Two-candle: Bullish/Bearish Engulfing, Harami, Harami Cross, Piercing Line, Dark Cloud Cover, Tweezer Top/Bottom, Kicking.
- Three-candle: Morning/Evening Star, Morning/Evening Doji Star, Three White Soldiers, Three Black Crows, Inside/Outside Three, Three Line Strike where formally defined.
- Multi-candle and continuation structures: Rising/Falling Three Methods and other patterns only where an unambiguous reproducible definition is available.

Rules:
- A pattern record includes pattern ID, direction hypothesis, candle span, threshold version, detected-at timestamp, and required context.
- Pattern detection is descriptive, not a trade signal.
- Context-sensitive names (for example Hammer versus Hanging Man) must include the trend/context rule.
- Do not claim a pattern exists merely because a library returned a code. Cross-check definitions and document library-specific semantics.
- TA-Lib may be used as an optional reference/adapter. Provide a pure-Python implementation for core features and tests so Termux installation does not depend on compiling native C libraries.
- Do not assume a fixed universal catalogue count. Record the exact implemented pattern IDs and definitions in a versioned registry.

## 7. History and lookback engine

Support two independent lookback selectors:
- Candle count: 32, 64, 128, 256, 512, and 1,000 candles (custom positive counts also allowed).
- Calendar duration: 1 month, 3 months, 6 months, and 1 year (custom durations allowed).

A request may select one or both. The engine must report the actual start/end timestamps and actual candle count. Do not equate 1,000 candles with one month or one year: duration varies by timeframe.

Use multiple context scales:
- short: 32–128 candles;
- medium: 256–512 candles;
- long: 1,000 candles and/or calendar windows.

A historical analogue must be selected using features available at the historical decision time. Its outcome window must begin strictly after that time. Similarity must be normalized and its distance metric/version recorded. Avoid duplicate or heavily overlapping analogue windows dominating the result.

## 8. Forecast targets and output

Forecast the next completed candle, conditional only on information available at the current as-of timestamp.

Required targets:
1. Direction class: bullish, bearish, neutral. Neutral threshold must be fixed from training data only and versioned.
2. Close-to-open log return.
3. High-low range, normalized by a past-only volatility scale.
4. Upper- and lower-wick proportions and body ratio.

Return predictive distributions or calibrated quantiles, not just point estimates. Initial quantiles: 10%, 50%, 90%. If the model cannot support a reliable interval, mark it unavailable rather than fabricating one.

Example output schema (illustrative values only):

```json
{
  "schema_version": "1.0",
  "asset": "BTCUSDT",
  "timeframe": "1h",
  "as_of": "2026-01-01T12:00:00Z",
  "last_closed_candle_time": "2026-01-01T11:59:59Z",
  "history": {"count": 1000, "start": "...", "end": "..."},
  "forecast": {
    "direction_probabilities": {
      "bullish": 0.42, "bearish": 0.33, "neutral": 0.25
    },
    "close_return_quantiles": {"p10": -0.004, "p50": 0.001, "p90": 0.006},
    "range_quantiles": {"p10": 0.003, "p50": 0.008, "p90": 0.016},
    "morphology": {"body_ratio_median": 0.55}
  },
  "evidence": {
    "patterns": [],
    "analogue_count": 0,
    "context": {},
    "model_version": "..."
  },
  "quality": {
    "calibrated": false,
    "out_of_sample_validated": false,
    "warnings": []
  }
}
```

The example probabilities and quantiles are placeholders, not measured performance or a recommended forecast.

## 9. Model development ladder

Build and evaluate in this order:
1. Naive baselines: previous-candle persistence, unconditional class frequency, and zero-return forecast.
2. Transparent statistical baseline: regularized logistic/linear models on morphology and context features.
3. Tree-based model: only after the baseline and dependency footprint are measured; use time-aware training.
4. Sequence model (for example TCN or Transformer): only if it produces repeatable out-of-sample improvement over simpler models.

Pattern IDs should be features, not hard-coded outcome rules. Compare morphology-only, patterns-only, context-only, and combined models to quantify incremental value. The analogue engine is a separate baseline and must not leak future outcomes into retrieval.

## 10. Leakage-safe evaluation

- Chronological walk-forward splits only.
- Fit scaling, feature selection, neutral thresholds, calibration, and model parameters on training data only.
- Purge overlapping target windows between train and validation; apply an embargo appropriate to the target horizon.
- Never expose the target candle's OHLCV to its own prediction.
- Run a dedicated test proving that appending future/holdout rows cannot change earlier predictions or features.
- Keep a final untouched holdout and use it only once after development decisions are frozen.
- Report results by asset, timeframe, regime, and pattern, including sample counts and uncertainty.
- Correct for multiple comparisons when testing many patterns/models.
- Do not select only the best-performing asset or timeframe after observing holdout results.

Required metrics:
- Direction: balanced accuracy, macro-F1, confusion matrix, Brier score, log loss, calibration error.
- Returns: MAE, RMSE, directional conditional error, quantile loss.
- Range/morphology: MAE and quantile coverage.
- Reliability: calibration plots/tables, sample size, confidence intervals, missing-data rate.
- Trading relevance, if separately tested: net return after the locked applicable costs, drawdown, turnover, exposure, and comparison against a predeclared baseline.

A high directional hit rate is not by itself a pass. A model must beat simple baselines out of sample and show calibrated probabilities. Any trading claim requires a separate strategy-level test and cost accounting.

## 11. Multi-timeframe rules

Initial supported timeframes: 15m, 1h, 4h, 1d.

At an as-of time t, a higher-timeframe candle may be used only if its close time is <= t. Never join a still-forming 4h or daily candle into a lower-timeframe prediction. Alignment and timezone behavior must have dedicated tests.

## 12. Performance and resource constraints

- Stream or batch-process data; avoid materializing redundant copies of all assets/timeframes.
- Start with CPU-compatible features and models.
- Benchmark wall time and peak memory by asset/timeframe and history size.
- Provide deterministic seeds and reproducible environment metadata.
- No GPU requirement for v1.
- Keep the engine independent of the existing Telegram bot and protected services.

## 13. Acceptance gates before integration

### Gate A: correctness
- All OHLCV validation and morphology unit tests pass.
- Every implemented pattern has deterministic fixtures, edge-case tests, and documented thresholds.
- No-lookahead and higher-timeframe alignment tests pass.
- Reproducible output for fixed inputs and seed.

### Gate B: forecast quality
- Beats naive baselines on a predeclared walk-forward evaluation.
- Probabilities are calibrated and uncertainty is reported.
- Results are reported across all predeclared assets/timeframes, not just winners.
- Multiple-testing correction is applied to pattern discovery.
- Holdout remains untouched until the model and thresholds are frozen.

### Gate C: trading relevance
- Separate strategy simulation passes the project's applicable locked cost and risk rules.
- Net results survive the predeclared robustness checks.
- No live or paper-trading connection is implied by passing the forecast-quality gate.

Only after all applicable gates pass may a separate reviewed change propose integration with the Master Brain. Failure means research-only; do not delete the module or rewrite failed strategies to manufacture a pass.

## 14. Implementation sequence

1. Confirm this specification and the project schedule allow work to begin.
2. Inspect current repository interfaces and data schema before writing code.
3. Implement validation, morphology, and window selection with pure-Python tests.
4. Implement the versioned pattern registry and deterministic detectors.
5. Implement leakage-safe labels and naive/statistical baselines.
6. Add analogue retrieval and reporting.
7. Run walk-forward experiments only after the experiment protocol is approved.
8. Add a tree model only if justified by baseline evidence.
9. Publish a report with all failures and limitations; no automatic integration.

## 15. Project isolation and current freeze

This design branch is intentionally separate from the active Signal Lab branch. Creating this document does not modify Signal Lab files, workflows, costs, 6b tests, Kronos timing, candidate registry, or any protected Termux service.

The current Signal Lab completion and final-decision gates retain priority. Do not begin Candle Engine implementation or run its experiments until the current Signal Lab gate is resolved and the user explicitly authorizes the next implementation phase.

## 16. Reference resources

- TA-Lib Python: https://github.com/TA-Lib/ta-lib-python
- TA-Lib core: https://github.com/TA-Lib/ta-lib
- pandas-ta-classic: https://github.com/xgboosted/pandas-ta-classic
- Candlestick screener example: https://github.com/hackingthemarkets/candlestick-screener
- Candlestick pattern example: https://github.com/edgetrader/candlestick-pattern
- Freqtrade lookahead analysis: https://www.freqtrade.io/en/stable/lookahead-analysis/
- Research paper on candlestick patterns in cryptocurrency markets (2026): https://doi.org/10.1016/j.iref.2026.105158
- IEEE study on candlestick patterns in cryptocurrency markets: https://doi.org/10.1109/BigData52589.2021.9671826

External repositories and papers are references for review, not approved dependencies or copied code. Their licenses, maintenance, reproducibility, and definitions must be checked before adoption.
