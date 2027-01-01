# v280 — Feature-switch cleanup — Part 6: removals — analysis cache and the admin switches

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: four switches go, one per task and one per commit. V280-24 removes `ANALYSIS_CACHE`, V280-25
`ADMIN_STORE_SNAPSHOT`, V280-26 `ADMIN_PREBUILT_VIEWS` and V280-27 `ADMIN_REFRESHER`. Production runs the kept branch of
all four today, so nothing a user sees changes. What goes is the "turn it off in `.env`" way back: from here a fault in
one of these is rolled back with the image (`docs/deploy/DEPLOY_HETZNER.md` § Rolling back).

Order: one at a time, in id order; all four edit `swingbot/config.py`, `.env.example` and `DEPLOY_HETZNER.md`. A skipped
task never blocks the next one; where a later task's text assumes an earlier one, it says what to do instead.

Rules for every task here:

- **Step 1 is the eligibility gate** (index § Eligibility gate). Closed gate: no edit. Add one line under the index's
  `### Skipped removals`, commit only that line, and go to the next task:

  ```markdown
  - `<KEY>` (V280-<n>): check <1|2|3> failed -- <what was found>; earliest <YYYY-MM-DD>.
  ```

- **The parity tests and their goldens run unedited.** They are green before the first edit and green after the last
  one. A red parity test after the edit means the code is wrong. `git status --short` shows no golden and no
  `test_*parity*.py`. The frozen admin goldens are never regenerated.
- **Code is quoted as of 2026-12-29.** v281 and parts 1 to 5 land first, so find every anchor by its text. When a quoted
  line differs only by one of their edits, keep their text and take out the switch.
- **Every pin goes with its key.** `monkeypatch.setattr(config, "<KEY>", …)` on a name that no longer exists raises, so
  a forgotten pin is a red test. Pins written with `raising=False` do not raise: the grep in the task finds them.
  A test that loses its last use of `config` or `monkeypatch` loses the import or the parameter too.
- **Production's `.env` keeps the key.** No task edits it and no task needs a production step. The loader ignores a key
  that is not in the schema, so the leftover line is harmless there (part 1, V280-2). It stays until no pre-v280 image
  is a rollback target. The later clean-up is in the index's `## Production changes`, waits for the partner's
  go-ahead, and is never run from here.
- **`tests/parity.py` keeps its row** for a removed switch: `pin_production` skips it, and the row is what lets an
  unedited harness still pass the name. The closing grep therefore also hits `tests/parity.py` and the `GUARDS`
  tuples of the parity tests. Those hits are expected; any hit under `swingbot/`, `scripts/` or `frontend/` is not.
- **`tests/test_config_v280_keys.py::REMOVED`** gets each key. V280-22 made the tuple; if V280-22 and V280-23 were both
  skipped, the task adds it, with its test:

  ```python
  #: Switches v280 removed. A removal task moves its key here (from V280_DEFAULTS, if it had a row there).
  REMOVED = ("<KEY>",)


  @pytest.mark.parametrize("key", REMOVED)
  def test_a_removed_switch_is_gone(key):
      assert key not in {f.key for f in config.FIELDS}
      assert not hasattr(config, key)
  ```

- **Database.** Files under `tests/scanning/`, `tests/analysis_cache/`, `tests/refresher/` and `tests/admin*/` use the
  shared `swing-db` container. Run `/replicate-prod-db` once per session first and run these files one at a time per
  checkout. Never create a container, never print a database URL.

# Phase 13 — The analysis cache

### Task V280-24: Remove `ANALYSIS_CACHE`

**Model:** sonnet — one branch goes, but the scan lanes, the telemetry row and a runbook all read the mode.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/core/scanning/structure.py`, `swingbot/core/scanning/scan_run.py`, `swingbot/core/scanning/short_run.py`
- Modify: `tests/conftest.py`, `tests/analysis_cache/test_analysis_cache_telemetry.py`, `tests/analysis_cache/test_analysis_cache_wiring.py`, `tests/analysis_cache/test_structure_cache.py`, `tests/test_config_v280_keys.py`
- Delete: `scripts/perf/analysis_cache_soak_report.py`, `tests/scripts/test_analysis_cache_soak_report.py`
- Modify: `docs/claude/known-traps.md`, `docs/deploy/DEPLOY_HETZNER.md`, `AGENTS.md`

**Interfaces:**
- Consumes (V280-18): the suite-wide `"on"` pin and the autouse fixture `_fresh_structure_cache`. The pin goes here, the
  fixture stays. Consumes (V280-13): `tests/marketdata/test_fetch_parity.py`, whose helper accepts
  `scan_run._start_analysis_cache()` returning either `cache` or `(mode, cache)`, so that name must stay.
- Produces: `structure.live_cache() -> StructureCache`; `scan_run._start_analysis_cache() -> StructureCache`;
  `_AnalysisCtx(cache, scan_now)`; `_cache_summary(cache) -> str`; `_cache_telemetry(cache) -> dict` with
  `"cache_mode": "on"`. `ticker_prefixes(..., cache=None)` keeps its default: replay and the outlook pass no cache.

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-11-23-v245-exact-analysis-cache_0-index.md
grep -n "ANALYSIS_CACHE" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
for f in analysis_cache_mode cache_for_mode; do echo "== $f"; git log -s --since="21 days ago" --format="%h %cs %s" -L ":def $f(:swingbot/core/scanning/structure.py"; done
for f in _analysis_cache _start_analysis_cache; do echo "== $f"; git log -s --since="21 days ago" --format="%h %cs %s" -L ":def $f(:swingbot/core/scanning/scan_run.py"; done
```

Open when: the plan file is listed; the read-back row says `on`, no rollback in 14 days, and the read-back is at most
3 days old (otherwise repeat V280-1's read-only read-back first); and the newest commit that is not v280's was deployed
at least 14 days ago. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-29 the newest was `9939d8fcf` (12-08, `cache_for_mode`, bot 2.21.1).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
```

Expected: `0 failed` each time. Red: stop, the golden and `main` already disagree.

- [ ] **Step 3: Change the tests**

`tests/test_config_v280_keys.py`: delete the key's row in `V280_DEFAULTS` and add `"ANALYSIS_CACHE"` to `REMOVED`.

`tests/conftest.py`, in `_pin_dotenv_settings`: delete V280-18's comment line `# Scans use the prefix cache as in
production; …` and the `monkeypatch.setattr(config, "ANALYSIS_CACHE", "on")` below it. `_fresh_structure_cache` stays.

`tests/analysis_cache/test_analysis_cache_telemetry.py`: delete `COUNTERS`, `test_cache_telemetry_without_a_cache`,
`test_start_without_a_cache`, `test_scan_rows_without_a_cache`, and the pin in
`test_scan_rows_carry_the_cache_fields_cold_then_warm`. Four tests become

```python
def test_cache_telemetry_with_a_cache(monkeypatch):
    monkeypatch.setattr(structure, "rss_mb", lambda: 321.5)
    assert scan_run._cache_telemetry(_warm(StructureCache(5))) == {
        "cache_mode": "on", "cache_hits": 1, "cache_misses": 1, "cache_evictions": 0,
        "cache_entries": 1, "rss_mb": 321.5}


def test_start_resets_the_counters_and_the_build_timer(monkeypatch):
    cache = _warm(StructureCache(5))
    cache.prefix_build_s = 1.5
    monkeypatch.setattr(structure, "live_cache", lambda: cache)
    assert scan_run._start_analysis_cache() is cache
    assert cache.stats() == {"cache_hits": 0, "cache_misses": 0, "cache_evictions": 0, "cache_entries": 1}
    assert cache.prefix_build_s == 0.0


def test_analysis_prefix_seconds():
    cache = StructureCache(5)
    cache.prefix_build_s = 0.12345
    assert scan_run._analysis_prefix_s(cache) == 0.123


def test_cache_summary_text():
    assert scan_run._cache_summary(_warm(StructureCache(5))) == "analysis cache on: 1 hit(s), 1 miss(es)"
```

`tests/analysis_cache/test_analysis_cache_wiring.py`: `test_analysis_cache_follows_the_mode` is replaced by the first
test below, and two tests lose their `mode` parameter:

```python
def test_every_scan_starts_on_the_live_cache(monkeypatch):
    fresh = StructureCache(5)
    monkeypatch.setattr(structure, "STRUCTURE_CACHE", fresh)
    assert scan_run._start_analysis_cache() is fresh


def test_scan_ticker_passes_the_cache_and_the_scan_clock(monkeypatch):
    seen = []
    monkeypatch.setattr(analyze, "_scan_one", lambda t, df, **kw: seen.append(kw) or {"items": []})
    cache = StructureCache(4)
    ctx = scan_run._AnalysisCtx(cache, GOLDEN_NOW)
    out = scan_run._scan_ticker("T", object(), {"progress": "P"}, ctx)
    assert out["items"] == [] and set(out) == {"items", "analysed_at"}
    (kwargs,) = seen
    assert kwargs["structure"] is cache and kwargs["now"] is GOLDEN_NOW and kwargs["progress"] == "P"
    assert "io" not in kwargs
```

```python
def test_base_lane_passes_the_cache_and_one_now(data_dir, monkeypatch):
    fresh = StructureCache(10)
    monkeypatch.setattr(structure, "STRUCTURE_CACHE", fresh)
    seen = []
    real = analyze._scan_one

    def spy(*args, **kwargs):
        seen.append((kwargs.get("structure"), kwargs.get("now")))
        return real(*args, **kwargs)

    monkeypatch.setattr(analyze, "_scan_one", spy)
    _scan_with_funnel("bullish")
    assert seen
    assert all(s is fresh for s, _ in seen)
    assert len({n for _, n in seen}) == 1 and seen[0][1].tzinfo is not None
```

In the same file:

- `test_a_scan_fills_the_live_cache_and_every_test_starts_cold` (V280-18): delete the
  `assert config.ANALYSIS_CACHE == "on"` line; the docstring starts
  `"""tests/conftest.py: `_fresh_structure_cache` empties the process-wide cache,` and goes on
  `so the second run is as cold as the first."""`.
- `test_short_lane_context_takes_the_scan_cache`: its first `setattr` becomes
  `monkeypatch.setattr(structure, "live_cache", lambda: cache)`.

`tests/analysis_cache/test_structure_cache.py`:

```python
def test_live_cache_is_the_process_cache_synced_to_the_config(fresh):
    assert structure.live_cache() is fresh
    assert fresh.max_entries == config.STRUCTURE_CACHE_MAX


def test_config_fields_parse_and_fall_back():
    fields = {f.attr: f for f in config.FIELDS}
    assert isinstance(config._cast(fields["STRUCTURE_CACHE_MAX"], "250"), int)
    assert fields["STRUCTURE_CACHE_MAX"].hot_reloadable
```

The first replaces `test_cache_for_mode`. In `test_a_moved_settings_generation_clears_on_the_next_scan` and
`test_a_new_cap_resizes_on_the_next_scan`, every `structure.cache_for_mode("on")` becomes `structure.live_cache()`.
The last line of `test_the_shadow_scaffolding_is_gone` becomes

```python
    assert list(scan_run._AnalysisCtx.__dataclass_fields__) == ["cache", "scan_now"]
```

None of the changed or deleted tests is in `tests/.audit-keep.toml` or the protected inventory (checked 2026-12-29), so
no row goes. Then:

Run: `git grep -n "ANALYSIS_CACHE\|cache_for_mode\|analysis_cache_mode" -- tests`
Expected: `tests/test_config_v280_keys.py` (`REMOVED`), `tests/parity.py`, `tests/scripts/test_analysis_cache_soak_report.py`
if it names the mode, and the `GUARDS` tuples, plus part 1's `parity` helper test. No `setattr`.

Run: `python scripts/dev/testrun.py file tests/analysis_cache/test_structure_cache.py`
Expected: FAIL, `structure` has no `live_cache`.

- [ ] **Step 4: Remove the switch from the code**

`swingbot/core/scanning/structure.py`: in the module docstring ``` ``cache_for_mode`` ``` becomes ``` ``live_cache`` ```.
`analysis_cache_mode` and `cache_for_mode` are replaced by

```python
def live_cache() -> StructureCache:
    """The process-wide cache every live scan uses, synced to the current
    config. Called once per scan and lane, never per ticker."""
    STRUCTURE_CACHE.sync_config(store_generation.generation("settings"),
                                getattr(config, "STRUCTURE_CACHE_MAX", DEFAULT_MAX_ENTRIES))
    return STRUCTURE_CACHE
```

`swingbot/core/scanning/scan_run.py`: delete `_analysis_cache` and `_CACHE_COUNTERS`; from `_start_analysis_cache` to
`_AnalysisCtx` the block becomes

```python
def _start_analysis_cache() -> "analysis_structure.StructureCache":
    """The live prefix cache at the start of the base lane's analysis phase:
    counters and the build timer restart at zero, so the telemetry row reports
    this scan only (v245 V245-12). The SHORT lane takes the same cache without
    the reset."""
    cache = analysis_structure.live_cache()
    cache.reset_counters()
    return cache


def _analysis_prefix_s(cache) -> float:
    """Seconds the analysis phase spent building cache entries."""
    return round(cache.prefix_build_s, 3)


def _cache_summary(cache) -> str:
    """The analysis-cache clause of the INFO "Scan pass:" line."""
    counts = cache.stats()
    return f"analysis cache on: {counts['cache_hits']} hit(s), {counts['cache_misses']} miss(es)"


def _cache_telemetry(cache) -> dict:
    """scan_telemetry fields (v245 V245-12): the counters since the scan start
    and the bot's resident memory now. ``cache_mode`` is always ``on`` since
    v280; it stays because older rows carry ``off`` and ``shadow``."""
    return {"cache_mode": "on", **cache.stats(), "rss_mb": analysis_structure.rss_mb()}


@dataclass
class _AnalysisCtx:
    """What every ticker of one base-lane scan shares (v245): the prefix cache
    and one clock."""
    cache: object
    scan_now: datetime
```

and in `_sync_run_scan`:

```python
    analysis_cache = _start_analysis_cache()
    analysis_ctx = _AnalysisCtx(analysis_cache, datetime.now(timezone.utc))  # one clock per scan (v245)
```

with the `log.debug("analysis cache: %s", cache_mode)` line deleted, `_cache_summary(cache_mode, analysis_cache)` →
`_cache_summary(analysis_cache)` and `**_cache_telemetry(cache_mode, analysis_cache)` → `**_cache_telemetry(analysis_cache)`.

`swingbot/core/scanning/short_run.py`: the last line of the `from . import (…)` block becomes
`structure as analysis_structure, telemetry)`, and in `_scan_context` the argument `structure=scan_run._analysis_cache()[1]`
becomes `structure=analysis_structure.live_cache()`.

`swingbot/config.py`: delete the whole `Field("ANALYSIS_CACHE", …)` call (its neighbour `STRUCTURE_CACHE_MAX` stays) and
the line `"ANALYSIS_CACHE": ("off", "on"),` in `_MODE_VALUES`.

`.env.example`: delete, with one blank line,

```text
# v245 analysis prefix cache: off | on. Alerts are byte-identical in both;
# off is the rollback switch (slower scans). Default on since v280.
ANALYSIS_CACHE=on
```

Delete the soak report and its test. It reads only rows written under the `shadow` mode, which nothing has written since
2026-12-08:

```bash
git rm scripts/perf/analysis_cache_soak_report.py tests/scripts/test_analysis_cache_soak_report.py
```

- [ ] **Step 5: Documentation**

`docs/claude/known-traps.md`:

- The heading `## Analysis prefix cache (v245): exact, and rollback by off only before growth` becomes
  `## Analysis prefix cache (v245): exact and always on`. The section starts

```markdown
Every live scan caches, per ticker, work that is a pure function of the
frame minus its last bar (no switch since v280; production has run it since
2026-12-04): the units in
```

  and `byte-identical to `off`, pinned by` becomes `byte-identical to an uncached build, pinned by`.
- Replace the **Rollback.** and **No shadow mode.** bullets with

```markdown
- **Rollback.** There is no off switch since v280. A wrong level means a
  bug: roll the image back. An image from before v280 still reads
  `ANALYSIS_CACHE` from `.env`. `STRUCTURE_CACHE_MAX=0` keeps no entry, so
  every scan rebuilds every unit: same alerts, slower. On a grown watchlist
  that can push scans past the interval, so measure one scan before leaving
  it at 0.
- **Old telemetry rows** carry `cache_mode` `off` or `shadow`; rows since
  v280 always say `on`.
```

- V280-8's section "… fetch and posting switches default on, the test suite pins them off (v280)": take the key out of
  the list and lower the heading's number by one.

`docs/deploy/DEPLOY_HETZNER.md`:

- § Settings removed by v280, one row:

```markdown
| `ANALYSIS_CACHE` | `on` | V280-24 |
```

- § v245 analysis cache rollout: append `; switch removed in v280 (V280-24)` to the row's last cell. The paragraph that
  starts `The modes are now` becomes

```markdown
The switch is gone since v280: every live scan uses the cache. The soak below
is history, and its report script was deleted with the switch.
```

  In the soak paragraph, `Read-only verdict:` and the `bash scripts/ops/ssh-hetzner.sh … analysis_cache_soak_report.py`
  command below it go. The paragraph that starts `Rollback (spec § Rollout step 6)` becomes

```markdown
Rollback: the image, see [Rolling back](#rolling-back). An image from before
v280 still reads `ANALYSIS_CACHE` from `.env`. Watchlist growth itself is not
part of v245: it waits for sub-project B (fetch path) and goes in steps, each
held a full trading day with scan p90 < 300 s.
```

`AGENTS.md`, the `known-traps.md` bullet: ``v245 `ANALYSIS_CACHE`,`` becomes `v245 prefix cache,` (shorter; the file is
close to its byte cap).

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py suite analysis-cache
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/scanning/test_mtf_gate.py
python scripts/dev/testrun.py suite scanning-short-shock
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "ANALYSIS_CACHE\|cache_for_mode\|analysis_cache_soak_report" -- . ':!docs/superpowers'
```

Expected: every file `0 failed`; the gate passes; `git status` lists no golden and no parity test.
`AGENTS.md` only gets shorter (its cap counts LF bytes; a Windows checkout's `wc -c` reads higher). The
grep hits `DEPLOY_HETZNER.md`, `known-traps.md` (the Rollback bullet), `tests/test_config_v280_keys.py`,
`tests/parity.py`, `tests/dev/test_parity_helper.py` and the `GUARDS` tuples.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/scanning/structure.py swingbot/core/scanning/scan_run.py swingbot/core/scanning/short_run.py tests/conftest.py tests/analysis_cache/test_analysis_cache_telemetry.py tests/analysis_cache/test_analysis_cache_wiring.py tests/analysis_cache/test_structure_cache.py tests/test_config_v280_keys.py docs/claude/known-traps.md docs/deploy/DEPLOY_HETZNER.md AGENTS.md
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): every live scan uses the prefix cache; ANALYSIS_CACHE removed (V280-24)"
```

# Phase 14 — The three admin switches

### Task V280-25: Remove `ADMIN_STORE_SNAPSHOT`

**Model:** sonnet — three small checks go, but the runbook's stale-ETag remedy depends on the switch and must change with it.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/admin/api_v1/conditional.py`, `swingbot/admin/events/snapshot_listener.py`, `swingbot/core/infra/store_snapshot.py`
- Modify: `tests/test_config_v218_keys.py`, `tests/test_config_v280_keys.py`, `tests/admin/test_snapshot_listener.py`, `tests/admin_snapshots/test_prebuilt_switch.py`
- Modify: `tests/admin_perf/conftest.py`, `tests/admin_perf/test_conditional.py`, `tests/admin_perf/test_conditional_routes.py`, `tests/admin_perf/test_equity_candle_memo.py`, `tests/admin_perf/test_prebuilt_etag.py`, `tests/admin_perf/test_server_timing.py`, `tests/admin_perf/test_snapshot_goldens.py`, `tests/admin_perf/test_store_snapshot.py`
- Modify: `docs/claude/architecture.md`, `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes (V280-14): `tests/admin_perf/test_production_mode_goldens.py`. Consumes (V280-2): the table under
  `### Settings removed by v280`.
- Produces: `store_snapshot.enabled() -> bool` is `store_generation.connected()`. "The snapshot is off" still exists as
  a state: the listener is down. Tests reach it with `store_generation.set_connected(False)`.

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-11-06-v218-admin-snapshot-etag_0-index.md
grep -n "ADMIN_STORE_SNAPSHOT" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def _eligible(:swingbot/admin/api_v1/conditional.py"
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def _start_on_first_request(:swingbot/admin/events/snapshot_listener.py"
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def enabled(:swingbot/core/infra/store_snapshot.py"
```

Open when: the plan file is listed; the read-back row says `on`, no rollback in 14 days, and the read-back is at most
3 days old (otherwise repeat V280-1's read-only read-back first); and the newest commit that is not v280's was deployed
at least 14 days ago. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-29 the three newest were `45b002018`, `e68e07b54` and `63689e324` (all 11-11).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
python scripts/dev/testrun.py file tests/admin_perf/test_snapshot_goldens.py
```

Expected: `0 failed` twice. Red: stop, the goldens and `main` already disagree.

- [ ] **Step 3: Change the tests**

`tests/test_config_v280_keys.py`: add `"ADMIN_STORE_SNAPSHOT"` to `REMOVED` (it never had a `V280_DEFAULTS` row: its
default was always `on`).

`tests/test_config_v218_keys.py` keeps only its last two tests,
`test_reload_bumps_the_settings_generation_only_when_a_value_changed` and
`test_an_unchanged_env_file_does_not_bump`, unchanged. Everything above them becomes

```python
"""v218 V218-2: the settings generation moves on a reload that changed a value (index Handoff 3)."""

from swingbot import config
from swingbot.core.infra import store_generation
```

`tests/admin_snapshots/test_prebuilt_switch.py::test_is_a_hot_reloadable_admin_ui_on_off_select_after_the_store_snapshot`
(use the name on disk): the position line becomes

```python
    assert attrs.index(ATTR) == attrs.index("ADMIN_SLOW_REQUEST_MS") + 1
```

`tests/admin/test_snapshot_listener.py`:

```python
@pytest.mark.parametrize("testing, expected", [(False, 1), (True, 0)])
def test_install_starts_the_listener_on_a_real_request_only(monkeypatch, testing, expected):
    started = []
    monkeypatch.setattr(sl, "ensure_started", lambda **_kw: started.append(1))
    client = _app(testing).test_client()
    client.get("/x")
    assert len(started) == expected
```

and `from swingbot import config` goes (its only use).

`tests/admin_perf/test_store_snapshot.py`: the pin in the `versions` fixture and the `config` import go;
`test_switch_off_or_listener_down_loads_directly` becomes

```python
def test_a_listener_that_is_down_loads_directly(versions):
    sg.set_connected(False)
    calls = []
    assert _request(PLANS, _loader(calls, {}))[1] == "off"
    _request(PLANS, _loader(calls, {}))
    assert len(calls) == 2 and ss.stored(PLANS) is None
    assert versions.calls == 0 and ss.enabled() is False
```

`tests/admin_perf/test_snapshot_goldens.py`: the module docstring says `and with the listener down` instead of
`and with the switch off`, the `config` import goes, and the second test becomes

```python
@pytest.mark.parametrize("name", NAMES)
def test_endpoint_matches_its_frozen_golden_with_the_listener_down(name, golden_seed, frozen_clock,
                                                                   logged_in, snapshot_on):
    store_generation.set_connected(False)                  # snapshot_on resets it afterwards
    assert _matches_golden(name, _get(logged_in, name))
    assert all(snapshot_on.stored(key) is None for key in snapshot_on.SNAPSHOT_KEYS)
```

with `from swingbot.core.infra import store_generation` added.

`tests/admin_perf/test_server_timing.py`:

```python
def test_with_the_listener_down_every_request_says_off(client, auth, sql_counted, snapshot_on):
    from swingbot.core.infra import store_generation
    store_generation.set_connected(False)                  # snapshot_on resets it afterwards
    for _ in range(2):
        header = client.get("/api/v1/trades", headers=auth).headers["Server-Timing"]
        assert header.endswith("snap;desc=off"), header
```

replaces `test_with_the_switch_off_every_request_says_off`.

`tests/admin_perf/test_equity_candle_memo.py::test_a_realized_miss_reads_past_a_snapshot_the_notify_has_not_reached`:
the line that sets `ADMIN_STORE_SNAPSHOT` to `"off"` before the `truth` read becomes

```python
    store_generation.set_connected(False)                          # snapshot_on resets it afterwards
```

The rest are pins and `switch_off` cases:

| File | Change |
|---|---|
| `tests/admin_perf/conftest.py`, `snapshot_on` | the pin and the fixture's `from swingbot import config` go; the docstring ends `(listener 'connected').` |
| `test_conditional.py` | the pin in the `inputs` fixture goes; `"switch_off"` leaves the parameter list of `test_every_ineligible_or_failing_request_runs_the_view_without_a_tag` with its branch, so `disconnected` is the first `if`; the `config` import goes |
| `test_conditional_routes.py`, `test_a_bypassed_request_carries_no_tag` | the same: parameters `["disconnected", "fresh"]`, first branch `if setup == "disconnected":`, `monkeypatch` leaves the signature |
| `test_prebuilt_etag.py`, `test_the_tag_ignores_the_store_snapshot_switch_and_listener` | renamed `test_the_tag_ignores_the_store_snapshot_listener(etag_on)`; its pin goes |
| `test_prebuilt_etag.py`, `notify_late` | its `ADMIN_STORE_SNAPSHOT` pin goes |

None of the changed names is in `tests/.audit-keep.toml` or the protected inventory (checked 2026-12-29), so no row
goes. Then:

Run: `git grep -n "ADMIN_STORE_SNAPSHOT" -- tests`
Expected: `tests/test_config_v280_keys.py`, `tests/parity.py` and the admin parity test's `GUARDS`. No `setattr`.

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`
Expected: FAIL, `test_a_removed_switch_is_gone[ADMIN_STORE_SNAPSHOT]`: the key is still in the schema.

- [ ] **Step 4: Remove the switch from the code**

`swingbot/admin/api_v1/conditional.py` (`from swingbot import config` goes: this was its only use):

```python
def _eligible() -> bool:
    from swingbot.admin.freshness import FRESH_HEADER
    return store_generation.connected() and request.headers.get(FRESH_HEADER) != "1"
```

Its module docstring: `when the switch` / ``` ``ADMIN_STORE_SNAPSHOT`` is off, the snapshot listener is not connected, the ```
becomes `when the snapshot` / `listener is not connected, the`; and `whatever the store-snapshot switch and listener
say` becomes `whatever the snapshot listener says`.

`swingbot/admin/events/snapshot_listener.py` (`from swingbot import config` goes too):

```python
def _start_on_first_request() -> None:
    if _listener is not None or current_app.testing:
        return
    ensure_started()
```

`swingbot/core/infra/store_snapshot.py` (`from swingbot import config` goes too):

```python
def enabled() -> bool:
    """The snapshot listener is LISTENing."""
    return store_generation.connected()
```

and its module docstring paragraph reads `Served only when the key is a snapshot key, a read scope is open, the snapshot
listener is connected and the version query succeeded; otherwise ``read`` is ``loader()``, Layer 1 exactly.`

`swingbot/config.py`: delete the whole `Field("ADMIN_STORE_SNAPSHOT", …)` call, the line
`"ADMIN_STORE_SNAPSHOT": ("on", "off"),` in `_MODE_VALUES` and the entry `"ADMIN_STORE_SNAPSHOT": "on",` in
`_MODE_FALLBACK` (its neighbours on that line stay).

`.env.example`: delete

```text
# v218: 'off' turns off the admin's in-memory store snapshot and its ETags (rollback switch).
ADMIN_STORE_SNAPSHOT=on
```

- [ ] **Step 5: Documentation**

`docs/claude/architecture.md`, `core/infra/`: ``the admin-only per-process snapshot behind that memo, see
`ADMIN_STORE_SNAPSHOT` `` becomes `the admin-only per-process snapshot behind that memo, live while its LISTEN connection
is up` (v281 adds `heap_trim.py` after it; keep that text). `AGENTS.md` does not name the key.

`docs/deploy/DEPLOY_HETZNER.md`:

- § Settings removed by v280, one row:

```markdown
| `ADMIN_STORE_SNAPSHOT` | `on` | V280-25 |
```

- § Rolling back: the whole paragraph that starts `**Switching the v218 admin snapshot off without a rollback.**`, its
  command block and the paragraph after it (from `The Settings page (section "Admin UI")` to
  ``or bump `VERSION.json`.``) become

```markdown
**The v218 admin snapshot and its ETags have no switch since v280.** The admin
keeps a per-process snapshot of the trade, plan and journal-note records
between requests. It sends `ETag`/304 on the allow-listed `/trades` closed
view, and every `/api` response's `Server-Timing` ends with
`snap;desc=hit|miss|off`. `off` now means one thing: the snapshot's LISTEN
connection is down, and requests read the database until it is back. A fault
in the snapshot itself is rolled back with the image; an image from before v280
still reads `ADMIN_STORE_SNAPSHOT` from `.env`.

A rollback to an image with a *different* `VERSION.json` needs nothing more:
the build identity in every tag is a hash of that file, so a browser never gets
a 304 for a body that image did not produce. The admin container does **not**
carry `SWING_BOT_IMAGE` (checked 2026-11-11, v206 § Plan 3 build tag on the
VM), so two images with the *same* `VERSION.json` (a hotfix redeployed without
a bump, or a rollback to one) share every ETag. Bump `VERSION.json` for such a
deploy.
```

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py suite admin-perf
python scripts/dev/testrun.py file tests/admin/test_snapshot_listener.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_switch.py
python scripts/dev/testrun.py file tests/test_config_v218_keys.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "ADMIN_STORE_SNAPSHOT" -- . ':!docs/superpowers'
```

Expected: every file `0 failed`, the suite with every golden unedited; the gate passes; `git status` lists no golden and
no parity test. The grep hits `DEPLOY_HETZNER.md` (the row and the rollback paragraph), `tests/test_config_v280_keys.py`,
`tests/parity.py` and the `GUARDS` tuple.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/admin/api_v1/conditional.py swingbot/admin/events/snapshot_listener.py swingbot/core/infra/store_snapshot.py tests/test_config_v218_keys.py tests/test_config_v280_keys.py tests/admin/test_snapshot_listener.py tests/admin_snapshots/test_prebuilt_switch.py tests/admin_perf/conftest.py tests/admin_perf/test_conditional.py tests/admin_perf/test_conditional_routes.py tests/admin_perf/test_equity_candle_memo.py tests/admin_perf/test_prebuilt_etag.py tests/admin_perf/test_server_timing.py tests/admin_perf/test_snapshot_goldens.py tests/admin_perf/test_store_snapshot.py docs/claude/architecture.md docs/deploy/DEPLOY_HETZNER.md
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the admin snapshot is on whenever its listener is; ADMIN_STORE_SNAPSHOT removed (V280-25)"
```

### Task V280-26: Remove `ADMIN_PREBUILT_VIEWS`

**Model:** sonnet — one helper with seven callers goes, and fifteen test files hold a pin or an off case.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/core/analytics/fingerprints.py`, `swingbot/core/analytics/prebuilt_views.py`, `swingbot/core/analytics/admin_snapshots.py` (docstring), `swingbot/refresher/snapshot_job.py`
- Modify: `swingbot/admin/api_v1/analytics.py`, `swingbot/admin/api_v1/cancel_precision.py`, `swingbot/admin/api_v1/conditional.py`, `swingbot/admin/api_v1/equity.py`, `swingbot/admin/api_v1/prebuilt_read.py`
- Modify: `tests/admin/test_api_v1_cancel_precision.py`, `tests/test_config_v280_keys.py`, `tests/test_config_v281_keys.py` (when it exists)
- Modify: `tests/admin_perf/test_dashboard_compose.py`, `tests/admin_perf/test_dashboard_prebuilt.py`, `tests/admin_perf/test_equity_candle_memo.py`, `tests/admin_perf/test_prebuilt_etag.py`, `tests/admin_perf/test_prebuilt_read.py`
- Modify: `tests/admin_snapshots/test_analytics_calendar_routes.py`, `tests/admin_snapshots/test_build_analytics.py`, `tests/admin_snapshots/test_fingerprint_coverage.py`, `tests/admin_snapshots/test_prebuilt_poll.py`, `tests/admin_snapshots/test_prebuilt_switch.py`, `tests/admin_snapshots/test_prebuilt_views.py`, `tests/admin_snapshots/test_shared_trades.py`
- Modify: `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes (V280-14): `tests/admin_perf/test_production_mode_goldens.py`. Consumes (V280-25): `_MODE_FALLBACK` without
  the snapshot key. If V280-25 was skipped, leave its key and pins alone.
- Produces: `fingerprints.prebuilt_on` is gone; `prebuilt_views.views()` always lists the views (without the bars views
  while the refresher is off, as today). `serve(route, compute, *, scope, variant, usable)` keeps its signature; its
  state `off` now means "no view covers the request". In `config.FIELDS` the field after `ADMIN_SLOW_REQUEST_MS` is now
  v281's `HEAP_TRIM`; V280-26b carries that to v272 and v279.

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md
grep -n "ADMIN_PREBUILT_VIEWS" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def prebuilt_on(:swingbot/core/analytics/fingerprints.py"
```

Open when: the plan file is listed; the read-back row says `on`, no rollback in 14 days, and the read-back is at most
3 days old (otherwise repeat V280-1's read-only read-back first); and the newest commit that is not v280's was deployed
at least 14 days ago. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-29 the newest was `0a9af35c1` (11-30).
Closed: write the `Skipped removals` line and stop; V280-26b is then skipped too.

- [ ] **Step 2: The parity net is green before the edit**

Run: `python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py`
Expected: `0 failed`. Red: stop, the golden and `main` already disagree.

- [ ] **Step 3: Change the tests**

`tests/test_config_v280_keys.py`: add `"ADMIN_PREBUILT_VIEWS"` to `REMOVED` (it never had a `V280_DEFAULTS` row).

`tests/test_config_v281_keys.py` (v281; skip when the file is gone with `HEAP_TRIM`):
`TestConfigKeyPositionContract.position` returns `("HEAP_TRIM", "ADMIN_SLOW_REQUEST_MS")`.

`tests/admin_snapshots/test_prebuilt_switch.py`: delete `ATTR`, `_field` and the four switch tests (from
`test_is_a_hot_reloadable_…` to `test_prebuilt_on_reads_config_at_call_time`). The rest stays, and so does the file name,
which `fingerprints.py` and `test_open_trade_fields.py` cite. Its docstring becomes
`"""v250 V250-11: the derived field lists and the code token behind the prebuilt views' fingerprints."""`.

`tests/admin_snapshots/test_prebuilt_poll.py`: `("ADMIN_PREBUILT_VIEWS", "on")` leaves the loop in `env`; two tests become

```python
def test_the_refresher_off_polls_nothing(env, monkeypatch):
    tick(2)
    assert set(snapshot_job._prebuilt_taken) == set(KEYS)
    monkeypatch.setattr(config, "ADMIN_REFRESHER", "off")
    env.calls.clear()
    assert tick(2) == [] and env.calls == []
    assert snapshot_job._prebuilt_seen == {} and not snapshot_job._prebuilt_taken
```

```python
def test_cadence_reads_nothing_with_no_view_due(env):
    due = ["risk", "calendar.pnl:2026-11"]
    env.land()
    assert snapshot_job._only_stale_views(due, NOW) == due
    assert env.calls == [] and snapshot_job._last_runs == {}
```

`tests/admin_snapshots/test_build_analytics.py`: in `test_builders_order_with_every_route_snapshotted` and
`test_partial_builders_are_bound_to_their_scope` the `"off"` pin becomes

```python
    monkeypatch.setattr(snaps, "_view_builders", dict)          # the ledger and calendar keys alone
```

The `"on"` pin in `test_builders_add_every_prebuilt_view_after_todays_keys` and the `config` import go.

`tests/admin_snapshots/test_analytics_calendar_routes.py`: only the calendar still uses v204's stored read. The Analytics
half of these tests is what `tests/admin_perf/test_prebuilt_read.py` covers for the live path. Delete the pin in
`all_snapshotted` and the `config` import, take the three `/analytics/…` rows out of the parameters of
`test_default_view_serves_its_stored_row`, and replace two tests:

```python
def test_equity_body_omits_the_legacy_benchmark(logged_in, snapshot_rows, monkeypatch):
    monkeypatch.setattr(analytics_api.prebuilt_read, "serve", lambda route, compute, **kw: {
        "points": [], "benchmark": {"spy_indexed": []}})
    body = logged_in.get("/api/v1/analytics/equity-curve").get_json()
    assert body == {"points": []}
```

```python
def test_absent_row_serves_the_request_body_refreshing(logged_in, all_snapshotted, fx_known):
    body = logged_in.get(f"/api/v1/calendar/pnl?month={CURRENT}").get_json()
    assert all_snapshotted.reads == [ar.calendar_key(CURRENT)]
    assert body["month"] == CURRENT and "days" in body        # the real body, never zeros
    assert body["market_meta"]["source"] == "request"
    assert body["market_meta"]["refreshing"] is True
```

The first replaces `test_equity_snapshot_omits_legacy_benchmark`.

`tests/admin/test_api_v1_cancel_precision.py`:

```python
def test_the_memo_key_carries_the_utc_hour_and_the_trades_generation(module, repo, monkeypatch):
    """With no prebuilt view the key is these three; a view adds its fingerprint
    (v250 V250-17b, tests/admin_perf/test_prebuilt_etag.py)."""
    from swingbot.core.infra import store_generation
    monkeypatch.setattr(module.prebuilt_views, "view_for", lambda *a, **k: None)
    version, hour, generation = module._memo_key()
```

(the three assertions below stay).

`tests/admin_perf/test_equity_candle_memo.py`: delete the pin in `eq`, `test_the_switch_off_bypasses_the_memo` and
`test_the_switch_off_never_reads_past_the_snapshot`
(`test_a_failing_key_read_bypasses_the_memo_and_serves_as_phase_a` still covers the bypass). Two tests used the switch to
get an unmemoised body; an unreadable key gives the same one:

```python
def _unmemoised(eq, client, monkeypatch) -> dict:
    """The realized body with no readable key: built as Phase A does, never stored."""
    def boom(tf, basis):
        raise RuntimeError("no key")
    with monkeypatch.context() as patch:
        patch.setattr(eq, "_candle_memo_key", boom)
        return client.get(URL + "?basis=realized").get_json()


def test_a_realized_hit_equals_the_unmemoised_body(eq, builds, logged_in, monkeypatch):
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00"),
                          _trade("t2", -20.0, "2026-10-14T18:00:00+00:00")])
    logged_in.get(URL + "?basis=realized")
    hit = logged_in.get(URL + "?basis=realized").get_json()
    assert builds == [("realized", "1D")]
    assert _unmemoised(eq, logged_in, monkeypatch) == hit
```

```python
def test_a_realized_miss_reads_past_a_snapshot_the_notify_has_not_reached(stale_snapshot, logged_in,
                                                                          monkeypatch):
    one = [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")]
    seed_store("trades", one)
    stale = _unmemoised(stale_snapshot, logged_in, monkeypatch)    # the snapshot holds one trade
    seed_store("trades", one + [_trade("t2", -20.0, "2026-10-14T18:00:00+00:00")])
    miss = logged_in.get(URL + "?basis=realized")                  # a memo miss
    assert "snap;desc=off" in miss.headers["Server-Timing"]
    store_generation.set_connected(False)                          # snapshot_on resets it afterwards
    truth = _unmemoised(stale_snapshot, logged_in, monkeypatch)    # straight from the database
    assert truth["candles"] != stale["candles"]
    assert miss.get_json() == truth, "a stale snapshot book was filed under the new key"
```

(If V280-25 was skipped, keep its `ADMIN_STORE_SNAPSHOT` pin instead of the `set_connected` line.)

The rest:

| File | Change |
|---|---|
| `test_dashboard_compose.py` | `_body_served_as`: the pin goes and the docstring says ``served ``miss`` or ``hit`` ``; the `serving` parameters are `["miss", "hit"]`; the `config` import goes |
| `test_dashboard_prebuilt.py` | the fixture's pin and `test_the_switch_off_reads_no_stored_view` go |
| `test_prebuilt_etag.py` | the pin in `etag_on` goes; `test_a_bypassed_request_carries_no_tag` keeps only the fresh case and becomes `test_a_fresh_request_carries_no_tag(etag_on)` with `_untagged(etag_on.get(HEAT, headers={"If-None-Match": "*", "X-Swingbot-Fresh": "1"}))`; delete `test_with_the_switch_off_both_keys_are_todays`; `test_a_hit_and_the_switch_off_never_read_past_the_snapshot` becomes `test_a_hit_never_reads_past_the_snapshot` without its last two lines |
| `test_prebuilt_read.py` | the pins in `views_on` and `test_one_request_reads_the_fingerprints_once` go; delete `test_the_switch_off_is_todays_read_and_touches_no_stored_view`; in `test_take_view_state_returns_and_clears` the pin goes and the call is `prebuilt_read.serve("analytics.nothing", lambda: {})`, a route no view covers |
| `test_fingerprint_coverage.py` | the pin in `book` goes; `KEYS = [s.key for s in pv.views()]` |
| `test_prebuilt_views.py` | the pin in `on` and `test_the_switch_off_empties_the_registry` go |
| `test_shared_trades.py` | the pin in `book` goes |

A file that no longer uses `config` loses the import; a fixture or test that no longer uses `monkeypatch` loses the
parameter. None of the changed or deleted tests is in `tests/.audit-keep.toml` or the protected inventory (checked
2026-12-29), so no row goes. Then:

Run: `git grep -n "ADMIN_PREBUILT_VIEWS\|prebuilt_on" -- tests`
Expected: `tests/test_config_v280_keys.py`, `tests/parity.py` and the admin parity test's `GUARDS`. No `setattr`.

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`
Expected: FAIL, `test_a_removed_switch_is_gone[ADMIN_PREBUILT_VIEWS]`: the key is still in the schema.

- [ ] **Step 4: Remove the switch from the code**

| File | Change |
|---|---|
| `fingerprints.py` | delete `prebuilt_on` (`config` is still used) |
| `prebuilt_views.py`, `views()` | delete `if not fingerprints.prebuilt_on():` and its `return []`; docstring `Every prebuilt view, cheapest first, without the views reading bars while the refresher is off.`; in the module docstring `are listed, and nothing when` / `` `ADMIN_PREBUILT_VIEWS` is off. `` becomes `are listed.` |
| `admin_snapshots.py`, `_view_builders` | the docstring loses ` (empty when off)` |
| `snapshot_job.py`, `poll_prebuilt` | `if not admin_refresh.refresher_on():`; docstring `no SQL with the refresher off.` |
| `snapshot_job.py`, `_only_stale_views` | delete `if not fingerprints.prebuilt_on():` and its `return due` |
| `cancel_precision.py`, `_view_fingerprint` | delete the check and its `return ()`; docstring ``` ``()`` with no prebuilt cancel-precision view (the key is then the first three) ```; the import is `from swingbot.core.analytics import prebuilt_views, view_bodies`; in the module docstring ``(with `ADMIN_PREBUILT_VIEWS` on, v250 V250-17b)`` becomes `(v250 V250-17b)` |
| `conditional.py`, `_prebuilt_eligible` | the body is the `FRESH_HEADER` import and `return request.headers.get(FRESH_HEADER) != "1"`; in the module docstring `whenever` / ``` ``ADMIN_PREBUILT_VIEWS`` is on and no ``X-Swingbot-Fresh: 1`` was sent ``` becomes ``` whenever no ``X-Swingbot-Fresh: 1`` was sent ``` |
| `equity.py`, `_built_candles` | delete the check and its `return build(tf)`; in the module docstring `` `ADMIN_PREBUILT_VIEWS=off` bypasses it (V250-18), and so does a key that cannot be read `` becomes `A key that cannot be read bypasses it` |

`swingbot/admin/api_v1/prebuilt_read.py`: delete `_legacy`; `serve` becomes

```python
def serve(route: str, compute: Callable[[], dict], *, scope: BookScope | None = None,
          variant: str = "", usable: Callable[[dict], bool] | None = None) -> dict:
    """``route``'s body: the stored view when its fingerprint is live (and ``usable(doc)``,
    when given, says the caller can compose it), else ``compute()``."""
    spec = prebuilt_views.view_for(route, scope=scope, variant=variant)
    row = _servable(spec, usable)
    if row is None:
        setattr(g, _G_STATE, "off" if spec is None else "miss")
        if spec is not None and tag_fingerprint() is not None:
            store_snapshot.read_direct()     # V250-17c: the tagged body is read past the snapshot
        return _computed(route, compute)
    setattr(g, _G_STATE, "hit")
    return _served(route, row)
```

Three docstrings there: ``- ``off``: no view covers the request.`` (module), `(no tag: no view, forced fresh)`
(`request_as_of`), `no key, so the calendar's stored read is skipped` (`_computed`).

`swingbot/admin/api_v1/analytics.py`: delete `_LEDGER_DEFAULT_KEYS` and `_ledger_default_key`, which only `_legacy` used.
`default_view_body` and `_stored_view` stay: the calendar passes a key.

Leave `admin_snapshots._ledger_builders` alone. `builders()` overrides its builders with the prebuilt ones, but its keys
still fix the build order.

`swingbot/config.py`: delete the whole `Field("ADMIN_PREBUILT_VIEWS", …)` call, its `_MODE_VALUES` line and its
`_MODE_FALLBACK` entry (v281's `"HEAP_TRIM": "on",` on that line stays).

`.env.example`: delete (v281's lines below stay)

```text
# v250: 'off' stops the refresher's prebuilt Analytics/Dashboard views and the admin's stored-view reads (rollback switch).
ADMIN_PREBUILT_VIEWS=on
```

- [ ] **Step 5: Documentation**

`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280, one row:

```markdown
| `ADMIN_PREBUILT_VIEWS` | `on` | V280-26 |
```

No guide chapter, skill, `docs/claude/` file or `AGENTS.md` line names the key (checked 2026-12-29).

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py suite admin-perf
python scripts/dev/testrun.py suite admin-snapshots
python scripts/dev/testrun.py file tests/admin/test_api_v1_cancel_precision.py
python scripts/dev/testrun.py file tests/test_config_v281_keys.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "ADMIN_PREBUILT_VIEWS\|prebuilt_on\|_ledger_default_key" -- . ':!docs/superpowers'
```

Expected: every file `0 failed`; the gate passes; `git status` lists no golden and no parity test. The grep hits the
`DEPLOY_HETZNER.md` row, `tests/test_config_v280_keys.py`, `tests/parity.py` and the `GUARDS` tuple.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/analytics/fingerprints.py swingbot/core/analytics/prebuilt_views.py swingbot/core/analytics/admin_snapshots.py swingbot/refresher/snapshot_job.py swingbot/admin/api_v1/analytics.py swingbot/admin/api_v1/cancel_precision.py swingbot/admin/api_v1/conditional.py swingbot/admin/api_v1/equity.py swingbot/admin/api_v1/prebuilt_read.py tests/admin/test_api_v1_cancel_precision.py tests/test_config_v280_keys.py tests/test_config_v281_keys.py tests/admin_perf tests/admin_snapshots docs/deploy/DEPLOY_HETZNER.md
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the prebuilt admin views are always read; ADMIN_PREBUILT_VIEWS removed (V280-26)"
```

### Task V280-26b: Re-anchor the plans of v272 and v279

**Model:** sonnet — text only, but the right neighbour depends on which plans have landed by then.

Both plans put their new "Admin UI" fields directly after `ADMIN_PREBUILT_VIEWS`, which V280-26 has just deleted. v281
used the same anchor for `HEAP_TRIM` and pins that field's position with a test, so nothing may go between `HEAP_TRIM`
and the field before it.

**Files:**
- Modify: `docs/superpowers/plans/2026-12-21-v279-public-entry-and-read-only-demo_1-server-core.md`, `docs/superpowers/plans/2026-12-21-v279-public-entry-and-read-only-demo_0-index.md`
- Modify: `docs/superpowers/plans/2026-12-11-v272-security-hardening_1-config-roles.md`, `docs/superpowers/plans/2026-12-11-v272-security-hardening_0-index.md`

**Interfaces:**
- Consumes (V280-26): `ADMIN_PREBUILT_VIEWS` is gone from `swingbot/config.py` and `.env.example`.
- Produces: `<ANCHOR>`, the field both plans now follow. No code changes and no branch or worktree is edited.

- [ ] **Step 1: See what has landed, and pick the anchor**

```bash
grep -n '"Admin UI"' swingbot/config.py | tail -4
grep -c 'Field("HEAP_TRIM"' swingbot/config.py
grep -c 'Field("DEMO_ENABLED"' swingbot/config.py
grep -c 'Field("ADMIN_ENV"' swingbot/config.py
ls docs/superpowers/plans/2026-12-21-v279-public-entry-and-read-only-demo_0-index.md docs/superpowers/plans/2026-12-11-v272-security-hardening_0-index.md
```

- `<ANCHOR>` is `HEAP_TRIM` (`.env.example` line `HEAP_TRIM=on`) while that field exists. v281's follow-up removes it
  later; without it `<ANCHOR>` is `ADMIN_SLOW_REQUEST_MS` (`.env.example` line `ADMIN_SLOW_REQUEST_MS=2000`).
- `DEMO_ENABLED` counted 1: v279 has merged. Skip Step 2. Its position test then names a deleted neighbour, and
  V280-26's run would not have shown it: in `tests/test_config_v279_keys.py`, set `NEIGHBOUR["DEMO_ENABLED"]` to the
  field that stands directly before `DEMO_ENABLED` in `swingbot/config.py`, run that file, and add it to the commit.
- `ADMIN_ENV` counted 1: v272 has merged. Skip Step 3; it has no position test.

- [ ] **Step 2: v279**

In `…_1-server-core.md`, task V279-1:

| Text today | Becomes |
|---|---|
| ``two `Field`s directly after `ADMIN_PREBUILT_VIEWS`, ~line 1396`` | ``two `Field`s directly after `<ANCHOR>` `` |
| ``two lines directly after `ADMIN_PREBUILT_VIEWS=on`, ~line 654`` | ``two lines directly after the `<ANCHOR>` line`` |
| `NEIGHBOUR = {"DEMO_ENABLED": "ADMIN_PREBUILT_VIEWS",` | `NEIGHBOUR = {"DEMO_ENABLED": "<ANCHOR>",` |
| ``directly after the `ADMIN_PREBUILT_VIEWS` Field (the one whose help ends`` and the quoted help up to `)` | ``directly after the `<ANCHOR>` Field`` |
| ``directly after the line `ADMIN_PREBUILT_VIEWS=on` `` | ``directly after the `<ANCHOR>` line`` |

In `…_0-index.md`, ledger row V279-1: ``two Fields after `ADMIN_PREBUILT_VIEWS` `` becomes ``two Fields after `<ANCHOR>` ``.
At the end of its `## Handoff`:

```markdown
- **v280 removed `ADMIN_PREBUILT_VIEWS`, `ADMIN_STORE_SNAPSHOT`, `ADMIN_REFRESHER` and `ANALYSIS_CACHE`** (those of the
  four not listed under v280's `### Skipped removals`). V279-1's fields now follow `<ANCHOR>`. If `HEAP_TRIM` is gone
  when V279-1 starts, they follow `ADMIN_SLOW_REQUEST_MS`; never put a field between the two, because
  `tests/test_config_v281_keys.py` pins their order.
```

- [ ] **Step 3: v272**

In `…_1-config-roles.md`: ``Fields after `ADMIN_PREBUILT_VIEWS` ~:1363`` becomes ``Fields after `<ANCHOR>` ``;
``After the `ADMIN_PREBUILT_VIEWS` Field`` becomes ``After the `<ANCHOR>` Field``; ``After `ADMIN_PREBUILT_VIEWS=on`:``
becomes ``After the `<ANCHOR>` line:``.

v272's branches already hold these fields after `ADMIN_PREBUILT_VIEWS`, so its merge with `main` conflicts in
`swingbot/config.py` and `.env.example`. At the end of the `## Handoff` in `…_0-index.md` on `main`:

```markdown
- **Merging `main` after v280:** v280 deleted `ADMIN_PREBUILT_VIEWS`, `ADMIN_STORE_SNAPSHOT`, `ADMIN_REFRESHER` and
  `ANALYSIS_CACHE` (those of the four not listed under v280's `### Skipped removals`). In `swingbot/config.py`
  (`FIELDS`, `_MODE_VALUES`, `_MODE_FALLBACK`) and `.env.example` take the deletion and keep v272's own entries, placed
  after `<ANCHOR>`. Then run `git grep -n "ADMIN_PREBUILT_VIEWS\|ADMIN_STORE_SNAPSHOT\|ADMIN_REFRESHER\|ANALYSIS_CACHE" -- swingbot tests`
  and drop every pin the branch added: `monkeypatch.setattr` on a removed name raises.
```

- [ ] **Step 4: Check the text**

```bash
grep -n "ADMIN_PREBUILT_VIEWS" docs/superpowers/plans/2026-12-21-v279-*_0-index.md docs/superpowers/plans/2026-12-21-v279-*_1-server-core.md docs/superpowers/plans/2026-12-11-v272-*_0-index.md docs/superpowers/plans/2026-12-11-v272-*_1-config-roles.md
grep -n "<ANCHOR>" docs/superpowers/plans/2026-12-21-v279-*.md docs/superpowers/plans/2026-12-11-v272-*.md
python scripts/dev/plan_lint.py docs/superpowers/plans/2026-12-21-v279-public-entry-and-read-only-demo_0-index.md
python scripts/dev/plan_lint.py docs/superpowers/plans/2026-12-11-v272-security-hardening_0-index.md
```

Expected: the first grep hits only the two Handoff lines, the second nothing (the placeholder was replaced by the
field's name everywhere). Each lint reports exactly what it reported before the edit: run both once before Step 2.

- [ ] **Step 5: Commit**

```bash
git add docs/superpowers/plans/2026-12-21-v279-public-entry-and-read-only-demo_0-index.md docs/superpowers/plans/2026-12-21-v279-public-entry-and-read-only-demo_1-server-core.md docs/superpowers/plans/2026-12-11-v272-security-hardening_0-index.md docs/superpowers/plans/2026-12-11-v272-security-hardening_1-config-roles.md
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): v272 and v279 anchor their admin settings on a field that still exists (V280-26b)"
```

### Task V280-27: Remove the `ADMIN_REFRESHER` switch

**Model:** sonnet — one condition goes, but more than twenty test files pin it and a few admin tests rely on a state that can no longer happen.

The refresher service stays. Only its own switch goes: the admin pages read what the refresher stored whenever the
shared market-data layer is on. `MARKETDATA_LAYER` is the remaining way to turn that off, until V280-38 and V280-39
delete the request-time branches.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/core/marketdata/shared/admin_refresh.py` (`refresher_on`), `swingbot/refresher/loop.py` (comment), `scripts/dev/time_admin_routes.py`, `docker-compose.yml` (comment)
- Modify: `tests/test_config_v201_keys.py`, `tests/test_config_v280_keys.py`
- Modify: `tests/admin/conftest.py`, `tests/admin/test_admin_freshness.py`, `tests/admin/test_admin_layer_readers.py`, `tests/admin/test_api_v1_tape.py`
- Modify: `tests/admin_market/conftest.py`, `tests/admin_market/test_dashboard_market.py`, `tests/admin_market/test_market_updates.py`, `tests/admin_market/test_trades_market.py`
- Modify: `tests/admin_perf/test_calendar_day_conditional_audit.py`, `tests/admin_perf/test_trades_conditional_audit.py`
- Modify: `tests/admin_snapshots/golden_book.py`, `tests/admin_snapshots/test_file_producer_parity.py`, `tests/admin_snapshots/test_no_request_refresh_snapshot.py`, `tests/admin_snapshots/test_prebuilt_poll.py`, `tests/admin_snapshots/test_prebuilt_views.py`, `tests/admin_snapshots/test_risk_route.py`, `tests/admin_snapshots/test_snapshot_schedule.py`, `tests/admin_snapshots/test_sparkline_and_snapshot_route.py`
- Modify: `tests/db/test_file_publishers.py`, `tests/marketdata/test_fx_persisted.py`, `tests/refresher/test_admin_refresh_contract.py`, `tests/refresher/test_loop.py`, `tests/refresher/test_quote_cycle.py`, `tests/scanning/test_ops_watch.py`
- Modify: `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes (V280-14): `tests/admin_perf/test_production_mode_goldens.py`. Consumes (V280-26): `test_prebuilt_poll.py`
  with `test_the_refresher_off_polls_nothing`. If V280-26 was skipped, that test still has its `attr` parameter: replace
  only the `"ADMIN_REFRESHER"` entry with `"MARKETDATA_LAYER"`.
- Produces: `admin_refresh.refresher_on() -> bool` is `config.MARKETDATA_LAYER == "on"`; no caller changes.
  `tests/admin/conftest.py::_pin_admin_refresher_off` keeps its name and pins `MARKETDATA_LAYER` to `"off"`
  (`tests/admin_perf/conftest.py` imports it; V280-35b deletes it).

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-10-29-v201-instant-admin-page-loads_0-index.md
grep -n "ADMIN_REFRESHER" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def refresher_on(:swingbot/core/marketdata/shared/admin_refresh.py"
```

Open when: the plan file is listed; the read-back rows of `ADMIN_REFRESHER` **and** `MARKETDATA_LAYER` say `on`, no
rollback in 14 days, and the read-back is at most 3 days old (otherwise repeat V280-1's read-only read-back first); and
the newest commit that is not v280's was deployed at least 14 days ago. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-29 the newest was `ed8678e46` (11-03).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

Run: `python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py`
Expected: `0 failed`. Red: stop, the golden and `main` already disagree.

- [ ] **Step 3: Change the tests**

`tests/test_config_v280_keys.py`: add `"ADMIN_REFRESHER"` to `REMOVED`. It never had a `V280_DEFAULTS` row.

`tests/test_config_v201_keys.py`: delete the `"ADMIN_REFRESHER"` row of `V201_FIELDS` and
`test_kill_switch_is_on_off_and_a_typo_falls_back_to_off`. `test_fields_sit_together_after_the_tape_proxies` then checks
that `ADMIN_REFRESH_REGULAR_S` follows `TAPE_PROXY_SYMBOLS`.

`tests/refresher/test_admin_refresh_contract.py`, in place of `test_refresher_on_needs_both_flags`:

```python
@pytest.mark.parametrize("layer, on", [("on", True), ("count", False), ("off", False)])
def test_the_refresher_follows_the_shared_layer(monkeypatch, layer, on):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
    assert ar.refresher_on() is on
```

`tests/admin/conftest.py`:

```python
@pytest.fixture(autouse=True)
def _pin_admin_refresher_off(monkeypatch):
    """v201: the admin suite keeps covering the request-time paths; the
    refresher-on paths are tested in tests/admin_market/. v280: the refresher
    follows the shared layer, so the layer is what is pinned."""
    from swingbot import config
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
```

**Tests with the layer on and the refresher off.** Until now a test in `tests/admin/` that set only
`MARKETDATA_LAYER="on"` ran with the refresher pinned off, and it covers v171's request-time branches. Production can no
longer reach that state, but the branches exist until V280-38 and V280-39 delete them together with these tests. Until
then such a test says so by patching the function. In `layer_quotes` (`tests/admin/conftest.py`), directly after its
`MARKETDATA_LAYER` line:

```python
    # v280: the request-time branch behind the layer; V280-38/39 delete it and these tests.
    from swingbot.core.marketdata.shared import admin_refresh
    monkeypatch.setattr(admin_refresh, "refresher_on", lambda: False)
```

The same `setattr` line (with the import where the file lacks it) goes directly after the `MARKETDATA_LAYER="on"` line in:

- `tests/admin/test_admin_freshness.py`: `test_the_dashboard_summary_prices_at_the_dashboard_tier` and the `overlay`
  fixture;
- `tests/admin/test_api_v1_tape.py`: the `shared` fixture;
- `tests/admin_market/test_dashboard_market.py`: `test_refresher_off_restores_the_request_time_fetch`, where it replaces
  the `ADMIN_REFRESHER` pin.

In `tests/admin/test_admin_layer_readers.py` it is the first line of the body of
`test_chart_risk_and_watchlist_read_page_daily_when_on`; the `env` fixture needs none. The next test there becomes

```python
@pytest.mark.parametrize("refresher", [True, False])
def test_risk_bars_reads_page_daily_read_only_when_the_refresher_is_on(admin_app, env, monkeypatch, refresher):
    from swingbot.admin.api_v1 import risk
    from swingbot.core.marketdata.shared import admin_refresh
    monkeypatch.setattr(admin_refresh, "refresher_on", lambda: refresher)
    seen = []
    monkeypatch.setattr(freshness, "page_daily",
                        lambda t, period="2y", read_only=False: seen.append(read_only) or {})
    risk._risk_bars(["AAPL"])
    assert seen == [refresher]
```

**The switch used as a kill switch** becomes the layer:

`tests/marketdata/test_fx_persisted.py`:

```python
@pytest.mark.parametrize("layer, fetch", [("on", False), ("off", True)])
def test_money_wrapper_passes_fetch_from_the_kill_switch(monkeypatch, layer, fetch):
    from swingbot.admin.api_v1 import money
    monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
    seen = []
    monkeypatch.setattr(fx_convert, "to_account_currency",
                        lambda rows, *, account=None, fetch=True: seen.append(fetch) or rows)
    money.to_account_currency([])
    assert seen == [fetch]
```

`tests/admin_perf/test_calendar_day_conditional_audit.py::test_the_day_converts_with_a_fetch_flag_that_follows_the_refresher`,
in place of the `MARKETDATA_LAYER` line and the loop:

```python
    for layer in ("off", "on"):
        monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
        money.to_account_currency([])
```

`tests/refresher/test_loop.py`:

```python
def test_kill_switch_idles_the_cycle_but_keeps_the_heartbeat(env, monkeypatch):
    monkeypatch.setattr(loop.config, "MARKETDATA_LAYER", "off")
```

(no `parametrize`; the rest of the body stays), and in `test_flipping_the_kill_switch_back_on_resumes_the_steps` the
`ADMIN_REFRESHER` `"off"` line pins `MARKETDATA_LAYER` instead, while its `"on"` line goes (the layer's own `"on"` line
follows it).

`tests/admin_snapshots/test_prebuilt_views.py`, in place of `test_with_the_refresher_off_no_view_reads_bars` and its
`parametrize`: the same test without the `attr` parameter, with `monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")`.

| `ADMIN_REFRESHER` `"off"` becomes `MARKETDATA_LAYER` `"off"` in |
|---|
| `tests/admin_market/test_market_updates.py`: `test_heartbeat_not_stalled_when_the_refresher_is_off`, `test_health_reports_off_when_the_flag_is_off` |
| `tests/admin_snapshots/test_prebuilt_poll.py`: `test_the_refresher_off_polls_nothing` |
| `tests/admin_snapshots/test_snapshot_schedule.py`: `test_refresher_off_skips_the_step` |
| `tests/admin_snapshots/test_sparkline_and_snapshot_route.py`: the two `test_kill_switch_off_…` tests |
| `tests/scanning/test_ops_watch.py`: `test_the_tick_reads_nothing_with_the_refresher_off` |
| `tests/admin_snapshots/test_file_producer_parity.py`: the assertion in `same_currency` reads `config.MARKETDATA_LAYER == "off"` |

**Pins that stand next to a `MARKETDATA_LAYER` pin** are deleted: `refresher_on` and `on_client`
(`tests/admin_market/conftest.py`), `phase_clock` (`test_market_updates.py`), `test_refresher_off_keeps_the_now_stamp`
(`test_trades_market.py`), `refresher_on` (`test_trades_conditional_audit.py`), the loop entry in `golden_book.py`,
`test_no_request_refresh_snapshot.py`, `env` (`test_prebuilt_poll.py`; its loop had only this pin and the layer's, so it
becomes the one line `monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")`), `on` (`test_prebuilt_views.py`),
`test_risk_route.py`, `env` (`test_snapshot_schedule.py`), `snapshot_rows` (`test_sparkline_and_snapshot_route.py`),
`tests/db/test_file_publishers.py`, `test_risk_weights_never_fetch_with_the_refresher_on` (`test_fx_persisted.py`),
`env` (`tests/refresher/test_loop.py`), `tests/refresher/test_quote_cycle.py` and `held` (`tests/scanning/test_ops_watch.py`).
Comments beside them: `# refresher_on() needs both` goes (twice); in `test_file_publishers.py`
`the ADMIN_REFRESHER / MARKETDATA_LAYER kill switch` becomes `the MARKETDATA_LAYER kill switch`.

None of the changed or deleted tests is in `tests/.audit-keep.toml` or the protected inventory (checked 2026-12-29), so
no row goes. Then:

Run: `git grep -n "ADMIN_REFRESHER" -- tests`
Expected: `tests/test_config_v280_keys.py`, `tests/parity.py` and the parity tests' `GUARDS`. No `setattr`.

Run: `git grep -n '"MARKETDATA_LAYER", "on"' -- tests/admin`
Expected: `conftest.py`, `test_admin_freshness.py` (2), `test_admin_layer_readers.py` (2) and `test_api_v1_tape.py`. Any
other hit is a test added since 2026-12-29: decide for it whether it means the refresher on, or needs the seam above.

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`
Expected: FAIL, `test_a_removed_switch_is_gone[ADMIN_REFRESHER]`: the key is still in the schema.

- [ ] **Step 4: Remove the switch from the code**

`swingbot/core/marketdata/shared/admin_refresh.py`:

```python
def refresher_on() -> bool:
    """The admin pages read what the refresher stored whenever the shared layer is on."""
    return config.MARKETDATA_LAYER == "on"
```

`swingbot/refresher/loop.py`, the comment in `run_cycle`: `Kill switch (ADMIN_REFRESHER / MARKETDATA_LAYER off)` becomes
`Kill switch (MARKETDATA_LAYER not on)`.

`scripts/dev/time_admin_routes.py`: `config.ADMIN_REFRESHER = config.MARKETDATA_LAYER = "on"` becomes
`config.MARKETDATA_LAYER = "on"`, and in the report text `` `ADMIN_REFRESHER=on` `` becomes `` `MARKETDATA_LAYER=on` ``.

`docker-compose.yml`, the comment on the `refresher` service: `Kill switch: ADMIN_REFRESHER=off` becomes
`Kill switch: MARKETDATA_LAYER=off`. A comment only: the service definition does not change.

`swingbot/config.py`: delete the whole `Field("ADMIN_REFRESHER", …)` call and its `_MODE_VALUES` line. The comment
`# v201: admin market refresher (compose service "refresher").` stays above the cadence knobs. There is no
`_MODE_FALLBACK` entry.

`.env.example`: delete `ADMIN_REFRESHER=on`; the v201 comment above it stays.

- [ ] **Step 5: Documentation**

`docs/deploy/DEPLOY_HETZNER.md`:

- § Settings removed by v280, one row:

```markdown
| `ADMIN_REFRESHER` | `on` | V280-27 |
```

- the refresher section: `and `.env` needs no edit` / ``(`ADMIN_REFRESHER` defaults to `on`).`` becomes
  `and `.env` needs no edit.` The kill-switch bullet starts

```markdown
- Kill switch: the refresher has none of its own since v280; it follows
  `MARKETDATA_LAYER`. `python3 scripts/ops/env_set.py MARKETDATA_LAYER off`, then
  `docker compose kill -s HUP bot` and `docker compose restart admin refresher`,
  turns the shared layer off for the bot as well, so for a fault in the
  refresher alone roll the image back instead. The admin pages go back to
```

  and continues with today's text (`request-time fetching as before v201, …`), without the sentence
  `` `MARKETDATA_LAYER=off` does the same. ``
- the v208 benchmark text: ``With `ADMIN_REFRESHER=off` the tab says`` becomes `With the refresher off the tab says`.

No guide chapter, skill, `docs/claude/` file or `AGENTS.md` line names the key (checked 2026-12-29).

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py suite admin-perf
python scripts/dev/testrun.py suite admin-snapshots
python scripts/dev/testrun.py suite refresher
for f in test_dashboard_market test_market_updates test_trades_market; do python scripts/dev/testrun.py file tests/admin_market/$f.py; done
for f in test_admin_freshness test_admin_layer_readers test_api_v1_tape test_api_quote_fields; do python scripts/dev/testrun.py file tests/admin/$f.py; done
python scripts/dev/testrun.py changed
python scripts/dev/testrun.py file tests/db/test_file_publishers.py
python scripts/dev/testrun.py file tests/marketdata/test_fx_persisted.py
python scripts/dev/testrun.py file tests/scanning/test_ops_watch.py
python scripts/dev/testrun.py file tests/test_config_v201_keys.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "ADMIN_REFRESHER" -- . ':!docs/superpowers'
```

`changed` is here because the autouse pin reaches every admin test. If it widens to the full suite, stop it and run
`suite admin` and `suite admin-core` instead; the full run is CI's.

Expected: every run `0 failed`; the gate passes; `git status` lists no golden and no parity test. The grep hits the
`DEPLOY_HETZNER.md` row, `tests/test_config_v280_keys.py`, `tests/parity.py` and the `GUARDS` tuples.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/marketdata/shared/admin_refresh.py swingbot/refresher/loop.py scripts/dev/time_admin_routes.py docker-compose.yml tests/test_config_v201_keys.py tests/test_config_v280_keys.py tests/admin tests/admin_market tests/admin_perf tests/admin_snapshots tests/db/test_file_publishers.py tests/marketdata/test_fx_persisted.py tests/refresher tests/scanning/test_ops_watch.py docs/deploy/DEPLOY_HETZNER.md
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the admin refresher follows the shared layer; ADMIN_REFRESHER removed (V280-27)"
```
