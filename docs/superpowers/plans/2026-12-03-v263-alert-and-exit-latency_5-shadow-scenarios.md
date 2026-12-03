# v263 — Alert and exit latency, part 5: shadow dry run and Part A scenario tests

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Part A (Shadow end-of-scan set), § Goals and measurement, § Rollout, § Testing
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

V263-13 gives the rollout its yardstick. On an early scan, once the end pass
is done, the end-of-scan selection runs once more as a pure dry run over every
item the scan merged. The result is appended to `logs/early_post_shadow.jsonl`
next to what the early path actually posted, held, suppressed and sent from
the end pass, plus the heat at scan end. `scripts/reports/early_post_report.py`
turns those rows into the two numbers the spec's Rollout step 2 asks for.
V263-14 is the spec's Part A test list, run end to end through
`_sync_run_scan` with the real consumer thread: `off`/`on` parity, the binding
cap, the single consumer at the reserve, suppression, the three kill
triggers, a consumer halt and the callers that must never post early.

**Shapes from part 4 (committed; index Handoff 25).** `_sync_run_scan` builds
`ectx = _early_ctx(scan_items, mctx, tally, ap, spy_df, len(tickers), early_post_wake, reserve_cap)`
(`None` on an end-of-scan scan) just above the ANALYZE phase, and later runs
`_end_pass(end_items, ap, fresh_data, ectx=ectx, requotes=requotes)`. After
`EarlyPoster.finish()` the scan thread alone reads `_EarlyCtx`: `merged` (the
scan's own `scan_items`, every raw item the merge kept, fallback tickers
included), `deduped`, `end_items`, `held` (`(item, Requote)` pairs),
`requotes`, `consumed`, `fallback`, `sink` (`sink.posted` holds the early alert
tuples `(embed, chart_path, plan_v2, simple_embed)`). `ap.posted` maps ticker →
score of early posts, `ap.suppressed` holds `{ticker, by_ticker, score, by_score}`
rows, and `ap.alerts` holds the end-pass alert tuples. The V263-11 test file
`tests/scanning/test_early_post_scan.py` exports the fixtures `early`
(T0 only, one fully-qualifying item per ticker, switch on, cap 100 %),
`outbox` (records `stub`/`fill`/`threads`) and the helper `_run(wake, progress=None)`.

**`off` is byte-identical** (index Handoff 2). Neither task adds a branch, a
store call or a network call to an `off` scan.

### Task V263-13: Shadow dry run, `early_post_shadow.jsonl`, comparison report

**Model:** sonnet — a pure selection function, a JSONL writer, a report script and two no-branch hooks in `_sync_run_scan`, all against fixed contracts.

**Needs:** V263-11 and V263-11b (the `_EarlyCtx` fields, `_end_pass`, the `early`/`outbox`/`_run` test exports). It can run beside V263-12 (index § Parallelisation).

**Files:**
- Create: `swingbot/core/scanning/early_shadow.py`
- Modify: `swingbot/core/scanning/scan_run.py` — the `from . import (...)` list gains `early_shadow`; new `_shadow_open_at_start`, `_shadow_row`, `_write_shadow` placed right above `_sync_run_scan`; two lines in `_sync_run_scan`
- Modify: `tests/scanning/test_early_post_scan.py` — the `early` fixture redirects the shadow file. Without this, every V263-11 test that runs `on` appends to the checkout's real `logs/`. This file is not in V263-13's ledger row (reported to the controller).
- Create: `scripts/reports/early_post_report.py`
- Create: `tests/scanning/test_early_shadow.py`, `tests/scanning/test_early_post_report.py` (`tests/scanning/` is already the `scanning` suite)

**Interfaces:**
- Consumes: `dedup.dedup_scan_items(items) -> list`, which sets `combined_from` and `cluster_siblings` on each representative, so here it only ever sees copies. `heat.heat_check(open_trades, balance, candidate_risk_pct, cap_pct=None) -> dict` and `heat.open_heat(open_trades, balance) -> float` (`swingbot/core/edge/heat.py`; a trade's risk is its `risk_pct` key when set). `swallowed(log, tag, exc, msg, *args, level=..., exc_info=...)`. V263-11's `_EarlyCtx` and the test exports named above.
- Produces (index Contracts, V263-13):
  - `early_shadow.SHADOW_PATH = os.path.join(config.LOG_DIR, "early_post_shadow.jsonl")`.
  - `dry_run_selection(items: list, *, open_tickers_at_start: set[str], open_trades_at_start: list, balance: float, risk_pct: float, cap_pct: float, max_alerts: int) -> list[dict]`, rows `{ticker, horizon, direction, score, heat_blocked}`.
  - `append_shadow(row: dict, path: str | None = None) -> None`, where `row` = `{ts, posted_early, held, end_pass, suppressed, shadow, heat_end_pct, cap_pct}`. Each list holds `{ticker, horizon, direction, score}`; `shadow` rows also carry `heat_blocked`.
  - Report: `compare(rows: list[dict]) -> dict` with keys `scans`, `alerts`, `early_not_in_shadow`, `early_not_in_shadow_pct`, `shadow_not_posted`, `max_heat_end_pct`, `cap_pct`, `heat_over_cap_scans`; `main(argv: list[str] | None = None) -> int`.
  - Module-internal (no other task uses them): `item_row(item) -> dict`, `alert_row(alert: tuple, scores: dict) -> dict | None`, `suppressed_row(row: dict) -> dict`, `best_scores(items) -> dict[str, int]`.

**Design.**

- **`early_shadow.py`** never imports `scan_run`. It makes no store, network or Discord call and writes only the one file. Module docstring: this is the shadow end-of-scan set the rollout compares against (spec § Rollout step 2). The dry run and the file are removed one release after the switch is judged (owner: V263-24).
- **`item_row(item)`** returns `{"ticker": item.result.ticker, "horizon": item.result.horizon_key, "direction": item.result.trend, "score": item.conf.score}`.
- **`alert_row(alert, scores)`** reads `plan = alert[2]`. It returns `None` when `plan` is `None`, because an alert built without a v2 plan has no ticker to compare. Otherwise it returns `{"ticker": plan.ticker, "horizon": plan.horizon_key, "direction": plan.direction, "score": scores.get(plan.ticker)}`.
- **`suppressed_row(row)`** returns `{"ticker": row["ticker"], "horizon": None, "direction": None, "score": row["score"]}`. The `alert.suppressed` row carries neither horizon nor direction.
- **`best_scores(items)`** maps each ticker to the highest `conf.score` among its items.
- **`dry_run_selection`** models today's scheduled end-of-scan path (`require_confirmation=True`) over the scan's raw items. The body decides the semantics, so here it is:

```python
def dry_run_selection(items, *, open_tickers_at_start, open_trades_at_start, balance,
                      risk_pct, cap_pct, max_alerts):
    reps = dedup.dedup_scan_items([copy.copy(item) for item in items])
    reps.sort(key=lambda it: (it.all_requirements_met, it.conf.score), reverse=True)
    book, taken, rows = list(open_trades_at_start), set(open_tickers_at_start), []
    for item in reps:
        ticker = item.result.ticker
        if not item.all_requirements_met or ticker in taken:
            continue
        taken.add(ticker)
        # The off order logs the trade before the heat label, so the candidate
        # sits in the book when its own check runs (index Handoff 2).
        book.append({"ticker": ticker, "risk_pct": risk_pct})
        chk = heat.heat_check(book, balance, candidate_risk_pct=risk_pct, cap_pct=cap_pct)
        rows.append({**item_row(item), "heat_blocked": not chk["allowed"]})
    return rows[:max_alerts]
```

  Docstring: the requote rebuild and reversal settlement are not modelled, because they need the network and the store. A rebuild drop or a reversal therefore shows up as a difference in the report. Rows past `max_alerts` would have gone to the overflow digest on both paths.
- **`append_shadow(row, path=None)`** writes `json.dumps(row, sort_keys=True, default=str)` plus `"\n"` to `path or SHADOW_PATH`. It reads the module global at call time, so a test can patch it. It creates the parent directory first (`os.makedirs(..., exist_ok=True)`) and opens the file with `encoding="utf-8"`.
- **`scan_run.py`** gets three helpers:
  - `_shadow_open_at_start(ectx, ap) -> list | None` returns `None` when `ectx is None`, else `ap.trade_log.get_trades(status="open", limit=None)`.
  - `_shadow_row(ectx, ap, open_at_start: list) -> dict` builds the `append_shadow` row. It reads `balance, risk = ap.account_cfg.get("balance", 0.0), ap.account_cfg.get("risk_pct", 1.0)` (the keys the heat gate reads), `cap = config.PORTFOLIO_HEAT_CAP_PCT` and `scores = early_shadow.best_scores(ectx.merged)`. The fields are:
    - `ts`: `datetime.now(timezone.utc).isoformat(timespec="seconds")`.
    - `posted_early`: `alert_row(a, ap.posted)` over `ectx.sink.posted`.
    - `held`: `item_row(item)` over `ectx.held`.
    - `end_pass`: `alert_row(a, scores)` over `ap.alerts`.
    - `suppressed`: `suppressed_row(r)` over `ap.suppressed`.
    - `shadow`: `dry_run_selection(list(ectx.merged), open_tickers_at_start={t.get("ticker") for t in open_at_start}, open_trades_at_start=open_at_start, balance=balance, risk_pct=risk, cap_pct=cap, max_alerts=getattr(config, "MAX_ALERTS_PER_SCAN", 10))`.
    - `heat_end_pct`: `round(heat_mod.open_heat(ap.trade_log.get_trades(status="open", limit=None), balance), 3)`.
    - `cap_pct`: `cap`.

    `None` rows from `alert_row` are dropped.
  - `_write_shadow(ectx, ap, open_at_start) -> None` returns at once when `ectx is None`. Otherwise it calls `early_shadow.append_shadow(_shadow_row(ectx, ap, open_at_start))` inside a `try`. Any exception goes through `swallowed(log, "scan.early_post.shadow", exc, "Early-post shadow row not written: %s", exc, level=logging.WARNING, exc_info=True)`. The shadow is measurement only and never stops a scan.
  - In `_sync_run_scan`, add `open_at_start = _shadow_open_at_start(ectx, ap)` directly below the `ectx = _early_ctx(...)` line. That is before any ticker is analysed, so the snapshot is the book the end-of-scan path would have started from. Add `_write_shadow(ectx, ap, open_at_start)` directly below the `_end_pass(...)` call. That is before the strategy pass appends to `alerts`, so `ap.alerts` holds only the confluence end pass. Neither line branches, and neither touches a store on an `off` scan. No `heat_check` or `cluster_check` call is added to `scan_run.py`, because `test_gap_sizing_cap_invariants.py` counts exactly two.
- **`scripts/reports/early_post_report.py`** starts with the `sys.path.insert(0, <repo root>)` line used by `sizing_shadow_report.py`, then imports `early_shadow`. It defines `PASS_EARLY_PCT = 5.0` (spec § Rollout step 2).
  - `compare(rows)` matches on `(ticker, direction)` within each scan row:
    - `alerts` = Σ `len(posted_early) + len(end_pass)`.
    - `early_not_in_shadow` = early rows whose key is not in that scan's `shadow`.
    - `shadow_not_posted` = shadow rows whose key is in neither `posted_early` nor `end_pass`. These are end-of-scan alerts the early path suppressed, held and dropped, or never built.
    - `early_not_in_shadow_pct` = `round(100 * early_not_in_shadow / alerts, 2)`, or `0.0` with no alerts.
    - `max_heat_end_pct` = the highest `heat_end_pct`, or `None` with no rows.
    - `cap_pct` = the last row's `cap_pct`, or `None`.
    - `heat_over_cap_scans` = rows with `heat_end_pct > cap_pct + 1e-9`.
  - `main(argv)` uses argparse with `--path` (default `early_shadow.SHADOW_PATH`), `--since YYYY-MM-DD` (keeps rows whose `ts[:10] >= since`) and `--json` (prints `json.dumps(compare(rows), indent=2)`).
    - A missing file or no rows prints `no early-post shadow rows in <path>` and returns 1.
    - Otherwise it prints one line per key, then three verdict lines, and returns 0:
      - `early posted, not in shadow: <n> of <alerts> (<pct>%) -- PASS` (or `FAIL`; pass is `pct <= PASS_EARLY_PCT`)
      - `heat above the cap: <k> scan(s) -- PASS` (pass is `k == 0`)
      - `signal_to_post_s p50: read alert.posted from the v261 events`
  - The file ends with `if __name__ == "__main__": raise SystemExit(main())`.

- [ ] **Step 1: Redirect the shadow file in the V263-11 fixture.** In `tests/scanning/test_early_post_scan.py`, add `early_shadow` to the `from swingbot.core.scanning import ...` line, give `early` a `tmp_path` parameter, and add this as its first line:

```python
    monkeypatch.setattr(early_shadow, "SHADOW_PATH", str(tmp_path / "logs" / "early_post_shadow.jsonl"))
```

- [ ] **Step 2: Write the failing unit and scan tests** in `tests/scanning/test_early_shadow.py`

```python
"""v263 V263-13: the shadow end-of-scan set. The scan tests are DB-backed (a real
TradeLog through _scan_env): run /replicate-prod-db first."""
import json
import os
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.scanning import early_shadow, scan_run
from tests.scanning.test_early_post_scan import _run, early, outbox  # noqa: F401 (fixtures)
from tests.scanning.test_scan_rebuild_wiring import _Store

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")


def _item(ticker, score, *, ok=True, trend="bullish", entry=100.0):
    plan = SimpleNamespace(entry=entry, take_profit=entry * 1.1, stop_loss=entry * 0.95,
                           stop_distance_pct=5.0)
    return SimpleNamespace(
        result=SimpleNamespace(ticker=ticker, trend=trend, strategy="RSI", horizon_key="4w"),
        plan=plan, conf=SimpleNamespace(score=score, level=3), all_requirements_met=ok)


def _select(items, *, open_trades=(), cap=6.0, max_alerts=10):
    return early_shadow.dry_run_selection(
        items, open_tickers_at_start={t["ticker"] for t in open_trades},
        open_trades_at_start=list(open_trades), balance=10_000.0, risk_pct=1.0,
        cap_pct=cap, max_alerts=max_alerts)


def _rows():
    with open(early_shadow.SHADOW_PATH, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def test_the_shadow_file_lives_in_the_log_dir():
    assert early_shadow.SHADOW_PATH.endswith("early_post_shadow.jsonl")
    assert os.path.dirname(early_shadow.SHADOW_PATH) == config.LOG_DIR


def test_the_dry_run_is_best_first_and_skips_unmet_and_open_tickers():
    items = [_item("AAPL", 60), _item("MSFT", 90), _item("NVDA", 99, ok=False),
             _item("XOM", 80), _item("MSFT", 70, trend="bearish")]
    rows = _select(items, open_trades=[{"ticker": "XOM", "risk_pct": 1.0}])
    assert [(r["ticker"], r["direction"], r["score"]) for r in rows] == [
        ("MSFT", "bullish", 90), ("AAPL", "bullish", 60)]   # one trade per ticker
    assert rows[0] == {"ticker": "MSFT", "horizon": "4w", "direction": "bullish",
                       "score": 90, "heat_blocked": False}


def test_the_dry_run_counts_the_candidate_like_the_end_of_scan_path():
    rows = _select([_item("AAPL", 90), _item("MSFT", 80)],
                   open_trades=[{"ticker": "XOM", "risk_pct": 3.0}], cap=5.0)
    # AAPL: 3 + 1 in the book, + 1 candidate = 5 <= 5. MSFT: 5 + 1 > 5, flagged.
    assert [(r["ticker"], r["heat_blocked"]) for r in rows] == [("AAPL", False), ("MSFT", True)]


def test_the_dry_run_stops_at_the_per_scan_cap():
    rows = _select([_item(t, s) for t, s in (("A", 50), ("B", 70), ("C", 60))], max_alerts=2)
    assert [r["ticker"] for r in rows] == ["B", "C"]


def test_the_dry_run_leaves_the_scan_items_untouched():
    items = [_item("AAPL", 90), _item("AAPL", 80)]          # one dedup cluster
    _select(items)
    assert not any(hasattr(i, "combined_from") or hasattr(i, "cluster_siblings") for i in items)


def test_rows_for_alerts_items_and_suppressions():
    plan = SimpleNamespace(ticker="AAPL", horizon_key="2w", direction="bearish")
    assert early_shadow.alert_row(("e", None, plan, None), {"AAPL": 72}) == {
        "ticker": "AAPL", "horizon": "2w", "direction": "bearish", "score": 72}
    assert early_shadow.alert_row(("e", None, None, None), {}) is None
    assert early_shadow.suppressed_row(
        {"ticker": "MSFT", "by_ticker": "AAPL", "score": 60, "by_score": 72}) == {
        "ticker": "MSFT", "horizon": None, "direction": None, "score": 60}
    assert early_shadow.best_scores([_item("A", 50), _item("A", 70), _item("B", 10)]) == {
        "A": 70, "B": 10}


def test_append_shadow_writes_one_line_per_call(tmp_path, monkeypatch):
    path = tmp_path / "deep" / "shadow.jsonl"
    early_shadow.append_shadow({"ts": "t1", "shadow": []}, str(path))
    monkeypatch.setattr(early_shadow, "SHADOW_PATH", str(path))
    early_shadow.append_shadow({"ts": "t2", "shadow": []})
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["ts"] for line in lines] == ["t1", "t2"]


def test_an_early_scan_appends_one_row_and_the_dry_run_adds_no_side_effect(early, outbox):
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert len(_Store.plans) == len(outbox["stub"]) == len(progress.early_alerts) == 1
    assert len(scan_run.trade_log.get_trades(status=None, limit=None)) == 1
    [row] = _rows()
    assert set(row) == {"ts", "posted_early", "held", "end_pass", "suppressed", "shadow",
                        "heat_end_pct", "cap_pct"}
    assert [r["ticker"] for r in row["posted_early"]] == ["T0"]
    assert [r["ticker"] for r in row["shadow"]] == ["T0"]
    assert row["posted_early"][0]["direction"] == row["shadow"][0]["direction"]
    assert row["held"] == row["end_pass"] == row["suppressed"] == []
    assert row["cap_pct"] == 100.0 and row["heat_end_pct"] >= 0.0


@pytest.mark.parametrize("wake, switch", [(None, "on"), (lambda: None, "off")])
def test_an_end_of_scan_scan_writes_no_shadow_row(early, outbox, monkeypatch, wake, switch):
    monkeypatch.setattr(config, "ALERT_EARLY_POST", switch)
    _run(wake)
    assert not os.path.exists(early_shadow.SHADOW_PATH)


def test_a_failing_shadow_write_never_breaks_the_scan(early, outbox, monkeypatch, caplog):
    def boom(row, path=None):
        raise OSError("disk full")

    monkeypatch.setattr(early_shadow, "append_shadow", boom)
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert len(progress.early_alerts) == 1
    assert "Early-post shadow row not written" in caplog.text
```

- [ ] **Step 3: Write the failing report tests** in `tests/scanning/test_early_post_report.py`

```python
"""v263 V263-13: the rollout comparison over early_post_shadow.jsonl."""
import json

from scripts.reports import early_post_report as rep


def _r(ticker, direction="bullish", score=70):
    return {"ticker": ticker, "horizon": "4w", "direction": direction, "score": score}


ROWS = [
    {"ts": "2026-12-08T15:00:00+00:00", "posted_early": [_r("AAPL"), _r("MSFT")],
     "end_pass": [_r("XOM")], "held": [], "suppressed": [],
     "shadow": [_r("AAPL"), _r("XOM"), _r("NVDA")], "heat_end_pct": 5.5, "cap_pct": 6.0},
    {"ts": "2026-12-09T15:00:00+00:00", "posted_early": [_r("TSLA", "bearish")],
     "end_pass": [], "held": [_r("AMD")], "suppressed": [],
     "shadow": [_r("TSLA", "bullish")], "heat_end_pct": 6.5, "cap_pct": 6.0},
]


def test_compare_counts_both_rollout_numbers_and_the_heat():
    out = rep.compare(ROWS)
    assert out == {"scans": 2, "alerts": 4, "early_not_in_shadow": 2,     # MSFT; TSLA short
                   "early_not_in_shadow_pct": 50.0, "shadow_not_posted": 2,  # NVDA; TSLA long
                   "max_heat_end_pct": 6.5, "cap_pct": 6.0, "heat_over_cap_scans": 1}


def test_compare_on_no_rows():
    assert rep.compare([]) == {"scans": 0, "alerts": 0, "early_not_in_shadow": 0,
                               "early_not_in_shadow_pct": 0.0, "shadow_not_posted": 0,
                               "max_heat_end_pct": None, "cap_pct": None,
                               "heat_over_cap_scans": 0}


def _write(tmp_path, rows):
    path = tmp_path / "shadow.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def test_main_prints_json_for_the_rows_since_a_day(tmp_path, capsys):
    path = _write(tmp_path, ROWS)
    assert rep.main(["--path", path, "--since", "2026-12-09", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["scans"] == 1 and out["early_not_in_shadow"] == 1


def test_main_prints_the_pass_lines(tmp_path, capsys):
    assert rep.main(["--path", _write(tmp_path, ROWS[:1])]) == 0
    text = capsys.readouterr().out
    assert "early posted, not in shadow: 1 of 3 (33.33%) -- FAIL" in text
    assert "heat above the cap: 0 scan(s) -- PASS" in text


def test_main_without_rows_returns_1(tmp_path, capsys):
    assert rep.main(["--path", str(tmp_path / "missing.jsonl")]) == 1
    assert "no early-post shadow rows" in capsys.readouterr().out
```

- [ ] **Step 4: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_shadow.py tests/scanning/test_early_post_report.py`
Expected: FAIL. Collection stops on `ImportError: cannot import name 'early_shadow'` and `ModuleNotFoundError: No module named 'scripts.reports.early_post_report'`.

- [ ] **Step 5: Implement** `swingbot/core/scanning/early_shadow.py`, the three helpers and two lines in `scan_run.py`, and `scripts/reports/early_post_report.py`, as in Design.

- [ ] **Step 6: Run the new tests, V263-11's file and the pins**

Run `/replicate-prod-db` first if this session has not. Then:
Run: `python scripts/dev/testrun.py file tests/scanning/test_early_shadow.py tests/scanning/test_early_post_report.py tests/scanning/test_early_post_scan.py tests/scanning/test_scan_rebuild_wiring.py tests/scanning/test_gap_sizing_cap_invariants.py tests/infra/test_swallowed_ratchet.py`
Expected: PASS, `0 failed`, `0 xfailed`. If the swallow ratchet counts sites per module, register the new `"scan.early_post.shadow"` tag the way its docstring says.

- [ ] **Step 7: Complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 with no baseline change. `_sync_run_scan` gains only two plain calls, so its number is unchanged. `dry_run_selection`, `compare`, `main` and the three `scan_run` helpers are each under 10.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/scanning/early_shadow.py swingbot/core/scanning/scan_run.py scripts/reports/early_post_report.py tests/scanning/test_early_shadow.py tests/scanning/test_early_post_report.py tests/scanning/test_early_post_scan.py
git commit -m "feat(v263): shadow end-of-scan set for early scans and the rollout report"
```

### Task V263-14: Part A scenario tests: parity, binding cap, suppression, kill, halt, other callers

**Model:** opus — end-to-end concurrency scenarios through the real consumer thread, where each expected count has to be derived from the heat arithmetic and the label order of both paths.

**Needs:** V263-12 and V263-13 (`ScanProgress.early_alerts/held/posted_before_kill`, the shadow redirect in the `early` fixture). Tests only: if a scenario fails, the bug is in the task that owns the code (V263-7, V263-10, V263-11, V263-11b). Fix it there, in this branch, with that task's tests, never by loosening an assertion here.

**Files:**
- Create: `tests/scanning/test_early_post_scenarios.py` (`tests/scanning/` is already the `scanning` suite)

**Interfaces:**
- Consumes: from `tests/scanning/test_early_post_scan.py`, the fixtures `early` and `outbox` and the helper `_run(wake, progress=None)`. `_Store` comes from `test_scan_rebuild_wiring.py` and `_structured_df` from `test_engine_v2_plans.py`. In `scan_run` (module globals the scan looks up at call time, so monkeypatches reach the consumer thread too): `_merge_ticker(per_ticker, ctx, tally)`, `_scan_ticker(*args)`, `_kill_inputs(spy_df) -> (dd_pct, spy_move_pct)`, `_already_open(item, ap) -> bool` (V263-6; it runs `_try_reversal`, the reversal settlement), `_maybe_run_strategy_pass(**kwargs)`, `build_embed`, `load_watchlist`, `heat_mod.heat_check`, `corr_mod.cluster_exposure(open_trades, ticker, fresh_data, balance)`, `corr_mod.cluster_check(exposure, risk_pct)`, `events.emit`, `trade_log`. Also `throttle.KILL_DATA_FAIL_FRAC` (read by `check_kill_triggers` at call time), `config.SCAN_WORKERS` (`map_tickers` runs serially in the scan thread at 1, so arrival order is the watchlist order), and `alert_outbox.stub_alert(plan, *, analysed_at, channel_id, ...)`.
- Produces: nothing other tasks consume.

**Why fakes for heat and cluster.** Every ticker gets the same structured frame, so real correlation would cluster all of them, and real trade risk depends on sizing. The fakes make the arithmetic exact. Each open trade is 1 % heat and every candidate adds 1 %. The cap is `cap_pct` when given, else `config.PORTFOLIO_HEAT_CAP_PCT`, the same rule `heat_check` uses. The cluster of a ticker is every other open ticker, and it fails only in the scenarios that set `clustered=True`. The fakes replace attributes of the shared `heat`/`correlation` modules, so V263-13's shadow dry run uses them too. That is harmless, because no scenario asserts on the shadow.

**Spec § Testing (Part A) → test.** Covered here:
- off/on parity with a cap that does not bind: `test_off_and_on_post_the_same_alerts_with_the_same_fields`
- binding cap and best-first: `test_a_binding_cap_holds_early_posts_at_the_reserve_and_allocates_best_first`
- the single consumer: `test_two_tickers_together_never_both_pass_the_reserve` (index Review Focus 2)
- suppression: `test_a_cluster_sibling_after_an_early_post_is_suppressed_never_withdrawn` (with the `off` contrast)
- drawdown/SPY: `test_a_pre_analysis_kill_labels_every_early_alert`
- running `data_fail_frac`: `test_a_running_data_failure_labels_only_the_later_alerts`
- halt: `test_an_outbox_halt_on_the_consumer_halts_the_scan`
- requote and reversal on the early path: `test_requote_and_reversal_settlement_run_on_the_consumer`
- other callers: `test_manual_recap_short_and_strategy_paths_never_name_the_early_path` and `test_strategy_pass_alerts_ride_the_return_path_on_an_early_scan`

Covered elsewhere:
- restart between outbox write and Discord: V263-4 `test_a_claimed_unacked_row_is_resent_once` and `test_an_unfilled_stub_posts_the_plan_fallback_after_the_hold`
- per-ticker exception fallback: V263-11b's two error-routing tests
- the shadow dry run's side effects: V263-13
- the admin-UI scan and `_session_scan_tick`: V263-12

- [ ] **Step 1: Write the tests** in `tests/scanning/test_early_post_scenarios.py`

```python
"""v263 V263-14: Part A scenarios end to end through _sync_run_scan with the real
early-post consumer thread (spec § Testing). DB-backed (real TradeLog and kill
switch): run /replicate-prod-db first. Heat and cluster are counting fakes:
every open trade is 1 % heat and every candidate adds 1 %."""
import dataclasses
import inspect
import threading
import time
from pathlib import Path

import pytest
import sqlalchemy as sa

import swingbot.config as config
from swingbot.core.db import engine as db_engine
from swingbot.core.db.schema import METADATA
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.edge import throttle
from swingbot.core.scanning import alert_outbox, fetch, scan_run
from tests.scanning.test_early_post_scan import _run, early, outbox  # noqa: F401 (fixtures)
from tests.scanning.test_engine_v2_plans import _structured_df
from tests.scanning.test_scan_rebuild_wiring import _Store

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")
REPO = Path(__file__).resolve().parents[2]


def _book(monkeypatch, scores: dict, *, workers=1, clustered=False):
    """Tickers in `scores` order, one alerting item each at that score."""
    df = _structured_df()
    monkeypatch.setattr(scan_run, "load_watchlist", lambda: list(scores))
    monkeypatch.setattr(fetch, "get_daily_data",
                        lambda t, period=None: df.copy() if t in scores else None)
    monkeypatch.setattr(config, "SCAN_WORKERS", workers)
    monkeypatch.setattr(config, "MAX_ALERTS_PER_SCAN", 10)
    seen = {"embeds": [], "heat": [], "active": 0, "max_active": 0}
    lock, inner = threading.Lock(), scan_run._merge_ticker

    def merge(pt, ctx, tally):
        items = inner(pt, ctx, tally)
        for item in items:
            item.conf = dataclasses.replace(item.conf, score=scores[item.result.ticker])
        return items

    def heat(open_trades, balance, candidate_risk_pct, cap_pct=None):
        with lock:
            seen["active"] += 1
            seen["max_active"] = max(seen["max_active"], seen["active"])
        time.sleep(0.02)                                   # widen any race window
        cap = cap_pct if cap_pct is not None else config.PORTFOLIO_HEAT_CAP_PCT
        used = float(len(open_trades))
        seen["heat"].append((threading.current_thread().name, used, cap))
        with lock:
            seen["active"] -= 1
        return {"allowed": used + 1.0 <= cap + 1e-9, "open_heat": used,
                "remaining": max(0.0, cap - used), "cap": cap}

    def exposure(open_trades, ticker, fresh_data, balance):
        return {"cluster": [t["ticker"] for t in open_trades if t["ticker"] != ticker]}

    def cluster(exp, risk_pct):
        return {"allowed": not (clustered and exp["cluster"]), "cluster": exp["cluster"],
                "correlated_heat": float(len(exp["cluster"]))}

    def embed(item, *a, **k):
        seen["embeds"].append({
            "ticker": item.result.ticker, "thread": threading.current_thread().name,
            "plan": (item.plan.entry, item.plan.stop_loss, item.plan.take_profit),
            **{flag: getattr(item, f"{flag}_blocked", None) is not None
               for flag in ("heat", "cluster", "kill_switch")}})
        return "embed"

    monkeypatch.setattr(scan_run, "_merge_ticker", merge)
    monkeypatch.setattr(scan_run.heat_mod, "heat_check", heat)
    monkeypatch.setattr(scan_run.corr_mod, "cluster_exposure", exposure)
    monkeypatch.setattr(scan_run.corr_mod, "cluster_check", cluster)
    monkeypatch.setattr(scan_run, "build_embed", embed)
    return seen


def _reset():
    """tests/conftest.py's after-test truncate, mid-test."""
    names = ", ".join(t.name for t in METADATA.sorted_tables)
    with db_engine.get_engine().begin() as conn:
        conn.execute(sa.text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    _Store.plans = []


def _tickers(alerts):
    return [a[2].ticker for a in alerts]


def _built(seen, *, early_thread):
    return [e for e in seen["embeds"] if (e["thread"] == "early-post") is early_thread]


def test_off_and_on_post_the_same_alerts_with_the_same_fields(early, outbox, monkeypatch):
    seen = _book(monkeypatch, {"T0": 60, "T1": 80, "T2": 70}, workers=4)

    def snapshot():
        plans = sorted((p.ticker, p.horizon_key, p.direction, p.entry_type, p.trigger_price,
                        p.stop_loss, p.tp1, p.tp2, p.quality_score) for p in _Store.plans)
        trades = sorted((t["ticker"], t["direction"], t["entry"], t["stop_loss"], t["take_profit"])
                        for t in scan_run.trade_log.get_trades(status=None, limit=None))
        built = sorted((e["ticker"], e["plan"], e["heat"], e["cluster"], e["kill_switch"])
                       for e in seen["embeds"])
        return plans, trades, built

    off_alerts, _, _ = _run(None)
    off, off_quotes = snapshot(), [sorted(q) for q in early["quotes"]]
    _reset()
    seen["embeds"].clear()
    early["quotes"].clear()
    progress = scan_run.ScanProgress()
    on_alerts, _, _ = _run(lambda: None, progress)
    assert len(off[0]) == 3 and snapshot() == off
    assert on_alerts == [] and len(progress.early_alerts) == len(off_alerts) == 3
    assert sorted((a[0], a[1], a[3]) for a in progress.early_alerts) == sorted(
        (a[0], a[1], a[3]) for a in off_alerts)
    assert off_quotes == [["T0", "T1", "T2"]]                       # one batch re-quote
    assert sorted(early["quotes"]) == [["T0"], ["T1"], ["T2"]]      # one per ticker, early
    assert {e["thread"] for e in seen["embeds"]} == {"early-post"}


@pytest.mark.parametrize("cap, reserve, flagged", [
    (4.0, 25.0, {"T3": True, "T4": True}),   # 3 = 4 x 0.75; the off order counts twice (Handoff 2)
    (5.0, 40.0, {"T3": False, "T4": True}),  # the best held plan takes the last slot
])
def test_a_binding_cap_holds_early_posts_at_the_reserve_and_allocates_best_first(
        early, outbox, monkeypatch, cap, reserve, flagged):
    seen = _book(monkeypatch, {"T0": 60, "T1": 70, "T2": 50, "T3": 90, "T4": 80})
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", cap)
    monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", reserve)
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert _tickers(progress.early_alerts) == ["T0", "T1", "T2"] and progress.held == 2
    assert all(h[2] == pytest.approx(3.0) for h in seen["heat"] if h[0] == "early-post")
    assert _tickers(alerts) == ["T3", "T4"]                                  # best first
    assert {e["ticker"]: e["heat"] for e in _built(seen, early_thread=False)} == flagged
    assert not any(e["heat"] for e in _built(seen, early_thread=True))


def test_two_tickers_together_never_both_pass_the_reserve(early, outbox, monkeypatch):
    seen = _book(monkeypatch, {"T0": 70, "T1": 80}, workers=2)
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 2.0)
    monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", 50.0)   # reserve cap 1.0: room for one
    barrier, real = threading.Barrier(2, timeout=5), scan_run._scan_ticker

    def together(*args, **kwargs):
        out = real(*args, **kwargs)
        barrier.wait()                         # both workers finish in the same instant
        return out

    monkeypatch.setattr(scan_run, "_scan_ticker", together)
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert len([h for h in seen["heat"] if h[0] == "early-post"]) == 2
    assert seen["max_active"] == 1
    assert len(progress.early_alerts) == 1 and progress.held == 1 and len(alerts) == 1
    assert [e["heat"] for e in _built(seen, early_thread=False)] == [True]  # flagged, size 0


@pytest.mark.parametrize("early_scan", [True, False], ids=["on", "off"])
def test_a_cluster_sibling_after_an_early_post_is_suppressed_never_withdrawn(
        early, outbox, monkeypatch, early_scan):
    emitted = []
    monkeypatch.setattr(scan_run.events, "emit", lambda name, **f: emitted.append((name, f)))
    seen = _book(monkeypatch, {"T0": 60, "T1": 80}, clustered=True)
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run((lambda: None) if early_scan else None, progress)
    suppressed = [f for name, f in emitted if name == "alert.suppressed"]
    if early_scan:
        assert _tickers(progress.early_alerts) == ["T0"] and alerts == []
        assert suppressed == [{"ticker": "T1", "by_ticker": "T0", "score": 80, "by_score": 60}]
        assert [p.ticker for p in _Store.plans] == ["T0"]
        assert [t["ticker"] for t in scan_run.trade_log.get_trades(status="open", limit=None)] == ["T0"]
        assert [e["ticker"] for e in seen["embeds"]] == ["T0"]
    else:                                      # today: both post, the later one flagged
        assert suppressed == [] and _tickers(alerts) == ["T1", "T0"]
        assert {e["ticker"]: e["cluster"] for e in seen["embeds"]} == {"T1": False, "T0": True}


@pytest.mark.parametrize("inputs", [(25.0, 0.0), (0.0, 99.0)], ids=["drawdown", "spy_move"])
def test_a_pre_analysis_kill_labels_every_early_alert(early, outbox, monkeypatch, inputs):
    monkeypatch.setattr(scan_run, "_kill_inputs", lambda spy_df: inputs)
    seen = _book(monkeypatch, {"T0": 60, "T1": 70})
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert len(progress.early_alerts) == 2
    assert [e["kill_switch"] for e in seen["embeds"]] == [True, True]
    assert progress.posted_before_kill == []


def test_a_running_data_failure_labels_only_the_later_alerts(early, outbox, monkeypatch):
    monkeypatch.setattr(throttle, "KILL_DATA_FAIL_FRAC", 0.2)
    seen = _book(monkeypatch, {"T0": 60, "T1": 70, "T2": 80, "T3": 90})
    calls, scored = [], scan_run._merge_ticker

    def merge(pt, ctx, tally):
        calls.append(1)
        if len(calls) == 2:                    # T1's frame fails: 1 of 4 = 25 % > 20 %
            tally.data_quality_failed += 1
            return []
        return scored(pt, ctx, tally)

    monkeypatch.setattr(scan_run, "_merge_ticker", merge)
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert {e["ticker"]: e["kill_switch"] for e in seen["embeds"]} == {
        "T0": False, "T2": True, "T3": True}
    assert progress.posted_before_kill == ["T0"]


def test_an_outbox_halt_on_the_consumer_halts_the_scan(early, outbox, monkeypatch):
    seen = _book(monkeypatch, {"T0": 60, "T1": 70, "T2": 80})
    recorded = alert_outbox.stub_alert                   # the outbox fixture's recorder

    def stub(plan, **kwargs):
        if plan.ticker == "T1":
            raise StoreWriteHalt("outbox down")
        return recorded(plan, **kwargs)

    monkeypatch.setattr(alert_outbox, "stub_alert", stub)
    progress = scan_run.ScanProgress()
    with pytest.raises(StoreWriteHalt):
        _run(lambda: None, progress)
    assert _tickers(progress.early_alerts) == ["T0"]
    assert [t["ticker"] for t in scan_run.trade_log.get_trades(status=None, limit=None)] == ["T0"]
    assert "T2" not in {p.ticker for p in _Store.plans}
    assert _built(seen, early_thread=False) == []                    # no end pass ran


def test_requote_and_reversal_settlement_run_on_the_consumer(early, outbox, monkeypatch):
    threads, real = [], scan_run._already_open
    monkeypatch.setattr(scan_run, "_already_open", lambda item, ap: (
        threads.append(threading.current_thread().name) or real(item, ap)))
    _run(lambda: None)
    assert threads == ["early-post"] and early["quotes"] == [["T0"]]


def test_manual_recap_short_and_strategy_paths_never_name_the_early_path():
    for rel in ("swingbot/commands/scanning/commands.py", "swingbot/commands/scanning/recap.py",
                "swingbot/core/scanning/short_run.py"):
        assert "early_post" not in (REPO / rel).read_text(encoding="utf-8"), rel
    assert "early_post" not in inspect.getsource(scan_run._maybe_run_strategy_pass)


def test_strategy_pass_alerts_ride_the_return_path_on_an_early_scan(early, outbox, monkeypatch):
    strat, threads, real = ("strategy-embed", None, None, None), [], scan_run._maybe_run_strategy_pass

    def spy(**kwargs):
        threads.append(threading.current_thread().name)
        out = real(**kwargs)
        kwargs["alerts"].append(strat)
        return out

    monkeypatch.setattr(scan_run, "_maybe_run_strategy_pass", spy)
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert alerts == [strat] and threads and threads[0] != "early-post"
    assert len(outbox["stub"]) == len(progress.early_alerts) == 1           # T0 only
```

Notes for the implementer:
- **`T1` in the halt test.** It is persisted before its stub, because the early order is persist → stub → `log_trade`. That is today's orphan-plan behaviour on a halt, so the test does not assert on T1's plan. `T2` is discarded by the halted drain (V263-10).
- **Parity mid-test reset.** `_reset` truncates the same tables the autouse `_store_database` fixture truncates after a test. If the `on` run still differs from the `off` run because of an in-process cache (a confirmation or cooldown memo), reset that cache in `_reset` and name it in a comment. Do not drop a compared field.
- **`(0.0, 99.0)`** is far above `throttle.KILL_SPY_MOVE_PCT`. Check the constant, and lower the value only if it is not.

- [ ] **Step 2: Run the tests**

Run `/replicate-prod-db` first if this session has not. Then:
Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scenarios.py`
Expected: PASS, `0 failed`, `0 xfailed`. These are tests over code that earlier tasks already built, so a red one is a real defect or a wrong derivation. Re-derive the expected numbers from the fakes' arithmetic (Why fakes, above) and the label order of each path (index Handoff 2) first. If the code is wrong, fix it in the owning task's file with a test there, then re-run this file alone.

- [ ] **Step 3: Run the neighbouring scan files once**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py tests/scanning/test_early_shadow.py tests/scanning/test_build_alert_checks.py tests/scanning/test_scan_rebuild_wiring.py`
Expected: PASS, `0 failed`, `0 xfailed`.

- [ ] **Step 4: Commit**

```bash
git add tests/scanning/test_early_post_scenarios.py
git commit -m "test(v263): Part A early-post scenarios end to end through the scan"
```

