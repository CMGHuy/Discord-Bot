# v93 bearish-arm TRAIN re-derivation

**Edge:** volume (conditional on v93 Phase 1)  
**Window:** TRAIN, 2020-01-01..2023-12-31; cached liquidity-filtered universe (88 symbols).  
**Arithmetic:** v2 exits, scale-out, TP2 levels, frictions on. Each arm was measured unmasked, then filtered by the live `rs_combined` laggard rule. No VALIDATION data was used.

## Fixed decision rule

Clear Stage 1 only with WR >= 50%, ExpR > 0, decided N >= 30, scratch+timeout share <= 50%, and at least two anchored test-year folds with N >= 15 and positive ExpR. If the current mask and all-horizon arm both fail, Stage 2 is available only when all-horizon ExpR is positive and WR is below 50%; a contiguous subset must independently clear Stage 1 and its four drop/extend neighbours must meet the plateau gate. The winner is the highest-ExpR cleared subset.

## Results

| Strategy | Before RS | After RS | Masked N | Masked WR | Masked ExpR | Decision |
|---|---:|---:|---:|---:|---:|---|
| Fibonacci | 226 | 107 | 89 | 21.3% | -0.255 | fail |
| RSI | 30 | 10 | 10 | 0.0% | -1.000 | fail |
| MA Ribbon | 145 | 76 | 61 | 42.6% | +0.171 | fail |
| VWAP | 149 | 66 | 8 | 12.5% | -0.245 | fail |
| Support/Resistance | 691 | 427 | 69 | 36.2% | +0.025 | fail |
| MACD | 368 | 157 | 19 | 52.6% | +0.200 | fail |
| Volume Profile | 918 | 362 | 12 | 25.0% | -0.238 | fail |

All seven decisions are `fail`. No direction mask changes and no registry re-emissions are authorized. MACD and Volume Profile are recorded but not enabled: their existing VALIDATED population must not be diluted by an unvalidated bearish arm.

The machine-readable evidence is retained locally as `data/v93_arms_<strategy>.json`; each file includes both Stage 1 arms, anchored-fold statistics, and every Stage 2 candidate.

## Retired test witnesses (v268)

Recorded 2026-12-08 by v268 (V268-15) before the tests below were retired or moved; asserted values quoted verbatim.

### `tests/market/test_entry_filters_gates_v93.py::test_horizons_by_direction_overrides_only_that_direction`

- Stamp: v93 -> closed pre-registration table
- Classified: live guard, moved to `tests/market/test_entry_filters.py::test_horizons_by_direction_overrides_only_that_direction`
- Asserted:
  - `assert not bull.any() and bear.all()`
  - `assert bull.all() and bear.all()`
  - `assert not bull.any() and not bear.any()`

### `tests/market/test_entry_filters_gates_v93.py::test_direction_mask_and_gate_override_restore`

- Stamp: v93 -> closed pre-registration table
- Classified: live guard, moved to `tests/market/test_entry_filters.py::test_direction_mask_and_gate_override_restore`
- Asserted:
  - `assert bull.all() and not bear.any()`
  - `assert STRATEGY_GATES["Fake"] == {"directions": ("bullish",)}`
  - `assert STRATEGY_GATES["Fake"] == {"directions": ("bullish",)}`
  - `assert STRATEGY_GATES["Fake"] == {"directions": ("bullish", "bearish")}`
  - `assert "Fake" not in STRATEGY_GATES`

### `tests/market/test_entry_filters_gates_v93.py::test_gate_override_restores_after_exception`

- Stamp: v93 -> closed pre-registration table
- Classified: live guard, moved to `tests/market/test_entry_filters.py::test_gate_override_restores_after_exception`
- Asserted:
  - `with pytest.raises(RuntimeError):`
  - `assert STRATEGY_GATES["Fake"] == {"directions": ("bullish",)}`

Recorded 2026-12-09 (planning batch):

### `tests/infra/test_config_flags.py::test_v93_strategy_alert_fields`

- Stamp: v93 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert mode.default == "off"`
  - `assert {v for v, _ in mode.options} == {"off", "shadow", "live"}`
  - `assert config._cast(mode, "banana") == "off"`
  - `assert config._cast(mode, "LIVE") == "live"`
  - `assert config.STRATEGY_ALERTS_MODE == "off"`
  - `assert allow.default == ""`
  - `assert isinstance(config.STRATEGY_ALERTS_LIVE_STRATEGIES, str)`

### `tests/backtest_scripts/test_measure_fib_diagnostic.py::test_reproduction_report_is_exact_only_on_the_v93_figures`

- Stamp: v93 -> closed pre-registration table
- Classified: delete, dead-code (one-shot measurement script of a closed pre-registration; no production caller)
- Asserted:
  - `assert ok["v93_exact"] is True and off["v93_exact"] is False`
