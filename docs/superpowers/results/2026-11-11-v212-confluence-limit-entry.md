# v212 — Confluence limit entry partway to the support: results

**Spec (the pre-registration):** `docs/superpowers/specs/implemented/2026-11-06-v212-confluence-limit-entry.md`.
**Pre-registration record:** `docs/superpowers/results/2026-11-11-v212-preregistration.md` (committed `3aedb886`; `observed_n` appended in `0b0915e2`, before Stage 0).
**Plan:** `docs/superpowers/plans/implemented/2026-11-06-v212-confluence-limit-entry_0-index.md`.
**Driver:** `scripts/backtest/measure_confluence_limit.py` at `main` `4497ddd8`; stage files under `docs/superpowers/results/v212/`.
**Verdict:** NO-LIFT (UNDERPOWERED at Stage 0); selected cell `none`. `CONFLUENCE_LIMIT_ENTRY_F` stays `0`.

## Frozen before any run

Everything frozen is in the pre-registration record above: the rule, the grid `f ∈ {⅓, ½, ⅔}` (3 looks, pooled directions), the three clauses, the harvest gate family, the plateau and thin rules, TRAIN 2020-01-01..2023-12-31, folds 2021 / 2022 / 2023, VALIDATION 2024-01-01..2025-12-31, the universe and the data source.

## Stage −1 (census, no outcome read)

**Stage -1: REACHABLE**

| key | value |
|---|---|
| stage | -1 |
| verdict | REACHABLE |
| alerts | 38630 |

**cells**

| cell | in_scope | kept | observed_n |
|---|---|---|---|
| f0.333 | 38630 | 22519 | 15180 |
| f0.5 | 38630 | 32447 | 20162 |
| f0.667 | 38630 | 36957 | 20939 |


**D range reached (frozen reporting item):** f0.333 2.00–2.64%; f0.5 2.00–3.54%; f0.667 2.00–5.41%. Gap-stopped fills at census: f0.333 2259; f0.5 3442; f0.667 4124.

## Stage 0 (paired MDE)

**Stage 0: UNDERPOWERED**

| key | value |
|---|---|
| stage | 0 |
| verdict | UNDERPOWERED |
| mde_ceiling_r | 0.1000 |
| power | 0.8000 |

**cells**

| cell | mde_r | observed_n | powered | target_n |
|---|---|---|---|---|
| f0.333 | 0.0778 | 12101 | True | 6050 |
| f0.5 | 0.0979 | 15356 | True | 7678 |
| f0.667 | 0.1391 | 15276 | False | 7638 |


**Paired N versus registered `observed_n` (disclosure).** Stage 0's paired N is lower than the `observed_n` registered in the pre-registration in every cell. The registered figure counts keys where the arm's limit filled. Stage 0 counts only keys that also have a closed reference (market-entry) trade, and on some keys the reference was `not_triggered` while the deeper limit filled. Removing those keys reproduces Stage 0 exactly:

| cell | registered observed_n | reference `not_triggered` | Stage 0 paired N |
|---|---|---|---|
| f0.333 | 15180 | 3079 | 12101 |
| f0.5 | 20162 | 4806 | 15356 |
| f0.667 | 20939 | 5663 | 15276 |

This is a wording looseness in the registration ("filled keys" versus the paired definition the driver uses), not a wiring fault. The pre-registration is left unedited and the verdict follows the driver's frozen mechanics: one underpowered cell (f0.667, MDE 0.1391R against the 0.10R ceiling) ends the chain.

## Stage 1 (clauses and plateau, TRAIN)

Did not run: the chain ended at Stage 0 (UNDERPOWERED).

## Stage 2 (folds)

Did not run: the chain ended at Stage 0 (UNDERPOWERED).

## Stage 3 (VALIDATION, one shot)

Did not run: the chain ended at Stage 0 (UNDERPOWERED). The VALIDATION budget is intact.

## Disclosures (printed, never gating)

Not computed: the chain ended at Stage 0.

## Prediction

The `Edge:` line predicted ExpR up, fewer trades and fewer noise stop-outs on filled trades. Not measured: no stage that scores ExpR ran, so the prediction is neither hit nor missed.

## Multiple testing (reported, never gating)

All three looks are `NO-LIFT` with no p-value (the chain ended before any ExpR was scored): BH q = n/a for `v212-f0.333`, `v212-f0.5` and `v212-f0.667`, across 16 ledger p-values.

The ledger rows carry instrument `v2`, the driver's stamp; the plan's scratch check expected `v1`. The pre-registration does not name an instrument.

## Panel review

Run 2026-11-18 (quant-researcher, veteran-trader, risk-manager), pre-close-out. No BLOCKING finding.

- quant-researcher 1, veteran-trader 1: the dropped keys (reference `not_triggered`) are, by the code path (`exit_sim_v2.py:313-324`), days the next open gapped at or through the clamped stop, where a live market plan is cancelled but a resting limit still fills. The counts live only in the git-ignored row dumps. -- applied: stated here; this gap-day population (the arm's adverse tail and its best case) was never scored, because the paired design excludes it.
- quant-researcher 2: re-derived on the registered N, f0.667 MDE would be about 0.119R, still above 0.10R, so the wording gap does not change the verdict. -- applied (reviewer's figure, assumes the same ΔR variance and design effect).
- quant-researcher 3: D range missing from Stage −1. -- applied above.
- quant-researcher 4, veteran-trader 3: the closure is on power, not on any measured ExpR, fill rate or gap statistic; the three NO-LIFT ledger rows are not evidence against the mechanism, and f0.333 and f0.5 were powered. -- applied: read the closed row as "closed on power, budget intact".
- quant-researcher 5: the ledger rows were not the driver's output verbatim. -- applied: the driver printed rows (with `stage_verdict`, instrument `v2`); they were appended through `preregistration_ledger.py`, which adds `data_source` and drops `stage_verdict`, after the driver's verdict mapping was corrected in `c1e5f2c9`.
- risk-manager 5, veteran-trader 2: no risk fact was measured (disclosures not computed: gap-fill mean R, worst gap R, dollar P&L, notional-cut share). -- applied: stated here.
- risk-manager 2, veteran-trader 6: a gap-through-stop fill is booked near 0R and the realised loss from L is only a disclosure; flat slippage on gap fills is likely optimistic. -- rejected: nothing was scored, so it cannot move this verdict; a reopening reads `gap_stop_r_from_limit` as primary.
- risk-manager 1, veteran-trader 5: the live half of the rule (`_step_limit` gap fill at the open, `heat_at_fill`) was never built, and `CONFLUENCE_LIMIT_ENTRY_F` is an ordinary admin field up to 0.9. -- rejected for this close-out, flagged for the partner: it needs a guard that refuses f > 0 or removal of the field, as a separate task.
- risk-manager 3, 4, 6, veteran-trader 4, quant-researcher 6: pre-existing replay heat accounting, unverified `cluster_fn` wiring, stops under the 1.75% floor, partial fills, and the cause in the fill code. -- rejected: out of scope for a Stage 0 close and none was reached.

## Evidence files

- `v212-census-train-rows.json` (15073278 bytes)
- `v212-rows-train-rows.json` (109181841 bytes)
- `v212-rows-train-touch-rows.json` (107950704 bytes)
- `v212-stage0.json` (504 bytes)
- `v212-stageM1.json` (1440 bytes)

The two TRAIN row dumps are 109 MB and 108 MB, over GitHub's push limit, so they are git-ignored and stay local. SHA-256: `v212-rows-train-rows.json` `fbbbec0fef504c27976a849062136bfbf8340fc2dfdab2c11a9e7056305c14bb`; `v212-rows-train-touch-rows.json` `1a229b127c7f8abcfb605c0fe34529f5872f2e88c3a5c6676e29e7ff8ef7d0c4`.

## What follows

Closed: a row in `backtest-methodology.md` § Closed pre-registrations (V212-17). Another f, buffer, expiry or a limit at the support is not a new mechanism.

## Retired test witnesses (v268)

Recorded 2026-12-08 by v268 (V268-15) before the tests below were retired or moved; asserted values quoted verbatim.

Fixtures the asserts rely on (tests/scanning/test_v212_limit_rejects.py): `engine.attach_plan_v2` on AAPL 4w over a ranged 60-bar frame at the scenario entry (not a breakout); scenario entry 100.0 unless stated; `PLAN_ENGINE_V2=on`, `CLAMP_STOP_TO_HARD_CAP=True`, R:R 1.5..2.5; `CONFLUENCE_LIMIT_ENTRY_F` as set per test (live value `0`).

### `tests/scanning/test_v212_limit_rejects.py::test_stop_beyond_two_percent_of_the_limit_is_rejected_with_its_reason`

- Stamp: v212 -> closed pre-registration table
- Classified: dead-code (`CONFLUENCE_LIMIT_ENTRY_F=0.5`; parametrised bullish stop 96.5 / target 108.0 and bearish stop 103.6 / target 92.0; the knob stays `0` for good, so `builders.confluence_limit_dropped` past its `f <= 0` return and `analyze._no_plan_reason`'s limit return are unreachable live)
- Asserted:
  - `assert item.plan_v2 is None`
  - `assert item.plan_v2_rejected == "limit_stop_beyond_cap"`

### `tests/scanning/test_v212_limit_rejects.py::test_no_target_is_still_no_qualifying_target`

- Stamp: v212 -> closed pre-registration table
- Classified: dead-code (`CONFLUENCE_LIMIT_ENTRY_F=0.5`, stop 98.5 / target 100.5; reaches the same knob-on lines of `confluence_limit_dropped`)
- Asserted:
  - `assert _attach(_scenario(98.5, 100.5)).plan_v2_rejected == "no_qualifying_target"`

### `tests/scanning/test_v212_limit_rejects.py::test_kept_limit_is_attached_pending`

- Stamp: v212 -> closed pre-registration table
- Classified: measured-answer (`CONFLUENCE_LIMIT_ENTRY_F=2/3`, stop 96.5 / target 108.0; knob-on only)
- Asserted:
  - `assert (plan.entry_type, plan.trigger_price, plan.stop_loss) == ("limit", 97.67, 96.25)`
  - `assert (plan.status, plan.expiry_bars, plan.limit_entry_f) == ("PENDING", 3, 2 / 3)`
  - `assert plan.tp1 == ref.tp1 == plan.limit_cancel_level`

### `tests/scanning/test_v212_limit_rejects.py::test_knob_zero_keeps_the_clamped_market_plan`

- Stamp: v212 -> closed pre-registration table
- Classified: measured-answer (knob `0`, stop 96.5 / target 108.0; knob-zero market plans stay pinned by the protected `tests/planning/test_v212_plan_golden.py`)
- Asserted:
  - `assert (plan.entry_type, plan.stop_loss, plan.limit_entry_f) == ("market", pytest.approx(98.25), None)`

### `tests/scanning/test_v212_limit_rejects.py::test_unclamped_plan_is_untouched_with_the_knob_on`

- Stamp: v212 -> closed pre-registration table
- Classified: measured-answer (`CONFLUENCE_LIMIT_ENTRY_F=0.5`, stop 98.5 / target 104.0; knob-on only)
- Asserted:
  - `assert _attach(_scenario(98.5, 104.0)).plan_v2.entry_type == "market"`

### `tests/scanning/test_v212_limit_rejects.py::test_reason_survives_the_export_grep`

- Stamp: v212 -> closed pre-registration table
- Classified: measured-answer (parametrised over `LIMIT_DROP_REASONS`; those reasons are emitted only with the knob on; the `plan rejected (` line itself stays asserted by `tests/scanning/test_attach_atr_band.py` and `tests/scanning/test_horizon_scenarios_atr_band.py`)
- Asserted:
  - `assert re.search(r"plan rejected \(([a-z_]+)[,)]", caplog.text).group(1) == reason`

Recorded 2026-12-09 (planning batch):

### `tests/planning/test_v212_plan_golden.py::test_knob_on_leaves_out_of_scope_scenarios_identical`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert reference == _golden(reference, MARKET_GOLDEN if ranged else GOLDEN)`
  - `assert captured[name] == reference[name], name`
  - `assert captured[name] != reference[name], name`


### `tests/planning/test_v212_plan_golden.py::test_knob_on_turns_in_scope_scenarios_into_limits_or_drops`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert ref.entry_type == "market" and arm is not None`
  - `assert (arm.entry_type, arm.limit_entry_f, arm.expiry_bars) == ("limit", 2 / 3, 3)`
  - `assert (arm.tp1, arm.tp2, arm.limit_cancel_level) == (ref.tp1, ref.tp2, ref.tp1)`
  - `assert arm.acceptance_level == ref.acceptance_level == SCENARIOS[name][2]`
  - `assert arm.status == "PENDING" and arm.entry_price is None`

Recorded 2026-12-09 (planning batch):

### `tests/backtesting/test_portfolio_replay_v212.py::test_a_cap_equal_to_the_notional_cuts_nothing`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert (out["final_multiple"], out["notional_capped"]) == (pytest.approx(1.01), 0)`


### `tests/backtesting/test_portfolio_replay_v212.py::test_a_non_positive_stop_pct_is_never_capped`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert (out["final_multiple"], out["notional_capped"]) == (pytest.approx(1.01), 0)`


### `tests/backtesting/test_portfolio_replay_v212.py::test_a_signal_without_stop_pct_is_never_capped`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert (out["final_multiple"], out["notional_capped"]) == (pytest.approx(1.01), 0)`


### `tests/backtesting/test_portfolio_replay_v212.py::test_a_throttle_skip_is_named`

- Stamp: v212 -> closed pre-registration table
- Classified: move, live guard
- Asserted:
  - `assert (out["trades_skipped"], out["skip_reasons"]) == (1, {"throttle": 1})`


### `tests/backtesting/test_portfolio_replay_v212.py::test_capacity_reasons_follow_fill_heat_order`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert both["skip_reasons"] == {"heat": 1}`
  - `assert out["skip_reasons"] == {"cluster": 1}`
  - `assert out["skip_reasons"] == {"max_open": 1}`


### `tests/backtesting/test_portfolio_replay_v212.py::test_heat_runs_on_the_cut_risk`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert _run(signals, heat_cap_pct=1.5)["trades_taken"] == 1`
  - `assert out["trades_taken"] == 2`


### `tests/backtesting/test_portfolio_replay_v212.py::test_notional_caps_scale_the_carried_risk`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert out["final_multiple"] == pytest.approx(multiple)`
  - `assert out["r_multiples_taken"] == [1.0]`
  - `assert out["notional_capped"] == (0 if multiple == 1.01 else 1)`


### `tests/backtesting/test_portfolio_replay_v212.py::test_skip_reasons_count_each_skip`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert _run(three, heat_cap_pct=1.5, track_keys=True)["skip_reasons"] == {"heat": 2}`


### `tests/backtesting/test_portfolio_replay_v212.py::test_skip_reasons_name_each_cap`

- Stamp: v212 -> closed pre-registration table
- Classified: move, live guard
- Asserted:
  - `assert _run(two, heat_cap_pct=1.5, track_keys=True)["skip_reasons"] == {"heat": 1}`
  - `assert out["skip_reasons"] == {"sector": 1}`
  - `assert _run(two, max_open=1, track_keys=True)["skip_reasons"] == {"max_open": 1}`
  - `assert _run(same, track_keys=True)["skip_reasons"] == {"one_per_ticker": 1}`


### `tests/backtesting/test_portfolio_replay_v212.py::test_taken_keys_follow_take_order_and_exits_free_capacity`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert out["taken_keys"] == ["AAA|2021-01-04", "CCC|2021-01-11"]`
  - `assert (out["trades_skipped"], out["notional_capped"]) == (1, 0)`


### `tests/backtesting/test_portfolio_replay_v212.py::test_the_cluster_callback_skips_and_sees_the_open_book`

- Stamp: v212 -> closed pre-registration table
- Classified: move, live guard
- Asserted:
  - `assert (out["trades_taken"], out["skip_reasons"]) == (1, {"cluster": 1})`
  - `assert seen == [([], "AAA", 1.0), (["AAA"], "BBB", 1.0)]`

Recorded 2026-12-09 (planning batch):

### `tests/test_config_v212_limit_entry.py::test_env_example_ships_it_at_zero`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert dotenv_values(REPO / ".env.example").get(KNOB) == "0"`


### `tests/test_config_v212_limit_entry.py::test_help_states_the_rule_and_the_default`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert phrase in text, phrase`


### `tests/test_config_v212_limit_entry.py::test_knob_is_an_inert_searchable_float`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert (f.key, f.section, f.type, f.default) == (KNOB, "Trade Filters & Risk", "float", "0")`
  - `assert (f.min, f.max, f.step) == (0, 0.9, 0.01)`
  - `assert f.search_class == "searchable" and KNOB in config.searchable_attrs()`
  - `assert config._cast(f, f.default) == 0.0`
  - `assert config.CONFLUENCE_LIMIT_ENTRY_F == 0.0`


### `tests/test_config_v212_limit_entry.py::test_measure_arms_parses_the_knob`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert parse_knob(f"{KNOB}=0.5") == (KNOB, 0.5)`


### `tests/test_config_v212_limit_entry.py::test_reachability_row_is_confluence_only_and_names_its_own_replay`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert reach.classify(KNOB) == reach.REACHABLE`
  - `assert row.observed_by == reach.C`
  - `assert "confluence_limit_replay.py" in row.reason`
  - `assert "measure_arms.py" in row.reason`
  - `assert row.fixture_observable is False`


### `tests/test_config_v212_limit_entry.py::test_scan_params_carries_the_knob`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert ScanParams.from_config().confluence_limit_entry_f == value`


### `tests/test_config_v212_limit_entry.py::test_scan_params_default_is_off`

- Stamp: v212 -> closed pre-registration table
- Classified: delete, measured-answer
- Asserted:
  - `assert ScanParams.from_config().confluence_limit_entry_f == 0.0`

