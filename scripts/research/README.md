# scripts/research/

One-off research scripts that **describe the market** rather than test a
strategy. Nothing here is a backtest, a screen or a gate: a figure from these
scripts never licenses a live change (`docs/claude/backtest-methodology.md`).

Rules for every script in this folder:

- A fixed end date in the script, never "today", so a rerun reproduces the
  committed results doc.
- Inputs come from a hash-pinned cache; the script refuses to run when a
  file's SHA-256 differs from the recorded value.
- Any run past a few minutes checkpoints each finished unit to disk and a
  restart skips it (CLAUDE.md § Long runs).
- Results go to `docs/superpowers/results/` as Markdown written with
  `encoding="utf-8", newline="\n"`, carrying the command, the end date and
  the input hashes.

| Script | Plan | Cache | Results |
|---|---|---|---|
| `regime_base_rates.py` (SPY base rates under the v239 bear-regime rules, 1993 → 2026-11-20; DESCRIPTION, moves no gate) | v244 | `data/backtest_cache_regime/` (`scripts/data/fetch_regime_data.py`) | `docs/superpowers/results/2026-11-23-v244-regime-base-rates.md` |
| `trend_audit_general.py` (v270 Part 1: v239's regime engine G0 and challengers G1–G4 against a hindsight drawdown / 10% zigzag truth, 1993-12-13 → 2023-12-31; staged `stage0`..`stage3` + `family`; DESCRIPTION, moves no gate) | v270 | `data/backtest_cache_regime/` (`scripts/data/fetch_regime_data.py`) | `data/research/v270/general/stageN.{json,md}`, pasted into `docs/superpowers/results/2026-12-10-v270-trend-audit.md` |
| `trend_audit_intraday.py` (v270 Part 2: v259's intraday reader D0 and challengers D1–D3 against a seeded 0.4% session zigzag, 2016-01-04 → 2023-12-31; staged `stage0`..`stage3`, Stage 3 blocked until v259 Plan B's replay rows exist; DESCRIPTION, moves no gate) | v270 | `data/market_data/15min/SPY.csv` via `history_store.load(..., "rth")` + `data/backtest_cache_regime/SPY.csv` (sessions) | `data/research/v270/intraday/stageN.{json,md}`, pasted into `docs/superpowers/results/2026-12-10-v270-trend-audit.md` |
