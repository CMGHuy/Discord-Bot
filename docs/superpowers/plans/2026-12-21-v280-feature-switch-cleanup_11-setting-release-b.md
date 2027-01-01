# v280 — Feature-switch cleanup — Part 11: the refresher, the setting and release B

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the end of Group 2 and of the plan. V280-39b cuts the last branches that ask whether the refresher
runs, V280-40 removes the `MARKETDATA_LAYER` setting with every test pin of it, V280-41 is release B.

Order: V280-39b → V280-40 → V280-41, strictly. V280-39b starts from the tree V280-39 leaves.

**The rules in the header of part 10** (`…_10-layer-removal-release-b.md`, "Rules for every task here") bind this part
too. The ones that matter most here:

- V280-36's Step 1 was the eligibility gate for the whole switch. If it was closed, V280-39b and V280-40 are skipped with
  it and V280-41 ships what is merged.
- v280's parity tests and all goldens run unedited, green before the first edit and after the last one. The frozen admin
  goldens (`tests/admin_perf/golden/`, `tests/admin_snapshots/golden/`) are never regenerated.
- Code is quoted as of 2026-12-31. Find every anchor by its text; where an earlier task changed a quoted line, keep its
  text and take out the switch.
- `AGENTS.md` never grows. Production's `.env` is not edited. Nothing is pushed before the partner's answer in V280-41:
  any push to `main` deploys.
- One pytest process at a time per checkout, after one `/replicate-prod-db` per session.

# Phase 23 — The refresher always runs, the setting goes

### Task V280-39b: The refresher and the analytics bodies have one path

**Model:** opus — the refresher's cycle and the held-price alarm lose their guard; the stored Risk and Analytics figures must not move.

**Files:**
- Modify: `swingbot/core/analytics/page_bodies.py`, `swingbot/core/analytics/risk_payload.py`, `swingbot/core/analytics/risk_read_model.py`, `swingbot/core/analytics/prebuilt_views.py`
- Modify: `swingbot/refresher/loop.py`, `swingbot/refresher/snapshot_job.py`, `swingbot/commands/scanning/ops_watch.py`
- Modify: `swingbot/core/marketdata/shared/admin_refresh.py`, `swingbot/core/marketdata/data.py`, `swingbot/core/marketdata/fx.py` and `swingbot/core/marketdata/fx_convert.py` (docstrings), `scripts/dev/time_admin_routes.py`
- Modify: `docker-compose.yml` (comment), `docs/deploy/DEPLOY_HETZNER.md`
- Modify: `tests/refresher/test_admin_refresh_contract.py`, `tests/refresher/test_loop.py`, `tests/admin_snapshots/test_prebuilt_poll.py`, `tests/admin_snapshots/test_prebuilt_views.py`, `tests/admin_snapshots/test_snapshot_schedule.py`, `tests/admin_snapshots/golden_book.py`, `tests/admin_perf/test_prebuilt_etag.py`, `tests/admin_perf/test_prebuilt_read.py`, `tests/admin_market/test_page_loads_never_fetch.py`
- Modify: `tests/commands/test_ops_watch_off_loop.py`, `tests/commands/test_trade_monitor_shared_quote.py`, `tests/scanning/test_ops_watch.py`, `tests/scanning/test_log_levels_v111.py`, `tests/marketdata/test_data.py`, `tests/marketdata/test_fx_persisted.py`

**Interfaces:**
- Consumes (V280-39): nothing under `swingbot/admin/` calls `refresher_on`, `prefetch_prices`,
  `peek_cached_batch_price` or `warm_batch_price_cache_background`. Consumes (V280-26): `fingerprints.prebuilt_on` is gone.
- Produces: `admin_refresh.refresher_on` is gone, with `prebuilt_views.bars_kept` and the three `data.py` helpers.
  `page_bodies.to_account_currency(rows) -> list[dict]`, `prebuilt_views.views() -> list[ViewSpec]`,
  `loop.run_cycle(now=None) -> CycleReport`, `snapshot_job.poll_prebuilt(now=None) -> list[str]`,
  `snapshot_job.snapshot_step(ctx) -> None` and `ops_watch.held_price_tick(now=None)` keep their signatures. After this
  task no code reads `config.MARKETDATA_LAYER`.

Every condition here is `True` in production today, so each edit keeps the `True` branch. The three `data.py` helpers
warmed a display cache for page views; page views read stored values since V280-39. `_stale_batch_fallback` and
`_last_good_batch_price` stay: `get_current_price_batch` uses them.

- [ ] **Step 1: Check the start and the neighbours**

```bash
git log --oneline --grep="V280-39)"
git log --oneline --grep="V272-\|V277-\|V279-" -- swingbot/core/analytics swingbot/refresher swingbot/commands/scanning/ops_watch.py swingbot/admin | head
git grep -nE "refresher_on|bars_kept|MARKETDATA_LAYER" -- swingbot scripts bot.py admin_ui.py ':!swingbot/admin/version_history.json'
git grep -nE "peek_cached_batch_price|warm_batch_price_cache_background|prefetch_prices" -- swingbot scripts tests
for w in $(git worktree list --porcelain | sed -n 's/^worktree //p' | grep -E "v27[279]"); do
  echo "== $w"; git -C "$w" diff main...HEAD -- swingbot tests | grep -E "^\+.*(refresher_on|bars_kept|peek_cached_batch_price|warm_batch_price_cache_background|prefetch_prices|MARKETDATA_LAYER)"
done
```

Expected: V280-39's commit. The first grep hits the files named above, `swingbot/config.py` (the setting, V280-40) and
`time_admin_routes.py`. The second hits `data.py`, `time_admin_routes.py`, the test files above and v280's
`tests/admin_perf/production_mode.py`. On 2026-12-31 the loop printed only its headings.

- A product hit in a file not named here came with a merged neighbour: keep its `True` branch by the same rule and name
  it in the commit body. A caller of one of the three helpers: that helper stays, with its tests; say so in the commit.
- A `+` line from an unmerged worktree: change nothing there. Put the file and line into your report, so that the
  controller tells that plan's session.

- [ ] **Step 2: Run the proof before the edit**

```bash
python scripts/dev/testrun.py suite refresher
python scripts/dev/testrun.py suite admin-snapshots
python scripts/dev/testrun.py suite admin-perf
```

Expected: `0 failed`. The frozen admin goldens and the production-mode goldens are in the last two.

- [ ] **Step 3: Change the tests**

`tests/refresher/test_admin_refresh_contract.py`: `test_the_refresher_follows_the_shared_layer` and its `parametrize`
become

```python
def test_no_switch_turns_the_refresher_off():
    """v280: admin pages always read what the refresher stored; the way back is an image rollback."""
    assert not hasattr(ar, "refresher_on")
```

`tests/marketdata/test_fx_persisted.py`, after `test_the_money_wrapper_never_fetches`:

```python
def test_the_analytics_bodies_never_fetch(monkeypatch):
    """v280: a stored-view build reads the persisted codes and rates, whatever is missing."""
    from swingbot.core.analytics import page_bodies, risk_payload
    seen = []
    monkeypatch.setattr(fx_convert, "to_account_currency",
                        lambda rows, *, account=None, fetch=True: seen.append(fetch) or rows)
    page_bodies.to_account_currency([])
    risk_payload._money_metric([])
    assert seen == [False, False]
```

It passes before and after: it pins production's behaviour. `test_risk_weights_never_fetch_with_the_refresher_on` pins
the same for the heat weights and becomes `test_risk_weights_never_fetch`.

Delete, with nothing in their place:

| File | What goes |
|---|---|
| `tests/refresher/test_loop.py` | `test_kill_switch_idles_the_cycle_but_keeps_the_heartbeat`, `test_flipping_the_kill_switch_back_on_resumes_the_steps` |
| `tests/admin_snapshots/test_snapshot_schedule.py` | `test_refresher_off_skips_the_step` |
| `tests/admin_snapshots/test_prebuilt_poll.py` | `test_the_refresher_off_polls_nothing` |
| `tests/admin_snapshots/test_prebuilt_views.py` | `test_with_the_refresher_off_no_view_reads_bars` |
| `tests/admin_perf/test_prebuilt_etag.py` | `test_with_the_refresher_off_cancel_precision_is_todays_untagged_read`; the `bars_kept` line in `etag_on` |
| `tests/admin_perf/test_prebuilt_read.py` | the `bars_kept` line in `views_on` |
| `tests/scanning/test_ops_watch.py` | `test_the_tick_reads_nothing_with_the_refresher_off` |
| `tests/commands/test_ops_watch_off_loop.py` | the line `monkeypatch.setattr(ops_watch.admin_refresh, "refresher_on", lambda: True)` |
| `tests/marketdata/test_data.py` | the two `test_peek_cached_batch_price_…`, the two `test_warm_batch_price_cache_background_…`, `test_prefetch_prices_batches_once_and_warms_the_single_price_cache` |
| `tests/scanning/test_log_levels_v111.py` | `test_prefetch_batch_failure_is_a_warning` and the import `data as data_mod` |
| `tests/admin_market/test_page_loads_never_fetch.py` | the `FORBIDDEN` rows `("swingbot.core.marketdata.data", "prefetch_prices")` and `("swingbot.core.marketdata.data", "warm_batch_price_cache_background")` |
| `tests/admin_snapshots/golden_book.py` | the `NETWORK` row `("swingbot.core.marketdata.data", "prefetch_prices")` (a helper; no golden file changes) |

`tests/commands/test_trade_monitor_shared_quote.py`: the tuple becomes
`("get_current_price_batch", "get_quote_batch")`. These lists are patched with a raising `setattr`, so a row for a
deleted name breaks every test that uses it. `tests/admin_perf/production_mode.py` patches with `raising=False` and stays
as it is.

None of the deleted tests is in `tests/.audit-keep.toml` or
`docs/superpowers/results/2026-12-07-v268-protected-inventory.json` (checked 2026-12-31). Step 6 proves it again.

Run: `python scripts/dev/testrun.py file tests/refresher/test_admin_refresh_contract.py`
Expected: FAIL on `test_no_switch_turns_the_refresher_off`.

- [ ] **Step 4: Cut the branches**

`swingbot/core/analytics/page_bodies.py`; the `admin_refresh` import goes:

```python
def to_account_currency(rows: list[dict]) -> list[dict]:
    """Copies of `rows` in the account currency; never fetches."""
    return fx_convert.to_account_currency(rows, fetch=False)
```

In its module docstring `with` / `` `fetch=not admin_refresh.refresher_on()` (what api_v1 `money.py` passes) and`` becomes
``with`` / `` `fetch=False` (what api_v1 `money.py` passes) and``.

`risk_payload.py::_money_metric`: `converted = fx_convert.to_account_currency(ordered, fetch=False)`; the import goes.

`risk_read_model.py`; the import goes:

```python
def _quote_rate(ticker: str, account: str, on: date) -> float:
    try:
        quote = fx_convert.quote_code(ticker, fetch=False)
    except Exception as exc:
        raise _WeightError("missing_quote_currency") from exc
    if not quote:
        raise _WeightError("missing_quote_currency")
    try:
        rate = fx_convert.rate(quote, account, on, fetch=False)
    except Exception as exc:
        raise _WeightError("missing_fx") from exc
    if rate is None:
        raise _WeightError("missing_fx")
    return _positive(rate, "invalid_fx")
```

`prebuilt_views.py`: delete `bars_kept`; `admin_refresh` stays (view keys, presets). The end of `views()` becomes

```python
    routes = admin_snapshots.SNAPSHOT_ROUTES
    return sorted((s for s in out if s.route in routes), key=lambda s: s.cost_rank)
```

with the docstring `"""Every prebuilt view, cheapest first."""`. In the module docstring the paragraph that starts
``A view reading `bars` is listed only while the refresher runs`` goes, down to `Phase A serves instead).` and its blank
line.

`swingbot/refresher/loop.py::run_cycle`, the first `try`:

```python
    try:
        full = _last_full is None or (now - _last_full).total_seconds() >= report.cadence_s - 1.0
        ctx = _context(now, phase, report, full=full)
        if full:
            _last_full = now
        _run_steps(ctx)
    except Exception as exc:  # noqa: BLE001 - a cycle never kills the process
```

The `else` with its comment is gone; everything from the `except` on stays.

`swingbot/refresher/snapshot_job.py`: `snapshot_step` loses `if not admin_refresh.refresher_on():` and its `return`;
`poll_prebuilt` becomes

```python
def poll_prebuilt(now: datetime | None = None) -> list[str]:
    """One inner tick's check: submit each view whose inputs moved, one tick after its own
    fingerprint stops moving (an input moving every tick holds back only the views reading
    it). Returns the keys submitted."""
    global _prebuilt_seen
    _write_bars()
    current = _view_fingerprints(prebuilt_views.views(), fingerprints.read_all())
    _retry_stale(worker().drain_stale(), current)
    settled = {k: f for k, f in current.items() if _prebuilt_seen.get(k) == f}
    _prebuilt_seen = current
    return _submit_changed(settled, now or datetime.now(timezone.utc))
```

`_prebuilt_taken` is rebound in `_submit_changed` under its own `global`; `_prebuilt_retried` is only changed in place.
`admin_refresh` stays imported there.

`swingbot/commands/scanning/ops_watch.py::held_price_tick`; the `admin_refresh` import has no other use and goes:

```python
    if state != _REGULAR and not pre_open:
        return out
```

`swingbot/core/marketdata/shared/admin_refresh.py`: delete `refresher_on`. The `config` import **stays**: `_phase_value`
and `snapshot_mark_timeout_s` read the cadences from it.

`swingbot/core/marketdata/data.py`: delete `peek_cached_batch_price`, `warm_batch_price_cache_background` and
`prefetch_prices`. `threading`, `time`, `logging` and `swallowed` have other uses.

`scripts/dev/time_admin_routes.py`: delete the `NETWORK` row `("swingbot.core.marketdata.data", "prefetch_prices")`.
The script looks each name up, so a stale row stops it.

Docstrings that still describe two states:

- `fx.py`, module: `With` / `the refresher off, a missing row is computed by the same rule from the frame.` becomes
  `A caller` / ``with `refresh=True` gets a missing row computed by the same rule from the frame.``
- `fx.py::quote_currency_code`: ``v201: `fetch=False` (the refresher is on) never`` becomes ``v201: `fetch=False` (every
  admin and snapshot read) never``.
- `fx.py::fx_rate`: ``On a missing row, `refresh=True` (the refresher is off)`` / ``applies`` becomes ``On a missing row,
  `refresh=True` applies``, and `` `refresh=False` `` / `(the refresher is on) is None` becomes `` `refresh=False` is None``.
  Rewrap the paragraph.
- `fx_convert.py`, module: `(v201, the admin refresher is on)` becomes `(v201, every admin and snapshot read)`.

- [ ] **Step 5: Documentation**

`docker-compose.yml`, the comment on the `refresher` service. The last sentence goes, a comment only:

```yaml
    # FX pairs as the tier-5 ADMIN_REFRESH asker, and NOTIFYs `market`. The
    # admin pages only read what it stored; there is no switch back to
    # request-time fetching (docs/deploy/DEPLOY_HETZNER.md).
```

`docs/deploy/DEPLOY_HETZNER.md` § The refresher service (v201): the health line ends `` (`ok` / `stalled`). `` and the
whole `Kill switch:` bullet becomes

```markdown
- No kill switch since v280. The admin pages read only what the refresher
  stored: while it is down they keep the last stored values with their age, and
  the health line says `stalled`. For a fault in it run
  `docker compose restart refresher`; if that does not help, roll the image back
  ([Rolling back](#rolling-back)).
```

No guide chapter, skill or `docs/claude/` file names what goes here (checked 2026-12-31).

- [ ] **Step 6: Run the tests and the leftover check**

```bash
for s in refresher admin-snapshots admin-perf analytics analytics-metrics market-data; do python scripts/dev/testrun.py suite $s || break; done
for f in tests/scanning/test_ops_watch.py tests/scanning/test_log_levels_v111.py tests/commands/test_ops_watch_off_loop.py tests/commands/test_trade_monitor_shared_quote.py tests/admin/test_api_v1_risk.py tests/db/test_file_publishers.py tests/dev/test_audit_inventory.py; do python scripts/dev/testrun.py file $f || break; done
docker compose config --quiet
python scripts/dev/complexity_gate.py
git status --short
git grep -nE "refresher_on\(|\"refresher_on\"|bars_kept|peek_cached_batch_price|warm_batch_price_cache_background|prefetch_prices" -- swingbot scripts tests
git grep -n "MARKETDATA_LAYER" -- swingbot
```

Expected: `0 failed`; compose prints nothing; the gate passes (`--update` if a baseline entry shrank); no golden and no
parity test of v280 in `git status`. The first grep hits `test_admin_refresh_contract.py` and the two `prefetch_prices`
rows in `tests/admin_perf/production_mode.py`; the second only `swingbot/config.py`. A fixture named `refresher_on` may
still exist: V280-40 deals with it.

The writer applied Step 3 and Step 4 to a copy of the code of 2026-12-31 (without parts 1 to 10) and ran the refresher
suite, `test_ops_watch.py`, `test_ops_watch_off_loop.py`, `test_log_levels_v111.py`, `test_data.py`, `test_fx_persisted.py`
and `test_prebuilt_views.py`: `0 failed`. The database-backed admin suites were not part of that run.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/analytics/page_bodies.py swingbot/core/analytics/risk_payload.py swingbot/core/analytics/risk_read_model.py swingbot/core/analytics/prebuilt_views.py swingbot/refresher/loop.py swingbot/refresher/snapshot_job.py swingbot/commands/scanning/ops_watch.py swingbot/core/marketdata/shared/admin_refresh.py swingbot/core/marketdata/data.py swingbot/core/marketdata/fx.py swingbot/core/marketdata/fx_convert.py scripts/dev/time_admin_routes.py docker-compose.yml docs/deploy/DEPLOY_HETZNER.md tests/refresher tests/admin_snapshots tests/admin_perf/test_prebuilt_etag.py tests/admin_perf/test_prebuilt_read.py tests/admin_market/test_page_loads_never_fetch.py tests/commands/test_ops_watch_off_loop.py tests/commands/test_trade_monitor_shared_quote.py tests/scanning/test_ops_watch.py tests/scanning/test_log_levels_v111.py tests/marketdata/test_data.py tests/marketdata/test_fx_persisted.py
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the refresher always runs and analytics never fetch; three unused price warmers removed (V280-39b)"
```

(Add `scripts/dev/complexity_baseline.json` if `--update` changed it.)

### Task V280-40: Remove the `MARKETDATA_LAYER` setting

**Model:** sonnet — no product code reads it any more; the work is some 60 test files whose pins must go in the same commit.

**Files:**
- Modify: `swingbot/config.py` (the field, its `_MODE_VALUES` row, the help of `MARKETDATA_ASYNC`), `.env.example`
- Modify: `tests/conftest.py`, `tests/test_config_v171_keys.py`, `tests/test_config_v280_keys.py`, and every test file that still pins the key (Step 4 finds them)
- Modify: `scripts/dev/time_admin_routes.py`
- Modify: `docs/deploy/DEPLOY_HETZNER.md`, `docs/claude/known-traps.md`, `docs/claude/architecture.md`

**Interfaces:**
- Consumes (V280-39b): no code reads `config.MARKETDATA_LAYER`. Consumes (V280-22): `REMOVED` in
  `tests/test_config_v280_keys.py`. Consumes (V280-7): `tests/parity.py::pin_production` skips a switch that has left
  `FIELDS`. Consumes (V280-34): the autouse fixture `_marketdata_passthrough` keeps the suite off the shared store; it
  does not depend on the setting.
- Produces: the setting is gone. V280-41 releases it.

Why the pins cannot stay: `monkeypatch.setattr(config, "MARKETDATA_LAYER", …)` raises `AttributeError` once the module has
no such name. So the field and all pins go in one commit. A pin has no effect any more, whatever its value, so deleting
one cannot change what a test runs.

`AGENTS.md` is in the ledger row but names neither the key nor a mode of it (checked 2026-12-31). It is not edited.

- [ ] **Step 1: Check the start**

```bash
git log --oneline --grep="V280-39b)"
git grep -n "MARKETDATA_LAYER" -- swingbot scripts bot.py admin_ui.py ':!swingbot/admin/version_history.json'
git grep -n "MARKETDATA_LAYER" -- tests/admin_snapshots/test_file_producer_parity.py
git grep -n "DAILY_DELTA_FETCH" -- swingbot/config.py
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
```

Expected: the commit is listed. The second command hits four lines of `config.py` at most (the field, `_MODE_VALUES`, the
help of `MARKETDATA_ASYNC`) and `time_admin_routes.py`. Another reader: stop, `BLOCKED`. The three parity runs are green.

**The third command must print nothing.** `test_file_producer_parity.py::same_currency` asserted
`config.MARKETDATA_LAYER == "off"` after V280-27. That cannot be true once V280-35b has taken the pin out of
`golden_book.py`, and it raises once the setting is gone. A parity test is not edited here, so if the line is still there,
stop and return `BLOCKED` with it.

The fourth command tells whether V280-33b has run. Steps 5 and 6 have a line for either case.

- [ ] **Step 2: Change the key tests**

`tests/test_config_v280_keys.py`: the `"MARKETDATA_LAYER": "on",` row leaves `V280_DEFAULTS` and `"MARKETDATA_LAYER"` joins
`REMOVED`. `test_the_async_default_is_the_mode_that_runs` (renamed by V280-37) still pins both defaults; there is one now:

```python
def test_the_async_default_is_the_mode_that_runs(monkeypatch):
    field = _field("MARKETDATA_ASYNC")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", config._cast(field, field.default))
    assert async_mode.effective_mode() == "on"
```

V280-37 already took out `async_mode.reset_warned`, `async_mode.log` and the import `logging`; the text above is the final
form.

`tests/test_config_v171_keys.py`: delete the `"MARKETDATA_LAYER"` row of `V171_FIELDS` and
`test_layer_mode_is_off_count_on_and_a_typo_falls_back_to_off`.

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`
Expected: FAIL on `test_a_removed_switch_is_gone[MARKETDATA_LAYER]`.

- [ ] **Step 3: Write the pin remover**

A throwaway script outside the repository; it is not committed. It deletes a pin only when the pin is one whole line and
its block keeps another statement. Everything else it prints as `HAND`.

```bash
cat > /tmp/v280_drop_layer_pins.py <<'PY'
"""v280 V280-40: delete one-line pins of a removed setting under tests/; print what needs a hand."""
import ast
import pathlib
import sys

KEY = "MARKETDATA_LAYER"
KEEP = {"tests/parity.py", "tests/test_config_v280_keys.py", "tests/scanning/test_posting_parity.py",
        "tests/commands/test_stream_tape_parity.py", "tests/marketdata/test_fetch_parity.py",
        "tests/admin_perf/production_mode.py", "tests/admin_perf/test_production_mode_goldens.py"}
WRITE = "--write" in sys.argv


def is_pin(node):
    call = node.value if isinstance(node, ast.Expr) else None
    return (isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "setattr" and len(call.args) == 3
            and isinstance(call.args[1], ast.Constant) and call.args[1].value == KEY)


def is_docstring(node):
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)


def pin_lines(tree):
    """Line numbers of the pins that can go without leaving their block empty."""
    drop = set()
    for node in ast.walk(tree):
        for name in ("body", "orelse", "finalbody"):
            block = getattr(node, name, None)
            if not isinstance(block, list):
                continue
            pins = [s for s in block if is_pin(s)]
            if len(pins) < len([s for s in block if not is_docstring(s)]):
                drop |= {s.lineno for s in pins if s.lineno == s.end_lineno}
    return drop


def names(tree):
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def functions(tree):
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def now_unused(old, new):
    """Imports and arguments that only the deleted pins used."""
    gone = names(old) - names(new)
    out = [f"import {a.asname or a.name}" for n in ast.walk(new) if isinstance(n, (ast.Import, ast.ImportFrom))
           for a in n.names if (a.asname or a.name) in gone]
    before = {(f.name, ast.unparse(f.args)): names(f) for f in functions(old)}
    for f in functions(new):
        was = before.get((f.name, ast.unparse(f.args)), set())
        out += [f"argument {a.arg} of {f.name}" for a in f.args.args if a.arg in was - names(f)]
    return out


total = 0
for path in sorted(pathlib.Path("tests").rglob("*.py")):
    text = path.read_bytes().decode("utf-8")
    if KEY not in text or path.as_posix() in KEEP:
        continue
    lines, tree = text.splitlines(keepends=True), ast.parse(text)
    drop = pin_lines(tree)
    kept = "".join(line for i, line in enumerate(lines, 1) if i not in drop)
    total += len(drop)
    print(f"{path.as_posix()}: {len(drop)} pin(s)")
    for i, line in enumerate(lines, 1):
        if i in drop and lines[i - 2].lstrip().startswith("#"):
            print(f"    HAND {i - 1}, comment above a pin: {lines[i - 2].strip()}")
        elif KEY in line and i not in drop:
            print(f"    HAND {i}: {line.strip()}")
    for note in now_unused(tree, ast.parse(kept)):
        print(f"    HAND now unused: {note}")
    if WRITE and drop:
        path.write_bytes(kept.encode("utf-8"))
print(f"{total} pin(s)" + ("" if WRITE else ", dry run: --write deletes them"))
PY
python /tmp/v280_drop_layer_pins.py | tee /tmp/v280_layer_pins.txt
```

Line numbers in a `HAND` line are those **before** the deletion. The writer ran this script on a copy of the tests of
2026-12-31: 116 pins, every file still parsed. Parts 9 and 10 delete part of them first, so expect fewer.

- [ ] **Step 4: Delete the pins and do the hand edits**

```bash
python /tmp/v280_drop_layer_pins.py --write | tail -1
git diff -U0 -- tests ':!tests/test_config_v171_keys.py' ':!tests/test_config_v280_keys.py' | grep '^-' | grep -v '^---' | sed -E 's/^-[[:space:]]*//' | tr -d '\r' | sort | uniq -c | sort -rn
```

**The review of the mechanical part is this one list:** every line of it is a `…setattr(…, "MARKETDATA_LAYER", …)` call.
Read it before the hand edits, while nothing else is in the diff; the reviewer repeats it on the commit, where the hand
edits follow as the few other lines.

Then work through the `HAND` lines of `/tmp/v280_layer_pins.txt`. The forms known on 2026-12-31:

| Form | Where | What to do |
|---|---|---|
| a dict entry in a loop over settings | `tests/commands/test_trade_monitor_shared_quote.py::layer_on`, `tests/scanning/test_crawl_delta_path.py::market` | delete the entry `"MARKETDATA_LAYER": …, ` only |
| a tuple in a `for attr, value in (…)` loop | `tests/admin_snapshots/golden_book.py`, `tests/admin_snapshots/test_prebuilt_poll.py::env` | delete the tuple; a loop left with one tuple becomes one line, with none it goes |
| a parametrize list that names the key | `tests/commands/test_tape_feed_loop.py`, `tests/admin_snapshots/test_prebuilt_views.py`, `tests/refresher/test_loop.py` | the test tests the retired mode: V280-22, 36 or 39b deleted it; if not, delete it |
| the pin is the only statement of a fixture | `refresher_on` in `tests/admin_market/conftest.py` and any like it | delete the fixture, and its name from every signature, `usefixtures` and import that asks for it |
| the pin is the only statement of a loop or helper | a `mode` or `_mode` helper, `for layer in (…)` | the mode has no effect: delete the helper with its calls; a test that ran once per mode runs once |
| an argument or import that is now unused | listed as `now unused` | take it out of the signature or the import; a `parametrize` that only fed the argument goes too |
| a comment or docstring that explains the pin | `tests/admin/conftest.py`, `tests/admin_market/conftest.py::on_client`, `tests/db/test_file_publishers.py`, `tests/refresher/test_quote_cycle.py` | delete the comment; in a docstring only the clause that names the setting |
| `raising=False` pin | `tests/marketdata/test_async_mode.py::test_the_mode_depends_on_nothing_but_its_own_setting` | the script deletes the line; the test stays |

`tests/conftest.py`: the script deletes the pin in `_pin_dotenv_settings`. The docstring of
`_no_provider_settings_from_dotenv` becomes

```python
    """``config`` loads the checkout's ``.env`` at import, so a dev machine with
    real Alpaca keys would route every price/history test to a live path instead
    of its mock. Pin the shipped defaults for the whole session (session-scoped
    so module-scoped fixtures see them too); a test that wants another value
    sets it itself with ``monkeypatch.setattr``."""
```

Then:

```bash
git grep -n "MARKETDATA_LAYER" -- tests
python -m pytest -q -n 0 --collect-only tests 2>&1 | tail -3
```

Expected: only `tests/test_config_v280_keys.py` (`REMOVED`), `tests/parity.py` and the `GUARDS` tuples of
`test_stream_tape_parity.py`, `test_fetch_parity.py` and `production_mode.py`; collection ends without an error. Those
names are data, not reads: `pin_production` skips a switch that has left `FIELDS`, and `GUARDS` is read only when a golden
is recorded. A docstring of `production_mode.py` or `parity.py` that names the key stays with its file.

- [ ] **Step 5: Remove the setting**

`swingbot/config.py`:

- delete the whole `Field("MARKETDATA_LAYER", …)` call and the `_MODE_VALUES` line
  `"MARKETDATA_LAYER": ("off", "count", "on"),`. There is no `_MODE_FALLBACK` and no `_SEARCH_CLASSES` entry.
- the help of `MARKETDATA_ASYNC`: the sentence `'shadow' and 'on' need MARKETDATA_LAYER=on (the shared budget); otherwise
  they log an ERROR and run 'off'.` goes, so that the text before it is followed by `Rollback: …`. If V262-26b dropped
  `shadow` from this help, the sentence reads differently; it goes all the same.

`.env.example`: the v171 block starts with

```text
# --- v171 shared market-data layer (all hot-reloadable) ---
# One shared cache, cross-process single-flight and a money-first budget. Always on since v280.
```

in place of its comment lines about `off`, `count` and `on`, the `# Production: count since …` line, V280-8's
`# … default on since v280, like production.` line and `MARKETDATA_LAYER=on`. V280-33b not done yet: its key keeps two
lines directly below, which V280-33b then deletes together:

```text
# Daily bars: delta fetch and write-back. Production on since 2026-10-30; default on since v280.
DAILY_DELTA_FETCH=true
```

In the v262 block the sentence `shadow/on need MARKETDATA_LAYER=on.` goes.

`scripts/dev/time_admin_routes.py`: delete the line `config.MARKETDATA_LAYER = "on"`, and in the report text
``, `MARKETDATA_LAYER=on` `` goes, so that it reads `{revision}, network poisoned (no call recorded).`

- [ ] **Step 6: Documentation**

`docs/deploy/DEPLOY_HETZNER.md`:

- § Settings removed by v280, one row:

```markdown
| `MARKETDATA_LAYER` | `on` | V280-40 |
```

- § v171 market-data layer rollout: the key's row is history and stays; append `; switch removed in v280 (V280-40)` to
  its last cell. In "Rollback order" step (1), the flag, goes and the others move up, so that it starts
  `Rollback order: (1) the previous image per [Rolling back](#rolling-back);` / `(2) `scripts/ops/rollback_to.sh` with …`.
  V280-33b not done yet: step (1) stays and names `DAILY_DELTA_FETCH` as the one flag left.
- § v262 async market-data rollout: the sentence from `` `shadow` and `on` work only with `MARKETDATA_LAYER=on` `` to
  ``the bot logs an ERROR and runs `off`.`` goes.

`docs/claude/known-traps.md`:

- § Shared market-data layer: the bullet that starts ``**`count` mode is the D9 baseline**`` goes. Add at the end of the
  section:

```markdown
- **The layer has no off switch (v280).** Every provider call takes its token from the shared budget and every read goes through the shared cache; a database fault fails open. The way back is the previous image (`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280). Tests stay off the store through `tests/marketdata_passthrough.py` (autouse); the marker `real_marketdata_layer` opts out.
```

- § Async market-data path: the bullet ``**`shadow` and `on` need `MARKETDATA_LAYER=on`.**`` goes.
- V280-8's section "… fetch and posting switches default on, the test suite pins them off (v280)": take the key out of
  the list and lower the heading's number by one. One key left: the heading is
  `## MARKETDATA_ASYNC defaults on, the test suite pins it off (v280)` and the first sentence speaks of one key.

`docs/claude/architecture.md` § Shared market-data layer: the sentence that starts ``Flag: `MARKETDATA_LAYER` `` (or
``Flags: `MARKETDATA_LAYER` ``) becomes `No switch turns the layer off since v280.` V280-33b not done yet: add
`` `DAILY_DELTA_FETCH` off restores the old crawl. ``

The dated specs, plans and results that name the key stay as they are.

- [ ] **Step 7: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
for f in tests/test_config_v171_keys.py tests/test_config_v280_keys.py tests/infra/test_config_flags.py tests/infra/test_env_example_sync.py tests/dev/test_parity_helper.py tests/dev/test_audit_inventory.py tests/dev/test_agents_md_size.py tests/hooks/test_codex_mirror.py; do python scripts/dev/testrun.py file $f || break; done
git diff --name-only --diff-filter=AM -- tests | grep '/test_[^/]*\.py$' > /tmp/v280_changed_tests.txt
wc -l < /tmp/v280_changed_tests.txt
python -m pytest -q -n 0 $(cat /tmp/v280_changed_tests.txt) > /tmp/v280_changed_tests.log 2>&1; tail -5 /tmp/v280_changed_tests.log
for s in refresher admin-snapshots market-data; do python scripts/dev/testrun.py suite $s || break; done
python scripts/dev/complexity_gate.py
git status --short
git grep -n "MARKETDATA_LAYER" -- . ':!docs/superpowers' ':!swingbot/admin/version_history.json'
```

The changed files run in one process because several share the test database; give the command ten minutes or run it in
the background.

Expected: `0 failed`, no `AttributeError: … has no attribute 'MARKETDATA_LAYER'`; the gate passes; `git status` lists no
golden and none of the seven files in the script's `KEEP` but `test_config_v280_keys.py`; `AGENTS.md` is not listed. The
last grep hits the v171 history row and the v280 row of `DEPLOY_HETZNER.md`, `tests/test_config_v280_keys.py`,
`tests/parity.py`, and the parity files' `GUARDS` and docstrings.

- [ ] **Step 8: Commit**

```bash
git add swingbot/config.py .env.example scripts/dev/time_admin_routes.py docs/deploy/DEPLOY_HETZNER.md docs/claude/known-traps.md docs/claude/architecture.md
git add -u tests
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the shared market-data layer is always on; MARKETDATA_LAYER removed with its test pins (V280-40)"
rm -f /tmp/v280_drop_layer_pins.py /tmp/v280_layer_pins.txt /tmp/v280_changed_tests.txt /tmp/v280_changed_tests.log
```

`git add -u tests` takes every changed test file. Before the commit, `git status --short` must show no file of another
session under `tests/`: in the task's own worktree there is none.

# Phase 24 — Release B

### Task V280-41: Release B: ship Group 2

**Model:** sonnet — a fixed checklist; the decisions in it (go-ahead, rollback, the date of the clean-up) belong to the partner.

**Files:**
- Modify: `VERSION.json`, `swingbot/admin/version_history.json`, `docs/deploy/DEPLOY_HETZNER.md` (§ Settings removed by v280), `docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md` (`## Handoff`)

**Interfaces:**
- Consumes: every Group 2 task (V280-31..V280-40) merged to `main` or listed under `### Skipped removals`; V280-1's
  read-back table; the index paragraph `**Release A (V280-30):**`; every parity file of parts 2 and 3.
- Produces: bot version `<B>`, its deploy time and the rollback commit in the index `## Handoff`; the dated follow-up for
  the `.env` clean-up.

The controller runs this task itself: it asks the partner and it touches production. Code only, **no `.env` edit**.
`<…>` marks a value the task reads while it runs; none is known when this plan is written.

- [ ] **Step 1: Group 2 is complete, and the skipped removals had their second chance**

```bash
date -u +%F
grep -n "Release A (V280-30)" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
sed -n '/^### Skipped removals/,/^## /p' docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log --format="%h %cs %s" --grep="(V280-" main
```

The release A line must hold its session read-back, not `pending`. Then for each line under `### Skipped removals`,
Group 1 lines included:

- **Its earliest date has passed:** run the gate of that task again. Open: do the task now, by its own text, and delete
  the line in the same commit. Closed again: correct the date in the line.
- **Its date is still ahead:** the removal is carried over. Append to the line
  `; carried over release B, ships in a release of its own`.

V280-33b (`DAILY_DELTA_FETCH`) is the likely case: its gate waits for V262-26b's deploy plus 14 days and no other task
waits for it. A carried-over removal does not block this release. When its date comes, its task runs and Steps 2 to 9 of
this task are repeated for it alone. The plan stays in `plans/` until then.

Every id V280-31..V280-40, with its `b` tasks, has a commit or a skipped line. An id with neither blocks the release. If
the work sits in a worktree, merge it now (`worktree-lifecycle`) and not earlier: once it is on `main`, any session's push
deploys it. Do not push. Commit the changed lines:

```bash
git add docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): skipped removals retried or carried over before release B (V280-41)"
```

- [ ] **Step 2: Leftover sweep over all removed keys of both groups**

```bash
for k in DD_THROTTLE_ENABLED EXTENDED_HOURS_EXIT_CHECK SCALE_OUT_ENABLED INTRADAY_MANAGER_V2 INTRADAY_RTH_ONLY ALPACA_ENABLED TAPE_SHARED_ENABLED PLAN_REBUILD_ENABLED ANALYSIS_CACHE ADMIN_STORE_SNAPSHOT ADMIN_PREBUILT_VIEWS ADMIN_REFRESHER PLAN_ENGINE_V2 STREAM_MONITOR ALERT_EARLY_POST DAILY_DELTA_FETCH MARKETDATA_LAYER TAPE_STALE_FALLBACK_S; do
  echo "== $k"; git grep -nw "$k" -- . ':!docs/superpowers' ':!swingbot/admin/version_history.json'
done
grep -nE '^\| `[A-Z0-9_]+` \| .* \| V280-' docs/deploy/DEPLOY_HETZNER.md
```

Leave out the keys still under `### Skipped removals`. Allowed hits: the rows of § Settings removed by v280 and dated
history in `DEPLOY_HETZNER.md`, tests that assert the absence, `tests/parity.py`, the `GUARDS` tuples, and the hits a
removal task's own closing step names. Anything else is a leftover: fix it in a commit of its own with that task's id and
run the test file it belongs to. The last command lists the table: one row per removed key, eighteen without a skipped
one. A missing row is added now, in that task's wording.

- [ ] **Step 3: Guide, parity net, complexity**

The base is release A's commit, `<sha>` in the index paragraph `**Release A (V280-30):**`:

```bash
python scripts/dev/guide_sources.py <sha>..HEAD
```

For each chapter it names: read it against the diff. Text that is no longer true is corrected, with `reviewed_for:` at
the `bot` value in `VERSION.json`, in its own commit. Nothing to correct: the index paragraph of Step 8 says `guide: no
reader-visible change`.

`/replicate-prod-db` once per session, then one file at a time:

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_no_plan_fallback.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, `0 xfailed`, no skip for an unreachable database, and the gate passes. CI skips the database tests,
so this run is their only one. Then prove that no golden changed:

```bash
for f in tests/scanning/golden/plan_engine_parity.json tests/scanning/golden/posting_parity.json tests/planning/golden/manager_session.json tests/commands/golden/stream_tape_parity.json tests/marketdata/golden/fetch_parity.json tests/admin_perf/golden_prod; do
  echo "== $f"; git log --format="%h %cs %s" -- "$f"
done
git log --format="%h %cs %s" --grep="(V280-" -- tests/admin_perf/golden tests/admin_snapshots/golden
```

Expected: only commits of V280-9..V280-14 (with their `b` tasks) in the loop, or a re-recording for another plan that the
index notes under call 7; nothing from the last command, because the frozen admin goldens are not v280's to change.
Anything else is a finding: stop and show it to the partner. No full suite here; CI runs it after the push.

- [ ] **Step 4: Bump the bot patch**

`VERSION.json` is the only source for the number; read it now, never from this plan. Raise `bot` by one patch, set
`bot_updated` to the output of `date -u "+%Y-%m-%d %H-%M-%S"`, leave `ui` alone. Then:

```bash
git diff origin/main --stat -- VERSION.json
git add VERSION.json
git -c user.email=caominhgiahuy@gmail.com commit -m "release(bot): <B> -- stream, early post and shared market data are always on; admin pages never fetch (V280-41)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git -c user.email=caominhgiahuy@gmail.com commit -m "chore(version): regenerate version_history.json for bot <B> (V280-41)"
```

Name in the first message only what was removed. The script reads git history, so it runs after the first commit. If other
work on `main` already raised the number since the last deploy, still bump: one version, one content.

- [ ] **Step 5: What would be deployed, and what is the way back**

Read-only on the VM:

```bash
bash scripts/ops/ssh-hetzner.sh "cat /opt/swing-bot/backups/deploy_hold.json 2>/dev/null || echo 'no deploy hold'"
bash scripts/ops/ssh-hetzner.sh "tail -3 /opt/swing-bot/backups/deploys.jsonl"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -oE '^(INTRADAY_MANAGER_V2|INTRADAY_RTH_ONLY|ALPACA_ENABLED|TAPE_SHARED_ENABLED|PLAN_REBUILD_ENABLED|ANALYSIS_CACHE|ADMIN_STORE_SNAPSHOT|ADMIN_PREBUILT_VIEWS|ADMIN_REFRESHER|PLAN_ENGINE_V2|STREAM_MONITOR|ALERT_EARLY_POST|DAILY_DELTA_FETCH|MARKETDATA_LAYER|TAPE_STALE_FALLBACK_S)=' .env"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -" <<'PY'
import swingbot.config as c
for k in "STREAM_MONITOR ALERT_EARLY_POST DAILY_DELTA_FETCH MARKETDATA_LAYER MARKETDATA_ASYNC".split():
    print(k, getattr(c, k, "(removed)"))
PY
git fetch origin && git log --oneline origin/main..main
```

The last line of `deploys.jsonl` is the way back: note its `git_sha` and `bot_image`. A deploy hold: stop, a rollback is
in force; tell the partner. The `grep` prints key names only, never values. The five values must still be `on` or `True`:
a switch someone turned off since its gate means the release would turn it on again. Stop then and tell the partner.

A key missing in `.env` matters only for a rollback to an image from before v280. Release A's image already has the new
defaults for Group 2's switches. `TAPE_STALE_FALLBACK_S` may never have been set; its old default is right then.
Name a missing key in the question; do not add it. The last command lists what the push carries; commits that are not
v280's go into the question of Step 6 by name.

- [ ] **Step 6: Ask the partner, then push**

A push to `main` deploys by itself, so the question comes **before** the push. Use `AskUserQuestion`, one question:

- Question: "Release B of v280 (bot `<B>`) is ready: `<n>` more switches removed (`<keys>`), carried over: `<keys or
  none>`. Parity tests are green. Deploy it now? The way back is a rollback to `<git_sha>`, not a switch."
- Options: "Deploy after the US close (Recommended)", "Deploy now", "Do not deploy yet".
- In the descriptions: a deploy restarts all three containers; from this release on neither the shared data layer nor the
  live stream can be turned off by a setting; the first full session after it is read back in Step 9; the commits from
  Step 5 that are not v280's.

No answer or "not yet": stop here. The commits stay local, and `## Handoff` gets one line that says so. "After the US
close" means after 21:00 UTC in winter, 20:00 UTC in summer. On the go-ahead:

```bash
git push origin main
gh run list --branch main --limit 1 --json databaseId,status,conclusion
gh run watch <id> --exit-status
```

Run the watch in the background. A red **test** job: `gh run view <id> --log-failed`, fix the named test or code alone,
commit, push again, watch again; nothing was deployed. A red **deploy** or health job: stop, change nothing on the VM,
tell the partner what the job printed.

- [ ] **Step 7: Verify on the VM**

```bash
bash scripts/ops/ssh-hetzner.sh "tail -1 /opt/swing-bot/backups/deploys.jsonl"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps && cat VERSION.json"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python scripts/dev/smoke_spa.py --from-config"
bash scripts/ops/ssh-hetzner.sh "grep -i 'slash' /opt/swing-bot/logs/*.log | tail -5"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 15m bot admin refresher 2>&1 | grep -E 'ERROR|Traceback|AttributeError' | tail -20"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT key, session, beat_at, cadence_s, cycle_ms, last_error FROM refresher_heartbeat\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -" <<'PY'
import swingbot.config as c
from swingbot.core.marketdata import async_mode
GONE = """DD_THROTTLE_ENABLED EXTENDED_HOURS_EXIT_CHECK SCALE_OUT_ENABLED INTRADAY_MANAGER_V2 INTRADAY_RTH_ONLY
ALPACA_ENABLED TAPE_SHARED_ENABLED PLAN_REBUILD_ENABLED ANALYSIS_CACHE ADMIN_STORE_SNAPSHOT
ADMIN_PREBUILT_VIEWS ADMIN_REFRESHER PLAN_ENGINE_V2 STREAM_MONITOR ALERT_EARLY_POST DAILY_DELTA_FETCH
MARKETDATA_LAYER TAPE_STALE_FALLBACK_S""".split()
print("still there:", [k for k in GONE if hasattr(c, k)])
print("async mode:", async_mode.effective_mode(), "| role:", c.PROCESS_ROLE)
PY
```

Expected: the new deploy line carries the pushed commit; bot, admin and refresher are up and healthy; `VERSION.json`
shows `<B>`; the smoke test passes; no failed slash-command sync (remedy: `DEPLOY_HETZNER.md` § After every deploy or
rollback); no new error; the refresher's `beat_at` is newer than two cadences and `last_error` is empty; "still there"
lists exactly the carried-over keys; `async mode: on | role: bot`. An `AttributeError` that names a removed key is a
reader the sweep missed: go to "If something is wrong" below.

- [ ] **Step 8: Record the deploy**

`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280, directly under the paragraph that starts
`**First v280 image:**`:

```markdown
**Second v280 image:** bot `<B>`, commit `<sha>`, deployed `<YYYY-MM-DD HH:MM>` UTC. It removes the switches of
V280-31 to V280-40. A rollback to the first v280 image needs no key: its defaults are production's values.
```

The index's `## Handoff`, a new paragraph:

```markdown
**Release B (V280-41):** bot `<B>`, commit `<sha>`, deployed `<YYYY-MM-DD HH:MM>` UTC, partner go-ahead `<date>`. Way
back: `/rollback` to `<git_sha of Step 5>`. Removed: `<keys>`. Carried over: `<keys with their earliest date, or none>`.
<guide: no reader-visible change | chapters <n> updated>. First full session read-back: pending, session <YYYY-MM-DD>.
```

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): release B deployed -- version, time and way back (V280-41)"
```

A push of this commit deploys the same code once more. Keep it for the push that carries Step 9's result, which also
needs the partner's go-ahead.

- [ ] **Step 9: Read back the first full session**

After the US close of the first full NYSE session that ran on `<B>`; `<D>` is that session's date, `<P>` the session
before the deploy. Read-only, through `prod-inspector` or directly:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --date <D>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --date <P>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT (created_at AT TIME ZONE 'America/New_York')::date AS day, count(*) AS plans FROM plans WHERE created_at > now() - interval '10 days' GROUP BY 1 ORDER BY 1\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT (opened_at AT TIME ZONE 'America/New_York')::date AS day, count(*) AS trades, count(*) FILTER (WHERE doc->>'plan_id' IS NULL) AS without_plan FROM trades WHERE opened_at > now() - interval '10 days' GROUP BY 1 ORDER BY 1\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT key, updated_at, doc FROM bot_heartbeat\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT (hour AT TIME ZONE 'America/New_York')::date AS day, provider, outcome, sum(n) AS calls FROM market_fetch_counts WHERE hour > now() - interval '5 days' GROUP BY 1, 2, 3 ORDER BY 1, 2, 3\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 24h bot 2>&1 | grep -cE 'plan manager tick failed|stream failed'"
```

| Check | Good |
|---|---|
| Scans | about as many as on `<P>`; `duration_p50_s` within a quarter of it |
| Plans and trades | both present, or none on a day whose funnel shows only gate rejections; `without_plan` not above the earlier days |
| Manager | the heartbeat's monitor entry is current; no failed tick |
| Latency | `signal_to_post` like `<P>` (alerts still post as each ticker is analysed); `touch_to_detect` has samples if a level was touched |
| Provider calls | per provider and outcome the same order of size as on `<P>`; no outcome that `<P>` did not have |
| Top errors | no type or logger that `<P>` did not have |
| Admin | Dashboard, Watchlist, Trades and Risk show prices with their age; the `refresher` health line says `ok` |

A stream reconnect logs a failure now and then; compare the count with a day before the deploy, not with zero. One day's
counts vary with the market; they show that a path still works. Equality is what the parity tests prove. The admin row is
looked at with Playwright, logged in with `.env`'s values, which are never printed.

Replace `First full session read-back: pending, …` in the index by one sentence with the numbers of both days, then:

```bash
git add docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): release B first full session read back (V280-41)"
```

**If something is wrong** in Step 7 or 9: no removed switch can be turned back on. Tell the partner what broke and
propose, with `AskUserQuestion`, either the rollback (`/rollback`, `scripts/ops/rollback_code.sh`, to the commit of Step
5) or a fix on `main` with a new patch version. Run neither without the answer. A hand edit on the VM is mirrored back
with `mirror-prod`.

- [ ] **Step 10: Put the `.env` clean-up to the partner as a dated follow-up**

The removed keys stay in the VM's `.env` until no image from before v280 is a rollback target. Read how far that is:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && bash scripts/ops/rollback_code.sh --candidates"
```

Then one `AskUserQuestion`:

- Question: "v280 leaves up to 18 dead keys in the server's `.env`. They are harmless and an image from before v280 needs
  them. `<n>` such images are still rollback targets. When shall the clean-up come up again?"
- Options: "30 days after release B, `<date>` (Recommended)", "90 days after release B, `<date>`", "Never, leave them".

Write the answer into the index's `## Handoff`:

```markdown
**Later `.env` clean-up (follow-up, no task):** the partner chose `<date | never>` on `<today>`. Before it: `--candidates`
lists no image from before bot `<A>`, and the partner agrees that older `stable-*` images are no rollback targets. It
needs a tested `--unset KEY` option in `scripts/ops/env_set.py` first and runs through `mirror-prod`, never `sed -i`. Keys:
`DD_THROTTLE_ENABLED`, `EXTENDED_HOURS_EXIT_CHECK`, `SCALE_OUT_ENABLED`, `INTRADAY_MANAGER_V2`, `INTRADAY_RTH_ONLY`,
`ALPACA_ENABLED`, `TAPE_SHARED_ENABLED`, `PLAN_REBUILD_ENABLED`, `ANALYSIS_CACHE`, `ADMIN_STORE_SNAPSHOT`,
`ADMIN_PREBUILT_VIEWS`, `ADMIN_REFRESHER`, `PLAN_ENGINE_V2`, `STREAM_MONITOR`, `ALERT_EARLY_POST`, `DAILY_DELTA_FETCH`,
`MARKETDATA_LAYER`, `TAPE_STALE_FALLBACK_S`. A key whose removal is carried over is still live: leave it out.
```

Add the chosen date as one line under § Settings removed by v280 in `DEPLOY_HETZNER.md`, below `**Later clean-up, …**`:
`Next look: <date>, chosen by the partner on <today>.` The plan moves to `implemented/` one day; the runbook stays.

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): the .env clean-up has a date and its key list (V280-41)"
```

Nothing carried over: the plan is done and `/close-out` runs next. Something carried over: `/close-out` waits for that
removal's own release.

