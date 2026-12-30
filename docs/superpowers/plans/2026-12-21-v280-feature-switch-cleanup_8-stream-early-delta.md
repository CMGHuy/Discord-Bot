# v280 — Feature-switch cleanup — Part 8: stream, early post and daily delta

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: Group 2 starts. V280-31 removes `STREAM_MONITOR`, V280-32 removes `ALERT_EARLY_POST` and its
coupling to `ALERT_SIMPLE_FIRST`. V280-33 gives the test suite the seam it needs, and V280-33b removes
`DAILY_DELTA_FETCH` with the old crawl. Production runs the kept branch of all three today, so nothing a user sees
changes.

Order: V280-31 → V280-32 → V280-33 → V280-33b; all edit `tests/conftest.py`, three of them `swingbot/config.py`. A
skipped task never blocks the next one, except that V280-33b needs V280-33.

Rules for every task here:

- **Release A first.** The index's `## Handoff` holds a paragraph `**Release A (V280-30):**` with a first full session
  read back. Without it no task of this part starts.
- **Step 1 is the eligibility gate** (index § Eligibility gate). Closed gate: no edit. Add one line under the index's
  `### Skipped removals`, commit only that line, and go to the next task:

  ```markdown
  - `<KEY>` (V280-<n>): check <1|2|3> failed -- <what was found>; earliest <YYYY-MM-DD>.
  ```

- **The parity tests and their goldens run unedited.** They are green before the first edit and green after the last
  one. A red parity test after the edit means the code is wrong. `git status --short` shows no golden and no
  `test_*parity*.py`. One exception: V280-33, which touches no product code, adds one marker line to
  `tests/marketdata/test_fetch_parity.py`.
- **Code is quoted as of 2026-12-30.** v281 and parts 1 to 7 land first, so find every anchor by its text. When a quoted
  line differs only by one of their edits, keep their text and take out the switch.
- **Production's `.env` keeps the key.** No task edits it and no task needs a production step. The loader ignores a key
  that is not in the schema (part 1, V280-2), and an image rollback still finds it.
- **`tests/parity.py` keeps its row** for a removed switch and the `GUARDS` tuples of the parity tests stay. The closing
  grep hits both; a hit under `swingbot/`, `scripts/` or `frontend/` is a leftover.
- **`AGENTS.md` never grows** (126 bytes left under its 32,768-byte cap, counted with LF line endings).
- **Database.** Files under `tests/planning/`, `tests/scanning/`, `tests/commands/` and `tests/marketdata/` that log
  trades or ask for the stop flag use the shared `swing-db` container. Run `/replicate-prod-db` once per session first
  and one pytest process at a time per checkout. Never create a container, never print a database URL.

# Phase 17 — The stream and early posting have no switch

### Task V280-31: Remove `STREAM_MONITOR`

**Model:** sonnet — two one-line conditions; what stays is the role check that keeps a second socket off the account.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/commands/scanning/stream_monitor.py` (`_active`, `stream_wake`), `swingbot/core/marketdata/stream_watch.py` (`_enabled_from_config`, module docstring)
- Modify: `tests/conftest.py`, `tests/commands/test_stream_monitor.py`, `tests/marketdata/test_stream_watcher_conn.py`, `tests/test_config_v263_keys.py`, `tests/test_config_v280_keys.py`
- Modify: `docs/deploy/DEPLOY_HETZNER.md`, `docs/claude/known-traps.md`, `docs/claude/architecture.md`, `AGENTS.md`

**Interfaces:**
- Consumes (V280-12b): `tests/commands/test_stream_tape_parity.py` and its golden. Consumes (V280-22):
  `tests/test_config_v280_keys.py::REMOVED`.
- Produces: `stream_monitor._active() -> bool` and `stream_watch._enabled_from_config() -> bool`, both
  `config.PROCESS_ROLE == "bot"`.

The role is checked in two places on purpose: the loop never starts a watcher outside the bot, and a watcher started
any other way still opens no socket. Both stay. Missing Alpaca keys and closed hours still keep the socket shut
(`StreamWatcher._gate`), and the 60 s poll stays the backstop.

- [ ] **Step 1: Eligibility gate**

```bash
date -u +%F
grep -n "Release A (V280-30)" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
ls docs/superpowers/plans/implemented/2026-12-03-v263-alert-and-exit-latency_0-index.md
grep -n "STREAM_MONITOR" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def _active(:swingbot/commands/scanning/stream_monitor.py"
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def _enabled_from_config(:swingbot/core/marketdata/stream_watch.py"
```

Open when: the date is 2026-12-31 or later (v263 closed on 2026-12-17); release A has its session read-back; the plan
file is listed; the read-back row says `on`, no rollback in 14 days, read-back at most 3 days old (otherwise repeat
V280-1's read-only read-back first); and the newest commit that is not v280's was deployed at least 14 days ago. Its
release is the first line of `git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy
time is in the read-back's deploy list. On 2026-12-30 the newest were `80a8d3dc7` and `973a95dfd` (both 12-11).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
git grep -n "STREAM_MONITOR" -- swingbot scripts bot.py admin_ui.py
```

Expected: `0 failed`. The grep shows `config.py` (the field and its `_MODE_VALUES` row), two lines in
`stream_monitor.py` and one in `stream_watch.py`. Another reader: stop, `BLOCKED`.

- [ ] **Step 3: Change the tests**

`tests/test_config_v280_keys.py`: delete the `"STREAM_MONITOR": "on",` row of `V280_DEFAULTS` and add
`"STREAM_MONITOR"` to `REMOVED`.

`tests/commands/test_stream_monitor.py`: in the `loop_env` fixture delete
`monkeypatch.setattr(config, "STREAM_MONITOR", "on")`, and `test_nothing_runs_unless_on_in_the_bot_container` becomes

```python
@pytest.mark.parametrize("role", ["local", "admin", "refresher"])
def test_nothing_runs_outside_the_bot_container(loop_env, monkeypatch, role):
    monkeypatch.setattr(config, "PROCESS_ROLE", role)
    monkeypatch.setattr(stream_monitor.stream_watch, "get_watcher",
                        lambda: pytest.fail("the watcher was touched while inactive"))
    _tick()
    assert loop_env.passes == []
```

`tests/marketdata/test_stream_watcher_conn.py::test_no_connection_without_bot_role` becomes

```python
def test_no_connection_without_bot_role(monkeypatch, emitted):
    async def no_socket(url):
        raise AssertionError("a test must never open a socket")

    monkeypatch.setattr(sw, "_ws_connect", no_socket)
    monkeypatch.setattr(config, "PROCESS_ROLE", "local")      # dev box with production's .env
    w = StreamWatcher(sleep=Sleeps(), in_window=lambda: True, credentials=lambda: ("K", "S"))
    _run(w, 1)
    assert w._sleep.calls == [sw.RESYNC_S] and emitted == []
    assert sw._enabled_from_config() is False
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot")
    assert sw._enabled_from_config() is True
```

`tests/test_config_v263_keys.py`: the docstring starts `"""v263: the early-post switch and the heat reserve`; delete the
`STREAM_MONITOR` row of `V263_FIELDS`, take it out of the `parametrize` list of
`test_switch_is_off_or_on_and_a_typo_falls_back_to_off`, and delete `assert config.STREAM_MONITOR in ("off", "on")`.

`tests/conftest.py::_pin_dotenv_settings`: the loop over `("STREAM_MONITOR", "ALERT_EARLY_POST", "MARKETDATA_ASYNC")` (as
V280-18 leaves it) loses its first entry. No test needs the pin: outside the bot container `PROCESS_ROLE` is `local`, and
the same fixture empties the Alpaca keys.

None of the changed tests is named in `tests/.audit-keep.toml` or in the protected inventory (checked 2026-12-30).

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`
Expected: FAIL on `test_a_removed_switch_is_gone[STREAM_MONITOR]`. The two stream files pass or fail here with the
machine's own `.env` value, because nothing pins it any more; Step 4 ends that.

- [ ] **Step 4: Remove the switch from the code**

`swingbot/commands/scanning/stream_monitor.py`:

```python
def _active() -> bool:
    """The bot container only: Alpaca allows one trade stream per account."""
    return config.PROCESS_ROLE == "bot"
```

and in `stream_wake`'s docstring `Does nothing unless` / `STREAM_MONITOR=on in the bot container. Never raises:` becomes
`Does nothing outside the` / `bot container. Never raises:`.

`swingbot/core/marketdata/stream_watch.py`:

```python
def _enabled_from_config() -> bool:
    """One trade stream per Alpaca account: the bot container holds it."""
    return config.PROCESS_ROLE == "bot"
```

and in the module docstring `a session/config gate re-checked every` becomes `a session and container gate re-checked every`.

`swingbot/config.py`: delete the whole `Field("STREAM_MONITOR", …)` call and the `"STREAM_MONITOR": ("off", "on"),` row
of `_MODE_VALUES`. It has no `_MODE_FALLBACK` entry.

`.env.example`: replace the three comment lines above the key and `STREAM_MONITOR=on` with

```text
# The bot container holds the account's one Alpaca trade stream (v263). A second bot container needs keys of its
# own, or empty ones: Alpaca refuses a second stream on the same account.
```

- [ ] **Step 5: Documentation**

- `docs/deploy/DEPLOY_HETZNER.md` § v263 early alerts and stream monitor rollout: the key's row is history and stays;
  append `; switch removed in v280 (V280-31)` to its last cell. In the paragraph below the table,
  ``One switch per weekday session, in order: `ALERT_EARLY_POST` (V263-22), then `STREAM_MONITOR` (V263-23). Set and unset
  each through `mirror-prod`:`` becomes ``Set and unset `ALERT_EARLY_POST` through `mirror-prod`:``, and
  `Both switches are hot-reloadable.` becomes `It is hot-reloadable.` In "Rollback" replace V280-8's text from
  `Both switches default to` to the end of the paragraph with

```text
`ALERT_EARLY_POST` defaults to `on` since v280. The stream has no switch any
more: its way back is an image rollback, and
the 60 s poll covers every symbol whenever the socket is down. Alpaca allows
one stream socket per account. A bot started outside compose never connects
(`PROCESS_ROLE`), but a second compose `bot` container on the same Alpaca keys
would: give it keys of its own, or leave `ALPACA_API_KEY_ID` empty in its `.env`.
```

- same file, § v262, the "On." step: `` whatever `ALERT_EARLY_POST` and `` / `` `STREAM_MONITOR` say. `` becomes
  `` whatever `ALERT_EARLY_POST` says. ``.
- same file, § Settings removed by v280, one row:

```markdown
| `STREAM_MONITOR` | `on` | V280-31 |
```

- `docs/claude/known-traps.md` § Early alert path and the stream monitor: the "One Alpaca websocket per account" bullet
  becomes

```markdown
- **One Alpaca websocket per account.** Dev and production share the `.env`
  keys. The watcher connects only when `config.PROCESS_ROLE == "bot"`; since
  v280 no setting turns it off, so a second compose `bot` container needs other
  Alpaca keys or none. Never gate it on a raw environment read, and never open a
  socket in a test (inject `connect=`).
```

  and in the last bullet `` whatever `ALERT_EARLY_POST` and `STREAM_MONITOR` say.** `` becomes
  `` whatever `ALERT_EARLY_POST` says.** ``.
- same file, V280-8's section "… fetch and posting switches default on, the test suite pins them off (v280)": take the
  key out of the list and lower the heading's number by one.
- `docs/claude/architecture.md` § "Early alerts and the stream monitor (v263)": ``Two switches, both `off` by default and
  both hot-reloadable. With `ALERT_EARLY_POST=on`, only the`` becomes ``With `ALERT_EARLY_POST=on` (the default,
  hot-reloadable), only the``; ``With `STREAM_MONITOR=on` in the bot container only (`config.PROCESS_ROLE == "bot"`),``
  becomes ``In the bot container only (`config.PROCESS_ROLE == "bot"`),``.
- `AGENTS.md`, the `known-traps.md` bullet: ``v263 `ALERT_EARLY_POST`/`STREAM_MONITOR` (`` becomes
  ``v263 `ALERT_EARLY_POST` and the stream (`` (two bytes shorter).

`docs/deploy/LIFECYCLE_NOTIFICATIONS.md` does not name this key; V280-32 edits that file.

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/commands/test_stream_monitor.py
python scripts/dev/testrun.py file tests/marketdata/test_stream_watcher_conn.py
python scripts/dev/testrun.py file tests/marketdata/test_stream_watch.py
python scripts/dev/testrun.py file tests/test_config_v263_keys.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "STREAM_MONITOR" -- . ':!docs/superpowers'
```

Expected: `0 failed` everywhere; the gate passes; no golden and no parity test in `git status`. The grep hits two lines
of `DEPLOY_HETZNER.md` (the v263 history row and the v280 row), `tests/test_config_v280_keys.py`, `tests/parity.py` and
the `GUARDS` of `tests/commands/test_stream_tape_parity.py`.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/commands/scanning/stream_monitor.py swingbot/core/marketdata/stream_watch.py tests/conftest.py tests/commands/test_stream_monitor.py tests/marketdata/test_stream_watcher_conn.py tests/test_config_v263_keys.py tests/test_config_v280_keys.py docs/deploy/DEPLOY_HETZNER.md docs/claude/known-traps.md docs/claude/architecture.md AGENTS.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the bot container always streams its open and pending symbols; STREAM_MONITOR removed (V280-31)"
```

### Task V280-32: Remove `ALERT_EARLY_POST` and its coupling

**Model:** sonnet — one condition and a warning go; the end-of-scan path beside them serves four other callers and must stay.

**Files:**
- Modify: `swingbot/config.py` (the field; `warn_simple_first_without_early` and its call in `_apply_env`; the help of `ALERT_SIMPLE_FIRST` and `HEAT_EARLY_RESERVE_PCT`), `.env.example`
- Modify: `swingbot/core/scanning/scan_run.py` (`_early_reserve_cap`, `_sync_run_scan` docstring), `swingbot/commands/scanning/loops.py` (`_run_scan_posting_partial` docstring)
- Modify: `tests/conftest.py`, `tests/scanning/test_early_post_scan.py`, `tests/test_config_v259_keys.py`, `tests/test_config_v263_keys.py`, `tests/test_config_v273_keys.py`, `tests/test_config_v280_keys.py`
- Modify: `docs/deploy/DEPLOY_HETZNER.md`, `docs/deploy/LIFECYCLE_NOTIFICATIONS.md`, `docs/claude/known-traps.md`, `docs/claude/architecture.md`, `AGENTS.md`, `docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md` (one Handoff line, only while v273 is open)

**Interfaces:**
- Consumes (V280-12): `tests/scanning/test_posting_parity.py` and its golden. Consumes (V280-22): `REMOVED`.
- Produces: `scan_run._early_reserve_cap(early_post_wake) -> float | None`, None only without a wake. Field order:
  `ALERT_SIMPLE_FIRST` follows `HEALTH_ALERT_AFTER_FAILURES`.

What decides early posting after this task is the caller alone: `_scan_and_send` hands the scan a waker, everybody else
does not. The end-of-scan path therefore stays for the admin's scan, `!check`, `/scan` and the recap, and every
early scan still runs it for its held items. `ALERT_SIMPLE_FIRST` keeps its value, its default (`off`) and its code:
only the text that says it needs the removed switch goes. `HEAT_EARLY_RESERVE_PCT` stays a setting.

- [ ] **Step 1: Eligibility gate**

```bash
date -u +%F
grep -n "Release A (V280-30)" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
ls docs/superpowers/plans/implemented/2026-12-03-v263-alert-and-exit-latency_0-index.md
grep -n "ALERT_EARLY_POST" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def _early_reserve_cap(:swingbot/core/scanning/scan_run.py"
```

Open when: the date is 2026-12-31 or later; release A has its session read-back; the plan file is listed; the read-back
row says `on`, no rollback in 14 days, read-back at most 3 days old (otherwise repeat it first); and the newest commit
that is not v280's was deployed at least 14 days ago. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-30 the newest was `957e6891e` (12-11).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
git grep -nE "ALERT_EARLY_POST|warn_simple_first_without_early" -- swingbot scripts bot.py admin_ui.py
```

Expected: `0 failed`. The grep shows `config.py` (the field, its `_MODE_VALUES` row, two help texts, the warning
function and its call), `scan_run.py` (the condition and a docstring) and one docstring in `loops.py`. Another reader:
stop, `BLOCKED`.

- [ ] **Step 3: Change the tests**

`tests/scanning/test_early_post_scan.py`: in the `early` fixture delete
`monkeypatch.setattr(config, "ALERT_EARLY_POST", "on")` and in its docstring `the switch on, `.
`test_a_wake_with_the_switch_off_is_the_end_of_scan_path` and
`test_the_switch_is_read_once_right_after_the_reload` are replaced, each in its place, by

```python
def test_only_a_waker_turns_early_posting_on(monkeypatch):
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
    monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", 25.0)
    assert scan_run._early_reserve_cap(None) is None
    assert scan_run._early_reserve_cap(lambda: None) == pytest.approx(4.5)
```

```python
def test_the_reserve_is_read_once_right_after_the_reload(early, outbox, monkeypatch):
    def reload():
        monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", 40.0)
        return {}

    monkeypatch.setattr(scan_run, "_reload_config_before_scan", reload)
    caps, real = [], scan_run._build_alert

    def flip(item, ap, requote):
        monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", 0.0)   # a SIGHUP mid-scan
        caps.append(ap.reserve_cap_pct)
        return real(item, ap, requote)

    monkeypatch.setattr(scan_run, "_build_alert", flip)
    _run(lambda: None)
    assert caps == [pytest.approx(60.0)] and len(outbox["stub"]) == 1    # 100 x (1 - 40 %)
```

`tests/test_config_v273_keys.py`:

- `V273_FIELDS["ALERT_SIMPLE_FIRST"]`: the anchor becomes `"HEALTH_ALERT_AFTER_FAILURES"`; `_ENV_KEYS` loses
  `"ALERT_EARLY_POST"`; the module docstring ends `and the full-hold floor (spec § Configuration, § Three-phase outbox)."""`.
- `test_the_v263_anchor_order_is_unchanged` becomes

```python
def test_the_intraday_trio_follows_the_v273_keys():
    attrs = [f.attr for f in config.FIELDS]
    assert attrs[attrs.index("CHART_RENDER_TIMEOUT_S") + 1] == "INTRADAY_TREND_MODE"
```

- `test_the_env_example_keys_follow_alert_early_post_in_order` becomes
  `test_the_env_example_keys_follow_the_health_alert_key_in_order`, with `"HEALTH_ALERT_AFTER_FAILURES"` as the first key
  of its tuple.
- the section `# --- simple-first without early post ---` goes with its three tests
  (`test_simple_first_alone_warns_once_per_load`, `test_no_warning_for_a_coherent_pair`,
  `test_the_warning_helper_answers_whether_it_warned`). In its place:

```python
def test_simple_first_no_longer_warns_about_a_removed_switch(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_SIMPLE_FIRST="on")
    assert "ALERT_SIMPLE_FIRST" not in caplog.text and config.ALERT_SIMPLE_FIRST == "on"
    assert "ALERT_EARLY_POST" not in _field("ALERT_SIMPLE_FIRST").help
```

`tests/test_config_v259_keys.py::test_the_three_sit_together_after_the_alert_keys_and_close_the_section`: the comment and
the first assertion become

```python
    # v273's four keys (test_config_v273_keys.py) sit between the health alert and this trio.
    attrs = [f.attr for f in config.FIELDS]
    at = attrs.index(MODE)
    assert attrs[at - 5:at] == ["HEALTH_ALERT_AFTER_FAILURES", "ALERT_SIMPLE_FIRST", "ALERT_FULL_HOLD_S",
                                "CHART_RENDER_PROCESS", "CHART_RENDER_TIMEOUT_S"]
```

`tests/test_config_v263_keys.py`: the docstring becomes `"""v263: the heat reserve (spec § Heat reserve)."""`; delete the
key's row of `V263_FIELDS`, the whole test `test_switch_is_off_or_on_and_a_typo_falls_back_to_off`, and
`assert config.ALERT_EARLY_POST in ("off", "on")`.

`tests/test_config_v280_keys.py`: delete the `"ALERT_EARLY_POST": "on",` row of `V280_DEFAULTS`, add the key to `REMOVED`.
`UNMOVED["ALERT_SIMPLE_FIRST"]` stays `"off"`.

`tests/conftest.py::_pin_dotenv_settings`: the loop V280-31 left with two entries becomes
`monkeypatch.setattr(config, "MARKETDATA_ASYNC", "off")` (if V280-31 was skipped, the loop keeps `STREAM_MONITOR` and
`MARKETDATA_ASYNC`). No other test depends on the pin: the only test files that hand the real scan a waker are
`test_early_post_scan.py`, `test_early_post_scenarios.py` and `test_posting_parity.py`; the files under
`tests/commands/` stub `run_scan`.

None of the changed tests is named in `tests/.audit-keep.toml` or in the protected inventory (checked 2026-12-30).

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`, then
`python scripts/dev/testrun.py file tests/test_config_v273_keys.py`
Expected: FAIL on `test_a_removed_switch_is_gone[ALERT_EARLY_POST]`; in the second file on
`test_field_sits_directly_after_its_anchor[ALERT_SIMPLE_FIRST]` and on the new warning test.

- [ ] **Step 4: Remove the switch from the code**

`swingbot/core/scanning/scan_run.py`:

```python
def _early_reserve_cap(early_post_wake) -> float | None:
    """The reduced heat cap (% of balance) of an early-post scan, or None for
    the end-of-scan path: a scan without a waker. Read once per scan, right
    after the config reload."""
    if early_post_wake is None:
        return None
    return config.PORTFOLIO_HEAT_CAP_PCT * (1.0 - config.HEAT_EARLY_RESERVE_PCT / 100.0)
```

In `_sync_run_scan` the last paragraph of the docstring becomes

```text
    `early_post_wake` (v263) is the scheduled tick's waker for the outbox
    delivery side. With it, alerts post through the outbox while the analysis
    runs; None keeps the end-of-scan path.
```

and the comment on `reserve_cap = _early_reserve_cap(early_post_wake)` becomes `# v263: read once per scan`.

`swingbot/commands/scanning/loops.py`, in the docstring of `_run_scan_posting_partial`:

```text
    v263: only `_scan_and_send` turns `early_post` on, handing the scan a
    waker bound to this tick's loop; a scan with a waker posts early. The
    admin-UI scan, !check / /scan and the recap leave it off and stay on the
    end-of-scan path. Early alerts never ride a halt, so the re-post below
    cannot post one twice; it sends at most the MAX_ALERTS_PER_SCAN slots
    they left.
```

`swingbot/config.py`: delete the whole `Field("ALERT_EARLY_POST", …)` call, its `_MODE_VALUES` row, the function
`warn_simple_first_without_early` and its call at the end of `_apply_env`. Two help texts, nothing else of these fields:

```python
    Field("ALERT_SIMPLE_FIRST", "ALERT_SIMPLE_FIRST", "Scanning & Session",
          "Post the simple alert before the chart", type="select", default="off",
          options=["off", "on"],
          help="v273. For the alerts the scheduled scan posts while it runs. 'on' = once the plan is "
               "stored and the paper trade logged, the simple alert posts at once; the full alert with "
               "its chart follows from the same stored plan, silent. A full part not filled within "
               "ALERT_FULL_HOLD_S posts the plan's fallback embed without a chart. Read once per scan."),
```

```python
          help="v263. Alerts the scheduled scan posts while it runs may fill portfolio heat only up to the "
               "cap minus this share of it (25 = early posts stop at 75 % of PORTFOLIO_HEAT_CAP_PCT). A plan "
               "that would dip into the reserve is held and decided best-first at scan end. Clamped to "
               "0-90."),
```

`.env.example`: delete the two comment lines above the key and `ALERT_EARLY_POST=on`. The comment above
`ALERT_SIMPLE_FIRST=off` becomes

```text
# v273: 'on' posts the simple alert of a scheduled scan as soon as the plan is stored and the
# paper trade logged; the full alert with its chart follows silently from the same stored plan.
# Read once per scan.
```

and the one above `HEAT_EARLY_RESERVE_PCT=25` becomes
`# v263: the scheduled scan's early posts stop at (cap minus this % of it); clamped 0-90.`

- [ ] **Step 5: Documentation**

`docs/deploy/DEPLOY_HETZNER.md`:

- § v263: the key's table row is history and stays; append `; switch removed in v280 (V280-32)` to its last cell. The
  whole paragraph with the `env_set.py ALERT_EARLY_POST` command becomes
  ``Both switches went on one weekday session apart, early posting first (V263-22, V263-23).`` The "Rollback" paragraph
  becomes, up to the sentence `Alpaca allows one stream socket per account.` and what follows it, which stay:

```text
Rollback: by image only ([Rolling back](#rolling-back)); both switches are
gone since v280. Go no further back than the v263 release: older images block
the queue's `alert` rows as `malformed_payload` (LIFECYCLE_NOTIFICATIONS.md
§ Rollback). The 60 s poll covers every symbol whenever the socket is down.
```

  If V280-31 was skipped, write `early posting has no switch since v280` and keep V280-8's sentences about the stream.
- § v262, the "On." step: delete `` , whatever `ALERT_EARLY_POST` says `` (as V280-31 leaves it).
- § v273: delete the sentence that starts `` `ALERT_SIMPLE_FIRST=on` needs `ALERT_EARLY_POST=on`; `` and ends
  `posts as before.` In "Session read-back", "Config", take `c.ALERT_EARLY_POST, ` out of the
  one-line script: on the new image that name raises `AttributeError`.
- § Settings removed by v280, one row:

```markdown
| `ALERT_EARLY_POST` | `on` | V280-32 |
```

`docs/deploy/LIFECYCLE_NOTIFICATIONS.md`:

- § Alert rows (v263): ``With `ALERT_EARLY_POST=on`, the scheduled scan writes`` → `The scheduled scan writes`.
- § Alert rows with simple-first: `` (and `ALERT_EARLY_POST=on`) `` goes.
- § Rollback, "v263 `alert` rows": the sentence that starts `To stop new rows, set` becomes
  `To stop new rows, pause scanning (admin System page, or !pause): early posting has no switch since v280. Rows already
  queued are still delivered by this release.`

`docs/claude/known-traps.md`:

- § Early alert path: the bullet ``**`ALERT_EARLY_POST=off` is byte-identical to the pre-v263 scan …`` becomes

```markdown
- **One alert body, two orders.** A scan with a waker (the scheduled tick)
  labels heat, cluster and kill before it stores the plan, so a held plan
  writes nothing. A scan without one (admin scan, `!check`, `/scan`, recap, and
  the end pass over held items) logs the trade first and labels after. Neither
  counts the candidate's own row twice (v267).
  `tests/scanning/test_build_alert_checks.py` pins both. The waker is the only
  thing that decides; since v280 no setting does.
```

- in the last bullet of that section `` (V263-20), whatever `ALERT_EARLY_POST` says.** `` becomes `(V263-20).**`.
- V280-8's section "… fetch and posting switches default on, the test suite pins them off (v280)": take the key out of
  the list and lower the heading's number by one.

`docs/claude/architecture.md` § "Early alerts and the stream monitor (v263)": ``With `ALERT_EARLY_POST=on` (the default,
hot-reloadable), only the`` becomes `Only the`, and `The switch is read once per scan,` becomes
`The heat reserve is read once per scan,`.

`AGENTS.md`, the `known-traps.md` bullet: ``v263 `ALERT_EARLY_POST` and the stream (no alert withdrawal; v280: tests pin
off;`` becomes `v263 early posts and the stream (no alert withdrawal;` (shorter).

v273's rollout is still open (V273-18 waits for the partner). If `ls
docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md` still finds it, add one line at the end of its
`## Handoff`:

```markdown
- v280 V280-32: `ALERT_EARLY_POST` is gone from `config`, and `warn_simple_first_without_early` with it. The config
  read-back commands of V273-17 and V273-18 (part 5) must drop `c.ALERT_EARLY_POST`, or they end in `AttributeError`.
```

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py
python scripts/dev/testrun.py file tests/scanning/test_early_post_scenarios.py
python scripts/dev/testrun.py file tests/scanning/test_build_alert_checks.py
python scripts/dev/testrun.py file tests/commands/test_early_post_loops.py
python scripts/dev/testrun.py file tests/commands/test_store_write_halt.py
python scripts/dev/testrun.py file tests/test_config_v259_keys.py
python scripts/dev/testrun.py file tests/test_config_v263_keys.py
python scripts/dev/testrun.py file tests/test_config_v273_keys.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -nE "ALERT_EARLY_POST|warn_simple_first_without_early" -- . ':!docs/superpowers'
```

Expected: `0 failed` everywhere; the gate passes; no golden and no parity test in `git status`. The grep hits history in
`DEPLOY_HETZNER.md` § v263 (the table row and the two notes on the V263-22 verdict), the v280 row there,
`tests/test_config_v280_keys.py`, the new assertion in `tests/test_config_v273_keys.py`, `tests/parity.py`,
`tests/dev/test_parity_helper.py` (its example of a removed switch) and the `GUARDS` of `test_posting_parity.py`.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/scanning/scan_run.py swingbot/commands/scanning/loops.py tests/conftest.py tests/scanning/test_early_post_scan.py tests/test_config_v259_keys.py tests/test_config_v263_keys.py tests/test_config_v273_keys.py tests/test_config_v280_keys.py docs/deploy/DEPLOY_HETZNER.md docs/deploy/LIFECYCLE_NOTIFICATIONS.md docs/claude/known-traps.md docs/claude/architecture.md AGENTS.md docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_0-index.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the scheduled scan always posts as it goes; ALERT_EARLY_POST removed (V280-32)"
```

# Phase 18 — The delta crawl is the only crawl

### Task V280-33: Delta-crawl seam: tests run with the delta crawl on

**Model:** opus — one autouse fixture decides what every scan test reads; a wrong seam sends the suite to the machine's own market data or to the network.

**Files:**
- Create: `tests/scanning/test_daily_delta_seam.py`
- Modify: `tests/conftest.py` (`_pin_dotenv_settings`; new fixture `_no_daily_delta` before `_repin_dotenv_settings`), `pytest.ini`
- Modify (marker): `tests/scanning/test_crawl_delta_path.py`, `tests/scanning/test_delta_async.py`, `tests/planning/test_plan_manager_cached_frames.py`, `tests/marketdata/test_fetch_parity.py`
- Modify: `tests/scanning/test_frames_async.py`, `tests/scanning/test_engine_v2_plans.py`
- Modify: `docs/claude/known-traps.md`

**Interfaces:**
- Consumes (V262-26b): conftest's `_scan_fetches_through_fetch_names` and the marker `real_fetch_async`. Consumes
  (V280-7, V280-22): conftest's one-line pin `monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)`. Consumes
  (V280-13): `tests/marketdata/test_fetch_parity.py`, which gets the marker line and nothing else.
- Produces: `DAILY_DELTA_FETCH` pinned True for the suite; autouse fixture `_no_daily_delta(request, monkeypatch)` in the
  root conftest; marker `real_daily_delta` that opts a test out.
- V280-33b deletes the pin and the tests of the old crawl. The fixture and the marker stay. V280-34 needs this task, not
  V280-33b.

About 25 test files steer a scan by patching `fetch._load_cached_daily`, `fetch.get_daily_data_batch` or
`fetch.get_daily_data`, and the manager by patching `data.get_daily_data`. The delta path asks none of them: it reads
`market_data/` of the checkout and then a provider. The fixture closes exactly that gap, one level below the crawl:

- `fetch._delta_chunk` hands its tickers to `fetch._crawl_aliased`. That is production code, the route of an aliased
  ticker: `_load_cached_daily`, then `_fetch_cold_frames`. For a test this is the old crawl, call for call.
- `plan_manager._shared_daily` answers None, so `_manager_daily` takes its own fallback, the download the tests patch.

Everything around the two (`_crawl_delta`, its stop checks, the spot metals, `_manager_daily`) runs as in production. The
prototype of 2026-12-30 ran the new file, `test_crawl_cache_first.py` and `test_crawl_spot.py` on this seam: green. The
wide suites of Step 6 were not run.

**Left on the old value** until V280-33b: `test_flag_off_keeps_todays_path` (`test_crawl_delta_path.py`),
`test_flag_off_keeps_the_per_call_download` (`test_plan_manager_cached_frames.py`),
`test_other_days_and_the_flag_off_do_nothing` (`tests/commands/test_daily_reanchor_loop.py`).

- [ ] **Step 1: The gate of this task**

No setting is removed here, so the 14 days do not apply. What must be there is V262-26b's test routing:

```bash
grep -n "Release A (V280-30)" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
grep -n "_scan_fetches_through_fetch_names" tests/conftest.py
grep -n "real_fetch_async" pytest.ini
grep -n "DAILY_DELTA_FETCH" tests/conftest.py
```

Expected: a hit for each. The last one is a single line that pins `False`; if V280-22 was skipped it is the loop over
`("DAILY_DELTA_FETCH", "TAPE_SHARED_ENABLED")`. No routing fixture: V262-26b is not merged. Add the
`Skipped removals` line (`V280-33: V262-26b not merged`) and stop.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
```

Expected: `0 failed`.

- [ ] **Step 3: Write the failing test**

Create `tests/scanning/test_daily_delta_seam.py`:

```python
"""v280: tests/conftest.py's `_no_daily_delta`: the delta crawl runs, its two caches do not."""
import pytest

from swingbot.core.marketdata import daily_delta, data
from swingbot.core.planning import plan_manager
from swingbot.core.scanning import fetch, runstate
from tests.helpers import make_ohlcv

WARM, COLD = make_ohlcv([100.0, 101.0]), make_ohlcv([10.0, 11.0])


@pytest.fixture
def feeds(monkeypatch):
    """What each source is asked for: the delta caches, the cold fetch, the manager's download."""
    asked = {"delta": [], "cold": [], "download": [], "crawls": 0}

    def delta(tickers, **_kw):
        asked["delta"] += tickers
        return {t: COLD for t in tickers}

    def download(ticker, *_a, **_kw):
        asked["download"].append(ticker)
        return COLD

    def crawl(tickers, progress=None, _real=fetch._crawl_delta):
        asked["crawls"] += 1
        return _real(tickers, progress)

    monkeypatch.setattr(daily_delta, "delta_update", delta)
    monkeypatch.setattr(data, "get_daily_data", download)
    monkeypatch.setattr(plan_manager, "_SHARED_DAILY", {})
    monkeypatch.setattr(runstate, "is_stop_requested", lambda: False)
    monkeypatch.setattr(fetch, "_crawl_delta", crawl)
    monkeypatch.setattr(fetch, "_load_cached_daily", lambda t: WARM if t == "AAPL" else None)
    monkeypatch.setattr(fetch, "_fetch_cold_frames", lambda ts, progress=None: [
        (t, COLD) for t in ts if not asked["cold"].append(t)])
    return asked


def test_by_default_the_crawl_and_the_manager_read_through_the_patched_names(feeds):
    frames = fetch._crawl_latest_data(["AAPL", "MSFT"])
    assert frames["AAPL"] is WARM and frames["MSFT"] is COLD
    assert plan_manager._daily_frame("AAPL") is COLD
    assert feeds == {"delta": [], "cold": ["MSFT"], "download": ["AAPL"], "crawls": 1}


@pytest.mark.real_daily_delta
def test_the_marker_brings_the_delta_caches_back(feeds):
    assert list(fetch._crawl_latest_data(["AAPL", "MSFT"])) == ["AAPL", "MSFT"]
    assert plan_manager._daily_frame("AAPL").equals(COLD)
    assert feeds == {"delta": ["AAPL", "MSFT", "AAPL"], "cold": [], "download": [], "crawls": 1}
```

Run: `python scripts/dev/testrun.py file tests/scanning/test_daily_delta_seam.py`
Expected: both tests fail (`crawls` is 0: the old crawl ran).

- [ ] **Step 4: Register the marker, pin the switch on, add the fixture**

`pytest.ini`, directly after the `real_fetch_async:` line:

```ini
    real_daily_delta: reads the two daily caches through swingbot.core.marketdata.daily_delta with the test's own fakes; opts out of the autouse `_no_daily_delta`
```

`tests/conftest.py`, in `_pin_dotenv_settings`: the pin becomes

```python
    # The scan crawls as in production; `_no_daily_delta` below keeps it off the two daily caches.
    monkeypatch.setattr(config, "DAILY_DELTA_FETCH", True)
```

(If it is still the loop, take the key out of the loop first.) Directly before the fixture `_repin_dotenv_settings`:

```python
@pytest.fixture(autouse=True)
def _no_daily_delta(request, monkeypatch):
    """v280: the delta crawl is on for every test, but its chunks take the aliased
    ticker's route (`_load_cached_daily`, then `_fetch_cold_frames`) and the plan
    manager finds no shared frame. So a test steers its frames by patching
    fetch.get_daily_data*, fetch._load_cached_daily or data.get_daily_data, and
    never reads the checkout's market_data/. Tests of the delta path itself carry
    ``@pytest.mark.real_daily_delta`` and fake daily_delta's providers."""
    if request.node.get_closest_marker("real_daily_delta"):
        return
    from swingbot.core.planning import plan_manager
    from swingbot.core.scanning import fetch
    monkeypatch.setattr(fetch, "_delta_chunk",
                        lambda chunk, progress=None: fetch._crawl_aliased(chunk, progress))
    monkeypatch.setattr(plan_manager, "_shared_daily", lambda ticker: None)
```

Both modules are imported here on purpose, like `requote` in `_no_requote`: one first loaded inside a test would miss
the patch. V262-26b's fixture already loads `fetch`; `plan_manager` adds about 0.5 s once per test process, and
neither loads matplotlib or discord.

Run: `python scripts/dev/testrun.py file tests/scanning/test_daily_delta_seam.py`
Expected: `0 failed`.

- [ ] **Step 5: Mark the files that test the delta path; repair two others**

A file needs the marker when it expects `daily_delta.delta_update` to be called by the crawl or the manager, or reads the
source of a patched function. Find them, then compare with the table:

```bash
git grep -lE "_delta_chunk|_shared_daily|_SHARED_DAILY|dd, \"(delta_update|provider_)|daily_delta, \"delta_update" -- tests
```

| File | Change |
|---|---|
| `tests/scanning/test_crawl_delta_path.py`, `tests/planning/test_plan_manager_cached_frames.py` | below the last import: a blank line, then `pytestmark = pytest.mark.real_daily_delta` |
| `tests/scanning/test_delta_async.py` | V262-26b's line becomes `pytestmark = [pytest.mark.real_fetch_async, pytest.mark.real_daily_delta]`: `test_the_delta_chunk_still_hands_both_fetchers_to_delta_update` reads the source of `_delta_chunk` |
| `tests/marketdata/test_fetch_parity.py` | below the last import: a blank line, then `pytestmark = [pytest.mark.real_daily_delta, pytest.mark.real_fetch_async]` |

The parity file drives production's own path, so it opts out of both routings; if V262-26b already gave it a
`pytestmark`, add the missing name to that line. `tests/conftest.py` and `test_daily_delta_seam.py` are in the grep and
need nothing. Files under `tests/marketdata/` that call `daily_delta` directly (`test_daily_delta*.py`,
`test_persist_rule.py`) never pass through the two patched functions: no marker.
`tests/scanning/parity_scan.py` and `tests/planning/parity_session.py` replace `_crawl_latest_data` and `_manager_daily`
themselves: no marker.

`tests/scanning/test_frames_async.py`, fixture `_scan`: delete `monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)`.
Its crawls take the seam's cold path.

`tests/scanning/test_engine_v2_plans.py::test_crawl_retains_every_frame_for_a_large_universe`: `_crawl_delta` reads
`df.attrs` of every frame, and the test hands it dicts. The line becomes

```python
    monkeypatch.setattr(fetch, "_load_cached_daily", lambda ticker: make_ohlcv([100.0]))
```

`docs/claude/known-traps.md` § Shared market-data layer, one bullet at the end:

```markdown
- **Tests never read the two daily caches (v280).** `tests/conftest.py::_no_daily_delta` sends the crawl's delta chunks down the aliased ticker's route and leaves the plan manager without a shared frame, so patching `fetch.get_daily_data*`, `fetch._load_cached_daily` or `data.get_daily_data` steers every frame. A test of `daily_delta` through the crawl or the manager carries `@pytest.mark.real_daily_delta` and fakes the providers; without the marker it passes while testing nothing.
```

- [ ] **Step 6: Run the marked files, the parity net and a wide sample**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/scanning/test_crawl_delta_path.py
python scripts/dev/testrun.py file tests/scanning/test_delta_async.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_cached_frames.py
python scripts/dev/testrun.py file tests/scanning/test_frames_async.py
python scripts/dev/testrun.py file tests/commands/test_daily_reanchor_loop.py
python scripts/dev/testrun.py suite scanning
python scripts/dev/testrun.py suite scanning-short-shock
python scripts/dev/testrun.py suite scanning-early-post
python scripts/dev/testrun.py suite scanning-intraday
python scripts/dev/testrun.py suite analysis-cache
python scripts/dev/testrun.py suite planning
python scripts/dev/testrun.py suite planning-plans
python scripts/dev/testrun.py suite discord
python scripts/dev/testrun.py file tests/dev/test_suites.py
git status --short
```

Expected: `0 failed` each time; no golden and no file under `swingbot/` in `git status`. A failure outside the table is
one of three things:

- the test expects `delta_update` to run: it is a missing row of the table, mark it;
- `'dict' object has no attribute 'attrs'`: a fake frame that is no DataFrame, give it `make_ohlcv`;
- an empty ticker list now asks for the stop flag once (`_crawl_delta` checks before each job): patch
  `runstate.is_stop_requested` to False in that test.

Name every file changed beyond the table in the report. Never put a test back on `False`.

- [ ] **Step 7: Commit**

```bash
git add pytest.ini tests/conftest.py tests/scanning/test_daily_delta_seam.py tests/scanning/test_crawl_delta_path.py tests/scanning/test_delta_async.py tests/scanning/test_frames_async.py tests/scanning/test_engine_v2_plans.py tests/planning/test_plan_manager_cached_frames.py tests/marketdata/test_fetch_parity.py docs/claude/known-traps.md
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): the suite runs with the delta crawl on; real_daily_delta opts in to the daily caches (V280-33)"
```

### Task V280-33b: Remove `DAILY_DELTA_FETCH` and the old crawl

**Model:** opus — deletes the fallback crawl of every scan; what must stay beside it (the aliased route, the cold fallback, the manager's download) looks just like it.

**Files:**
- Modify: `swingbot/config.py` (the field; the help of `SCAN_CACHE_MAX_AGE_HOURS`), `.env.example`
- Modify: `swingbot/core/scanning/fetch.py` (`_crawl_latest_data`; docstrings of `_crawl_delta`, `_crawl_aliased`, `_needs_alias`, `_delta_chunk`, `_load_cached_daily`), `swingbot/core/planning/plan_manager.py` (`_manager_daily`), `swingbot/commands/scanning/loops.py` (`daily_reanchor`), `scripts/dev/record_scan_fixture.py` (docstring)
- Modify: `tests/conftest.py`, `tests/scanning/test_crawl_delta_path.py`, `tests/planning/test_plan_manager_cached_frames.py`, `tests/commands/test_daily_reanchor_loop.py`, `tests/test_config_v171_keys.py`, `tests/test_config_v280_keys.py`
- Modify: `tests/.audit-keep.toml`, `docs/superpowers/results/2026-12-07-v268-protected-inventory.json` (one row each)
- Modify: `docs/deploy/DEPLOY_HETZNER.md`, `docs/claude/known-traps.md`, `docs/claude/architecture.md`

**Interfaces:**
- Consumes (V280-33): the fixture `_no_daily_delta` and the marker `real_daily_delta`. Consumes (V280-13):
  `tests/marketdata/test_fetch_parity.py` and its golden. Consumes (V280-22): `REMOVED`.
- Produces: `fetch._crawl_latest_data(tickers, progress=None) -> dict` always returns `_crawl_delta(...)`;
  `plan_manager._manager_daily(ticker)` keeps its download fallback; `daily_reanchor` runs on every bot.

**Nothing but the body of `_crawl_latest_data` dies.** Its helpers have other callers: `_load_cached_daily` (aliased
tickers, sector ETFs, the benchmark), `_fetch_cold_frames` (aliased tickers, a failed delta chunk, the outlook run) and
`_crawl_spot`. `_crawl_latest_data` keeps its name: five call sites and about 20 test files use it.

- [ ] **Step 1: Eligibility gate**

```bash
date -u +%F
grep -n "Release A (V280-30)" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
ls docs/superpowers/plans/implemented/2026-10-16-v171-shared-market-data-fetch_0-index.md
grep -n "DAILY_DELTA_FETCH" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log --format="%h %cs %s" --grep="V262-26b"
grep -n "real_daily_delta" pytest.ini
for f in _crawl_latest_data _crawl_delta _delta_chunk _delta_window_fetch _delta_full_fetch; do echo "== $f"; git log -s --since="21 days ago" --format="%h %cs %s" -L ":def $f(:swingbot/core/scanning/fetch.py"; done
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def _manager_daily(:swingbot/core/planning/plan_manager.py"
```

Open when: release A has its session read-back; the v171 plan file is listed; the read-back row says `true`, no rollback
in 14 days, read-back at most 3 days old (otherwise repeat V280-1's read-only read-back first); V262-26b's commit is
listed and was deployed at least 14 days ago; the marker is there (V280-33 is done); and the newest commit of the loop
that is not v280's was deployed at least 14 days ago too. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-30 V262-26b was not merged yet, so the gate opens in the second half of January 2027 at the
earliest. Closed: write the `Skipped removals` line and stop. V280-34 does not wait for this task.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
git grep -n "DAILY_DELTA_FETCH" -- swingbot scripts bot.py admin_ui.py
```

Expected: `0 failed`. The grep shows the field in `config.py`, three lines in `fetch.py` (two docstrings, one condition),
one condition each in `plan_manager.py` and `loops.py`, and the docstring of `record_scan_fixture.py`. Another reader:
stop, `BLOCKED`.

- [ ] **Step 3: Change the tests**

`tests/test_config_v280_keys.py`: delete the `"DAILY_DELTA_FETCH": "true",` row of `V280_DEFAULTS` and add
`"DAILY_DELTA_FETCH"` to `REMOVED`. `tests/test_config_v171_keys.py`: delete the key's row of `V171_FIELDS`.

`tests/conftest.py::_pin_dotenv_settings`: delete V280-33's two lines (comment and pin). `_no_daily_delta` stays.

`tests/scanning/test_crawl_delta_path.py`:

- the docstring becomes

```python
"""v171 D3: the crawl reads the two single-basis caches, fetches one window per
basis in bounded workers, and writes cold frames back so the next scan is warm."""
```

- the `market` fixture's dict loses `"DAILY_DELTA_FETCH": True, `;
- in `_forbid`, `called with the flag on` becomes `called by the delta crawl`;
- delete `test_flag_off_keeps_todays_path` with its `@pytest.mark.invariant` line. Delete its entry in
  `tests/.audit-keep.toml` and its row in `docs/superpowers/results/2026-12-07-v268-protected-inventory.json` by hand:
  the guard is retired with the old crawl, so a `[renamed]` entry would be false. `generated` and `marker_count` stay.

`tests/planning/test_plan_manager_cached_frames.py`: delete `test_flag_off_keeps_the_per_call_download`, the four
`monkeypatch.setattr(config, "DAILY_DELTA_FETCH", True)` lines and the import `from swingbot import config`. Three tests no
longer use `monkeypatch`; their signatures become

```python
def test_one_refresh_per_ticker_per_tick_serves_all_three_helpers(calls):
def test_the_memo_hands_out_copies(calls):
def test_spot_and_misses_fall_back_to_todays_download(calls):
```

The last one keeps its name and its `invariant` mark (it is in the protected inventory): it pins the fallback that stays.

`tests/commands/test_daily_reanchor_loop.py`: delete the pin in the `calls` fixture, and
`test_other_days_and_the_flag_off_do_nothing` becomes

```python
def test_other_days_do_nothing(monkeypatch, calls):
    _tick(monkeypatch, _REAL(2026, 10, 17, 4, 0))                 # Saturday
    _tick(monkeypatch, _REAL(2026, 10, 19, 4, 0))                 # Monday
    assert calls == []
```

`tests/scanning/test_daily_delta_seam.py` names no setting and stays as it is.

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`
Expected: FAIL on `test_a_removed_switch_is_gone[DAILY_DELTA_FETCH]`.

- [ ] **Step 4: Remove the switch and the old crawl**

`swingbot/core/scanning/fetch.py`: the whole function `_crawl_latest_data`, docstring included, becomes

```python
def _crawl_latest_data(tickers: list, progress: "ScanProgress" = None) -> dict:
    """Phase 1 of every scan: the daily bars of every ticker in `tickers`, before
    any analysis runs. The only place a scan fetches daily bars -- level maps,
    scenarios and confidence scoring see what this returned, nothing else.

    The work is `_crawl_delta`: two single-basis caches brought up to date by one
    batched window per basis. Returns {ticker: DataFrame}; a ticker whose fetch
    failed is absent (the caller logs and skips it), so one bad ticker never
    aborts the crawl. A stop request ends it early, between chunks, with what is
    resolved so far.

    yfinance never runs in threads here: the pinned 0.2.66 builds download() on a
    shared module global (`_DFS`), and a thread pool once logged two tickers as
    open trades with one ticker's prices. Its calls run in bounded processes
    (`_run_bounded`).
    """
    if progress is not None:
        progress.stage = "crawling data"
        progress.total = len(tickers)
        progress.done = 0
        progress.current_ticker = None
    return _crawl_delta(tickers, progress)
```

In the same file, docstrings only:

- `_crawl_delta`: `"""v171 D3 crawl (DAILY_DELTA_FETCH on): the two single-basis daily caches` becomes
  `"""v171 D3 crawl: the two single-basis daily caches`.
- `_delta_chunk`: `A raising chunk degrades to today's cold path (which` becomes `A raising chunk degrades to the cold path (which`.
- `_needs_alias`: `only the legacy path tries candidate_symbols() aliases, and` becomes
  ``only `_crawl_aliased` tries candidate_symbols() aliases, and``.
- `_crawl_aliased`:

```python
    """Tickers whose literal symbol may be another instrument stay out of the delta
    caches: the fresh market_data/daily cache, else the cold path with its alias fallback."""
```

- `_load_cached_daily`:

```python
    """v47: today's daily bar from market_data/daily/{TICKER}.csv, or None.

    None means "cold" -- missing, stale, or unreadable -- and the caller fetches it
    instead. Read for aliased tickers, the sector ETFs and the benchmark; every
    other ticker goes through `_delta_chunk`.

    Staleness reuses data_refresh.is_stale() with its own max_age_hours, so this bar
    (SCAN_CACHE_MAX_AGE_HOURS, 6h) stays independent of the background loop's 12h
    daily refetch cadence.
    """
```

`swingbot/core/planning/plan_manager.py`:

```python
def _manager_daily(ticker):
    """The one daily-frame source for the manager's helpers. No shared frame
    (spot metals, a cold miss) -> a 2y download, which raises on no data."""
    from swingbot.core.marketdata import data
    frame = _shared_daily(ticker)
    if frame is not None and not frame.empty:
        return frame
    return data.get_daily_data(ticker)
```

`swingbot/commands/scanning/loops.py::daily_reanchor`: delete

```python
    if not config.DAILY_DELTA_FETCH:
        return
```

and in the docstring ` Stays after the per-part flags are removed (spec Rollout).`, so that it ends
`still runs it, once per date."""`.

`scripts/dev/record_scan_fixture.py`, module docstring: `(the live` / `crawl's cache with DAILY_DELTA_FETCH=true)` becomes
`(the live` / `crawl's cache for Alpaca symbols)`.

`swingbot/config.py`: delete the whole `Field("DAILY_DELTA_FETCH", …)` call (a checkbox: no `_MODE_VALUES` row). The help of
`SCAN_CACHE_MAX_AGE_HOURS` describes the crawl that is gone; it becomes

```python
          help="How old market_data/daily/{TICKER}.csv may be before a scan refetches it. Read for "
               "aliased tickers (SPX, BTC, EURUSD), the sector ETFs and the benchmark; every other "
               "ticker is brought up to date by the daily delta fetch in each scan. Deliberately "
               "below data_refresh's own 12h daily window, so it is independent of the background "
               "refresh loop's cadence."),
```

`.env.example`: delete `DAILY_DELTA_FETCH=true` and, in the `# Production: count since …` comment,
` DAILY_DELTA_FETCH on since 2026-10-30.` In the comment above it delete the sentence
`Each part has its own flag; off restores today.` V280-8's comment, as V280-23 leaves it
(`# Both default on since v280, like production.`), becomes `# Default on since v280, like production.` The comment above
`SCAN_CACHE_MAX_AGE_HOURS=6` becomes

```text
# How old market_data/daily/{TICKER}.csv may be before a scan refetches it: aliased tickers, sector
# ETFs and the benchmark. Below data_refresh's own 12h daily window.
```

- [ ] **Step 5: Documentation**

- `docs/claude/architecture.md` § Shared market-data layer: ``Flags: `MARKETDATA_LAYER` (`off`/`count`/`on`),
  `DAILY_DELTA_FETCH`; each off restores the pre-v171 path.`` becomes ``Flag: `MARKETDATA_LAYER` (`off`/`count`/`on`);
  `off` fetches without the shared cache.``
- `docs/claude/known-traps.md` § Full-history cache and the live scan read: the bullet
  `**The live scan reads `market_data/daily/` now (v47).**` becomes

```markdown
- **The live scan reads two daily caches (v47, v171; the only crawl since v280).**
  `_crawl_latest_data` brings `market_data/daily_alpaca/` (Alpaca symbols) and
  `market_data/daily/` (the rest) up to date through `daily_delta.delta_update`,
  one window per scan. Aliased tickers (SPX, BTC, EURUSD), the sector ETFs and
  the benchmark still go through `_load_cached_daily()`: a `market_data/daily/`
  file under `SCAN_CACHE_MAX_AGE_HOURS` (6h), else a cold fetch. So
  `market_data/` is on the live path, and a change to
  `data_store.load_normalized()` affects live alerts.
```

- same file, V280-8's section "… fetch and posting switches default on, the test suite pins them off (v280)": take the
  key out of the list and lower the heading's number by one.
- `docs/deploy/DEPLOY_HETZNER.md` § v171 market-data layer rollout: the key's row is history and stays; append
  `; switch removed in v280 (V280-33b)` to its last cell. "Rollback order" (V280-22's wording) stays true.
- same file, § Settings removed by v280, one row:

```markdown
| `DAILY_DELTA_FETCH` | `true` | V280-33b |
```

`AGENTS.md` and the guide do not name the key (checked 2026-12-30).

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/scanning/test_crawl_delta_path.py
python scripts/dev/testrun.py file tests/scanning/test_daily_delta_seam.py
python scripts/dev/testrun.py file tests/scanning/test_crawl_cache_first.py
python scripts/dev/testrun.py file tests/scanning/test_crawl_spot.py
python scripts/dev/testrun.py file tests/scanning/test_frames_async.py
python scripts/dev/testrun.py file tests/scanning/test_no_cross_ticker_mixing.py
python scripts/dev/testrun.py file tests/scanning/test_live_prices_async.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_cached_frames.py
python scripts/dev/testrun.py file tests/planning/test_bars_since_timestamps.py
python scripts/dev/testrun.py file tests/commands/test_daily_reanchor_loop.py
python scripts/dev/testrun.py file tests/test_config_v171_keys.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_config_flags.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "DAILY_DELTA_FETCH" -- . ':!docs/superpowers'
```

Expected: `0 failed` everywhere; the gate passes; no golden and no parity test in `git status`. The grep hits two lines
of `DEPLOY_HETZNER.md` (the v171 history row and the v280 row), `tests/test_config_v280_keys.py`, `tests/parity.py` and
the `GUARDS` of `tests/marketdata/test_fetch_parity.py`.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/scanning/fetch.py swingbot/core/planning/plan_manager.py swingbot/commands/scanning/loops.py scripts/dev/record_scan_fixture.py tests/conftest.py tests/scanning/test_crawl_delta_path.py tests/planning/test_plan_manager_cached_frames.py tests/commands/test_daily_reanchor_loop.py tests/test_config_v171_keys.py tests/test_config_v280_keys.py tests/.audit-keep.toml docs/superpowers/results/2026-12-07-v268-protected-inventory.json docs/deploy/DEPLOY_HETZNER.md docs/claude/known-traps.md docs/claude/architecture.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the delta crawl is the only crawl; DAILY_DELTA_FETCH and the old per-ticker path removed (V280-33b)"
```
