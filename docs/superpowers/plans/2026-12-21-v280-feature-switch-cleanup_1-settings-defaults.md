# v280 — Feature-switch cleanup — Part 1: read-back, dead keys, test pins, eight defaults

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: what production runs today (V280-1), the rule for removed keys (V280-2), three dead keys
(V280-3..5), hiding the research keys (V280-6), test pins and the parity helper (V280-7), eight defaults (V280-8).
None of the three dead keys has a live reader, so the index's eligibility gate does not apply here.

Order: V280-1 and V280-2 may run side by side; V280-3 → … → V280-8 run one after another (all edit `config.py`
or `.env.example`). Find every edit by the quoted text, not by a line number: v281 lands first and moves them.

# Phase 1 — Read-back and the removed-keys rule

### Task V280-1: Production read-back: switch values, set-since, deploys

**Model:** sonnet — read-only commands, but the table decides which defaults move and which removals may start.

**Files:**
- Modify: `docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md` (`## Handoff` § Production read-back)

**Interfaces:**
- Consumes: v281's code tasks on `main` (index § Global Constraints, start gate).
- Produces: the table `Key / Value / Live since / Rollback in 14 days` (fifteen rows: the eight G3 keys and the
  fourteen G4 switches overlap in seven) and the list `bot version / deployed at (UTC)`. V280-8 reads the values;
  every removal task reads both.

The controller runs this itself or through `prod-inspector`. Everything is read-only. The script prints values for
these fifteen names only, so no secret in an `.env` copy can reach the output. `backups/env/` holds a copy of
`.env` for every change in the last 30 days, which is what "live since" is derived from.

- [ ] **Step 1: Check the start gate**

Run:

```bash
git grep -n "def _spot_batch_worker" -- swingbot/core/scanning/fetch.py
git grep -n "HEAP_TRIM" -- swingbot/config.py
```

Expected: both hit, or v281's `## Handoff` records that V281-19 removed `HEAP_TRIM` again. Otherwise stop: v281's
code tasks are not merged.

- [ ] **Step 2: Write the read-back script to the session scratchpad (never committed)**

Save as `readback.py`:

```python
import json, pathlib, re

KEYS = """DAILY_DELTA_FETCH PLAN_REBUILD_ENABLED TAPE_SHARED_ENABLED MARKETDATA_LAYER STREAM_MONITOR
ALERT_EARLY_POST ANALYSIS_CACHE MARKETDATA_ASYNC PLAN_ENGINE_V2 INTRADAY_MANAGER_V2 INTRADAY_RTH_ONLY
ALPACA_ENABLED ADMIN_REFRESHER ADMIN_STORE_SNAPSHOT ADMIN_PREBUILT_VIEWS""".split()


def values(path):
    text = path.read_text(encoding="utf-8")
    found = {}
    for key in KEYS:                      # only these names are ever read out
        hits = re.findall(rf"^[ \t]*{key}[ \t]*=([^\r\n]*)", text, re.M)
        found[key] = hits[-1].strip().strip("'\"") if hits else "(not set)"
    return found


files = sorted(pathlib.Path("backups/env").glob("*.env"))
rows = [(f.name[:19], values(f)) for f in files] + [("now", values(pathlib.Path(".env")))]
print("oldest snapshot:", rows[0][0])
for key in KEYS:
    changes, last = [], None
    for stamp, seen in rows:
        if seen[key] != last:
            changes.append(f"{stamp}={seen[key]}")
            last = seen[key]
    print(key, " ".join(changes))
print("deploys:")
for line in open("backups/deploys.jsonl", encoding="utf-8"):
    row = json.loads(line)
    if row["ts"] >= "2026-12-01":
        print(row["ts"], row["git_sha"][:12])
```

- [ ] **Step 3: Run it, and read what the running bot parsed**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 -" < <scratchpad>/readback.py
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c \"
import swingbot.config as c
for k in '''DAILY_DELTA_FETCH PLAN_REBUILD_ENABLED TAPE_SHARED_ENABLED MARKETDATA_LAYER STREAM_MONITOR ALERT_EARLY_POST ANALYSIS_CACHE MARKETDATA_ASYNC PLAN_ENGINE_V2 INTRADAY_MANAGER_V2 INTRADAY_RTH_ONLY ALPACA_ENABLED ADMIN_REFRESHER ADMIN_STORE_SNAPSHOT ADMIN_PREBUILT_VIEWS'''.split():
    print(k, getattr(c, k))
\""
```

Expected: one line per key in each output; the first also ends with the deploys since 2026-12-01. A key printed as
`(not set)` runs on the image's default: take its value from the second command.

- [ ] **Step 4: Turn each deployed commit into a bot version (local, read-only)**

For every deploy line from Step 3:

```bash
git show <sha>:VERSION.json | python -c "import json,sys; print(json.load(sys.stdin)['bot'])"
```

- [ ] **Step 5: Fill in the index**

Replace the line `Filled by V280-1 (values, set-since, rollbacks, deploy times).` in `## Handoff` § Production
read-back with this shape, one row per key in the order of `KEYS`:

```markdown
Read <UTC date and time> (oldest `.env` snapshot <date>).

| Key | Value | Live since | Rollback in 14 days |
|---|---|---|---|
| `DAILY_DELTA_FETCH` | `true` | 2026-10-30 (`DEPLOY_HETZNER.md`; unchanged in every snapshot) | no |

Deploys since 2026-12-01 (UTC), from `backups/deploys.jsonl`:

- bot 2.26.1: <deploy time>
```

Rules for the columns:

- **Live since:** the stamp of the newest change in Step 3's output. If the key has only one entry (the oldest
  snapshot), write the date `docs/deploy/DEPLOY_HETZNER.md` records for it, or `before <oldest snapshot>`.
- **Rollback in 14 days:** `yes, <stamp>` if any snapshot of the last 14 days holds another value than today's.
- Two deploys of the same version: list the first one. The 14 days run from the first deploy.

- [ ] **Step 6: Decide the V280-8 list**

Compare the eight G3 values with the index's targets (`true` for `DAILY_DELTA_FETCH`, `PLAN_REBUILD_ENABLED`,
`TAPE_SHARED_ENABLED`; `on` for the other five). All equal: write `G3: all eight equal their target.` under the
table. Otherwise write `G3: <KEY> runs <value>, left alone` and ask the partner with `AskUserQuestion` before
V280-8 starts. Never move a default to a value production does not run.

- [ ] **Step 7: Commit**

```bash
git add docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): production read-back -- switch values and deploy times (V280-1)"
```

### Task V280-2: The rule for removed keys in the VM `.env`

**Model:** haiku — one documentation section with its full text given.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (new section under § Rolling back, directly before `### Undoing the v264 host guardrails`)

**Interfaces:**
- Consumes: nothing.
- Produces: `### Settings removed by v280` with an empty table `Key / Keep in the VM .env as / Removed by`. Every
  removal task appends one row.

Why the rule exists: `scripts/ops/rollback_code.sh` never edits `.env` beyond the image pin. An image from before
v280 that starts without `MARKETDATA_LAYER=on` falls back to its old default `off`, and so quietly runs the old path.

- [ ] **Step 1: Insert the section**

Directly before the line `### Undoing the v264 host guardrails` insert:

```markdown
### Settings removed by v280

v280 deletes settings that did nothing and switches whose feature is finished.
The bot ignores a key it does not know, so a leftover line in `.env` is
harmless. **Keep every key in this table in the VM `.env`, with the value shown,
until no image from before v280 is a rollback target.** `rollback_code.sh` does
not touch `.env`: an older image that misses its key starts on its old default
and runs the old code path. The admin Settings page keeps these lines too, under
"Other / custom variables".

| Key | Keep in the VM `.env` as | Removed by |
|---|---|---|

These switches are no longer a rollback. To undo such a feature, roll back the
image: `/rollback` (`scripts/ops/rollback_code.sh`), top of this section.

**Later clean-up, one change for all keys.** Do it only when both hold:
`rollback_code.sh --candidates` lists no image from before v280, and the partner
agrees that older `stable-*` images are no longer rollback targets (the registry
never prunes those). It runs through the `mirror-prod` skill. Never delete a line
with `sed -i` (`docs/claude/known-traps.md` § Editing production `.env`).
`scripts/ops/env_set.py` can set a key but not delete one, so the clean-up first
adds a tested `--unset KEY` option that writes in place like the rest of the script.

```

- [ ] **Step 2: Check it**

Run:

```bash
grep -n "^### Settings removed by v280\|^### Undoing the v264 host guardrails\|^| Key | Keep in the VM" docs/deploy/DEPLOY_HETZNER.md
python scripts/dev/testrun.py file tests/dev/test_readme_paths.py
```

Expected: three lines, in the order section, table, `Undoing`; the test file passes with `0 failed`.

- [ ] **Step 3: Commit**

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): removed settings stay in the VM .env while an older image can be rolled back to (V280-2)"
```

# Phase 2 — Settings that do nothing

### Task V280-3: Delete `DD_THROTTLE_ENABLED`; pin that live sizing takes no throttle

**Model:** sonnet — a deletion across config, guide and tests, plus a new sizing pin.

**Files:**
- Modify: `swingbot/config.py` (the `Field`), `.env.example`
- Modify: `swingbot/admin/guide/live_rules.py` (`RULE_PLACEHOLDERS`)
- Modify: `docs/guide/08-sizing-risk.md`, `docs/guide/12-glossary.md`
- Modify: `tests/admin/test_guide_rules.py`, `tests/admin/test_guide_chapter_text.py`
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (table row)
- Create: `tests/planning/test_live_sizing_no_throttle.py`

**Interfaces:**
- Consumes: the V280-2 table.
- Produces: nothing a later task calls.

The key gates nothing. The drawdown ladder stays exactly as it is: the Risk page, the growth command, the
account-reset output and the walk-forward backtest read it, and live sizing does not. The partner chose to delete only the
key, so the new test pins today's behaviour. It passes before the deletion, except for its last test.

`tests/admin/test_guide_chapter_text.py::test_chapter_8_unapplied_caps_are_still_unwired` has two patterns whose
word boundary was typed as a literal backspace byte (`0x08`) instead of `\b`, so both assertions match nothing and
always pass. This task repairs both. Write the edit with a tool that keeps `\b` as two characters.

- [ ] **Step 1: Write the test**

Create `tests/planning/test_live_sizing_no_throttle.py`:

```python
"""v280: live sizing takes no drawdown throttle.

The ladder (edge/throttle.py) feeds the Risk page, the growth command, the
account-reset output and the walk-forward backtest. Live sizes must not move
with the account's drawdown; wiring the ladder in is a risk decision of its
own, and this file is what it has to change first."""
import re
from pathlib import Path

import pytest

from swingbot import config
from swingbot.core.edge import sizing, throttle
from swingbot.core.planning import account as acct

SWINGBOT = Path(__file__).resolve().parents[2] / "swingbot"
BALANCE = 10_000.0
CFG = {"balance": BALANCE, "risk_pct": 1.0, "position_pct": 20.0, "max_position_pct": 100.0,
       "max_position_value_absolute": 0.0, "max_risk_amount_absolute": 0.0}
STATS = {"win_rate": 0.6, "avg_win_r": 1.5, "avg_loss_r": 1.0, "n": 200}
#: peak -> today's balance: no drawdown, then one peak inside each rung of the ladder.
PEAKS = [10_000.0, 11_000.0, 11_600.0, 12_200.0, 14_000.0]
MODES = ["risk_pct", "account_pct", "kelly", "vol_target", "min_of_all"]


def _history(peak):
    return [{"ts": "2026-12-01T00:00:00+00:00", "balance": peak},
            {"ts": "2026-12-02T00:00:00+00:00", "balance": BALANCE}]


def _size(mode, peak, *, entry=100.0, stop=95.0):
    return acct.compute_position_size(
        entry, stop, {**CFG, "sizing_mode": mode, "balance_history": _history(peak)},
        strategy_stats=STATS, ticker_atr_pct=2.0, open_positions=1)


@pytest.fixture(autouse=True)
def no_opex(monkeypatch):
    monkeypatch.setattr(acct.opex, "size_mult", lambda *a, **k: 1.0)


def test_the_peaks_cover_every_rung_of_the_ladder():
    rungs = {throttle.current_throttle([peak, BALANCE])[0] for peak in PEAKS}
    assert rungs == {1.0} | {mult for _dd, mult in throttle.DD_LADDER}


@pytest.mark.parametrize("stop", [95.0, 105.0], ids=["long", "short"])
@pytest.mark.parametrize("mode", MODES)
def test_the_sized_position_is_the_same_at_every_drawdown(mode, stop):
    flat = _size(mode, PEAKS[0], stop=stop)
    assert flat["shares"] > 0
    assert [_size(mode, peak, stop=stop) for peak in PEAKS[1:]] == [flat] * (len(PEAKS) - 1)


@pytest.mark.parametrize("mode", ["kelly", "vol_target", "min_of_all"])
def test_the_edge_chain_is_called_without_a_throttle(monkeypatch, mode):
    calls = []
    real = sizing.effective_risk_pct
    monkeypatch.setattr(sizing, "effective_risk_pct",
                        lambda *args, **kwargs: calls.append((args, kwargs)) or real(*args, **kwargs))
    monkeypatch.setattr(throttle, "current_throttle",
                        lambda *a, **k: pytest.fail("live sizing read the drawdown ladder"))
    assert acct._edge_risk_pct(mode, 1.0, STATS, 2.0, 1)[1] == "risk_pct"
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert len(args) == 1 and "throttle_mult" not in kwargs


def test_only_the_report_paths_and_the_backtest_read_the_ladder():
    readers = {path.relative_to(SWINGBOT).as_posix() for path in SWINGBOT.rglob("*.py")
               if re.search(r"(?:throttle\.|import )current_throttle", path.read_text(encoding="utf-8"))}
    assert readers == {"core/backtesting/backtest_wf.py", "core/edge/portfolio_state.py",
                       "core/tracking/account_reset.py"}


def test_the_dead_switch_is_gone():
    assert "DD_THROTTLE_ENABLED" not in {f.key for f in config.FIELDS}
    assert not hasattr(config, "DD_THROTTLE_ENABLED")
```

- [ ] **Step 2: Run it**

Run: `python scripts/dev/testrun.py file tests/planning/test_live_sizing_no_throttle.py`
Expected: exactly one failure, `test_the_dead_switch_is_gone`. If a sizing test fails here, live sizing does read
the ladder: stop and return `BLOCKED`, because the spec's premise is wrong.

- [ ] **Step 3: Change the guide tests**

`tests/admin/test_guide_rules.py`: in `RULE_NAMES` the last line becomes `"KILLSWITCH_DEFAULT_ON",`; delete the two
parametrize rows `("DD_THROTTLE_ENABLED", False, "off"),` and `("DD_THROTTLE_ENABLED", True, "on"),`.

`tests/admin/test_guide_chapter_text.py`:

- in `test_glossary_level_lifecycle_and_throttle_follow_the_code` delete
  `assert "{{DD_THROTTLE_ENABLED}}" in _term("Drawdown throttle")`;
- in `test_chapter_8_portfolio_numbers_are_placeholders` drop `"DD_THROTTLE_ENABLED", ` from the
  "Drawdown throttle and kill switch" set;
- the two assertions of `test_chapter_8_unapplied_caps_are_still_unwired` become:

```python
    assert _code_calls(r"\b(sector_check|horizon_check|streak_multiplier)\(",
                       skip=("swingbot/core/edge/heat.py", "swingbot/core/edge/throttle.py")) == []
    assert _code_calls(r"\bDD_THROTTLE_ENABLED\b", skip=()) == []       # deleted in v280
```

- the body of `test_glossary_drawdown_throttle_agrees_with_chapter_8` becomes:

```python
    term = _term("Drawdown throttle")
    chapter = _section(_chapter("sizing-risk").body, "Drawdown throttle and kill switch")
    assert "does not apply it" in term and "the live scan does not apply it" in chapter
    assert "setting says" not in term and "setting says" not in chapter
    assert "When switched on" not in term
```

Run: `python scripts/dev/testrun.py file tests/admin/test_guide_chapter_text.py`
Expected: FAIL in `test_chapter_8_unapplied_caps_are_still_unwired` (it now finds `config.py` and `live_rules.py`)
and in `test_glossary_drawdown_throttle_agrees_with_chapter_8`.

- [ ] **Step 4: Delete the key**

`swingbot/config.py`: delete this whole call (Account Defaults, directly before `KILLSWITCH_DEFAULT_ON`). The attribute
is in no search class.

```python
    Field("DD_THROTTLE_ENABLED", "DD_THROTTLE_ENABLED", "Account Defaults",
          "Drawdown throttle ladder enabled",
          type="checkbox", default="false",
          help="Enable a mechanical drawdown-based risk multiplier that cuts position size as equity "
               "drawdown deepens: no cut at 0-8% DD, 0.75x at 8-12%, 0.50x at 12-16%, 0.25x at 16-20%, "
               "and 0.0x (new entries paused) above 20%. Once paused, entries resume only after DD recovers "
               "below 15% (hysteresis prevents flapping at the 20% line)."),
```

`.env.example`: delete these lines and the blank line after them.

```text
# Enable a mechanical drawdown-based risk multiplier that cuts position size
# as equity drawdown deepens: no cut at 0-8% DD, 0.75x at 8-12%, 0.50x at
# 12-16%, 0.25x at 16-20%, and 0.0x (new entries paused) above 20%.
DD_THROTTLE_ENABLED=false
```

`swingbot/admin/guide/live_rules.py`: delete `"DD_THROTTLE_ENABLED": _cfg("DD_THROTTLE_ENABLED", _flag),`. `_flag` stays
in use for `KILLSWITCH_DEFAULT_ON`.

- [ ] **Step 5: Keep the guide true**

`docs/guide/08-sizing-risk.md`:

- front matter: delete the source line `  - swingbot/config.py:DD_THROTTLE_ENABLED`; set `reviewed_for:` to the `bot`
  value in `VERSION.json`;
- replace `but the live scan does not apply it to alert sizes, whatever its setting says (now {{DD_THROTTLE_ENABLED}}); the streak cut`
  with `but the live scan does not apply it to alert sizes; the streak cut`;
- under "Under the hood" replace
  `` and `portfolio_state`; `DD_THROTTLE_ENABLED` has no reader outside `config.py`, and `throttle.streak_multiplier` has no caller. ``
  with
  `` and `portfolio_state`, never by live sizing, and `throttle.streak_multiplier` has no caller. ``

`docs/guide/12-glossary.md`, "Drawdown throttle": replace
`the live scan does not apply it to alert sizes yet, whatever its setting says (now {{DD_THROTTLE_ENABLED}}).` with
`the live scan does not apply it to alert sizes.` and set `reviewed_for:` the same way.

- [ ] **Step 6: Add the table row**

`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280:

```markdown
| `DD_THROTTLE_ENABLED` | as it is (it never did anything) | V280-3 |
```

- [ ] **Step 7: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/planning/test_live_sizing_no_throttle.py
python scripts/dev/testrun.py file tests/admin/test_guide_rules.py
python scripts/dev/testrun.py file tests/admin/test_guide_chapter_text.py
python scripts/dev/testrun.py file tests/admin/test_guide_content.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
grep -nP "\x08" tests/admin/test_guide_chapter_text.py
git grep -n "DD_THROTTLE_ENABLED" -- . ':!docs/superpowers'
```

Expected: every file `0 failed`; the `\x08` grep prints nothing; the last grep hits only the table row and the
two new assertions' files (`test_guide_chapter_text.py`, `test_live_sizing_no_throttle.py`).

- [ ] **Step 8: Commit**

```bash
git add swingbot/config.py .env.example swingbot/admin/guide/live_rules.py docs/guide/08-sizing-risk.md docs/guide/12-glossary.md docs/deploy/DEPLOY_HETZNER.md tests/admin/test_guide_rules.py tests/admin/test_guide_chapter_text.py tests/planning/test_live_sizing_no_throttle.py
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): delete DD_THROTTLE_ENABLED, which gated nothing; pin that live sizing takes no throttle (V280-3)"
```

### Task V280-4: Delete `EXTENDED_HOURS_EXIT_CHECK`

**Model:** haiku — one unread key, exact text for every edit.

**Files:**
- Modify: `swingbot/config.py` (the `Field` and its `_SEARCH_CLASSES["live_only"]` entry), `.env.example`
- Modify: `tests/infra/test_config_flags.py`
- Modify: `tests/planning/test_near_stop_event.py`, `tests/planning/test_plan_manager_feed.py` (drop the pin: `monkeypatch.setattr` raises on a missing attribute)
- Modify: `docs/claude/known-traps.md`, `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes: the V280-2 table.
- Produces: nothing a later task calls. `EXTENDED_HOURS_DEBOUNCE_TICKS` is not in the spec and stays.

- [ ] **Step 1: Change the key test**

In `tests/infra/test_config_flags.py` replace
`test_v70_extended_hours_fields_exist_with_documented_defaults` with:

```python
def test_v70_quiet_hours_fields_exist_with_documented_defaults():
    """v70: the quiet window is 23:00-08:00 Berlin time (the operator's own
    clock, not the market's), and a breach needs two consecutive polls to
    confirm. v280 deleted the exit-check switch: nothing ever read it."""
    by_key = {f.key: f for f in config.FIELDS}

    assert by_key["QUIET_HOURS_START_BERLIN"].default == "23"
    assert by_key["QUIET_HOURS_END_BERLIN"].default == "8"
    assert by_key["EXTENDED_HOURS_DEBOUNCE_TICKS"].default == "2"

    assert isinstance(config.QUIET_HOURS_START_BERLIN, int)
    assert isinstance(config.QUIET_HOURS_END_BERLIN, int)
    assert isinstance(config.EXTENDED_HOURS_DEBOUNCE_TICKS, int)

    assert by_key["QUIET_HOURS_START_BERLIN"].section == "Plan Engine v2"
    assert "EXTENDED_HOURS_EXIT_CHECK" not in by_key
    assert not hasattr(config, "EXTENDED_HOURS_EXIT_CHECK")
```

Run: `python scripts/dev/testrun.py file tests/infra/test_config_flags.py`
Expected: FAIL on `assert "EXTENDED_HOURS_EXIT_CHECK" not in by_key`.

- [ ] **Step 2: Confirm nothing reads it**

Run: `git grep -n "EXTENDED_HOURS_EXIT_CHECK" -- swingbot scripts bot.py admin_ui.py`
Expected: only `swingbot/config.py` (the `Field` and the `live_only` entry). Any other hit: stop, `BLOCKED`.

- [ ] **Step 3: Delete the key**

`swingbot/config.py`: delete this whole call (directly before `QUIET_HOURS_START_BERLIN`):

```python
    Field("EXTENDED_HOURS_EXIT_CHECK", "EXTENDED_HOURS_EXIT_CHECK", "Plan Engine v2",
          "Close on stop/target hits during premarket and after-hours", type="checkbox",
          default="true",
          help="Outside regular hours but outside the quiet window below, check open plans "
               "for a confirmed stop-loss or final-target hit and close immediately -- no "
               "break-even arming, TP1 partial-banking or trailing-stop updates outside "
               "regular hours, only a terminal close. Set false to reproduce pre-v70 "
               "behaviour (fully dark outside 09:30-16:00 ET)."),
```

and in `_SEARCH_CLASSES["live_only"]` change `"INTRADAY_RTH_ONLY", "EXTENDED_HOURS_EXIT_CHECK",` to
`"INTRADAY_RTH_ONLY",`.

`.env.example`: delete

```text
# Outside 09:30-16:00 ET but outside the quiet window below, close a plan on a
# confirmed stop-loss or final-target hit. Terminal closes only -- no
# break-even arming, TP1 partials or trailing updates outside regular hours.
EXTENDED_HOURS_EXIT_CHECK=true
```

`tests/planning/test_near_stop_event.py` and `tests/planning/test_plan_manager_feed.py`: in each `_pinned_flags`
fixture delete `monkeypatch.setattr(config, "EXTENDED_HOURS_EXIT_CHECK", True)`.

- [ ] **Step 4: Documentation**

`docs/claude/known-traps.md` § Market-on-open: replace

```text
  (`PREMARKET_STOP_CONFIRM_POLLS`), new code: the old
  `EXTENDED_HOURS_EXIT_CHECK` / `EXTENDED_HOURS_DEBOUNCE_TICKS` fields are
  still read by nothing. A first RTH poll on a later session cancels
```

with

```text
  (`PREMARKET_STOP_CONFIRM_POLLS`), new code: the old
  `EXTENDED_HOURS_DEBOUNCE_TICKS` field is still read by nothing (its
  exit-check switch was deleted in v280). A first RTH poll on a later session cancels
```

`AGENTS.md` does not name the key, so it needs no line. `docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280:

```markdown
| `EXTENDED_HOURS_EXIT_CHECK` | as it is (nothing ever read it) | V280-4 |
```

- [ ] **Step 5: Run the tests**

`tests/planning/test_near_stop_event.py` and `test_plan_manager_feed.py` use the database: run
`/replicate-prod-db` once per session first, and run them one at a time.

```bash
python scripts/dev/testrun.py file tests/infra/test_config_flags.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/planning/test_near_stop_event.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_feed.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
git grep -n "EXTENDED_HOURS_EXIT_CHECK" -- . ':!docs/superpowers'
```

Expected: every file `0 failed`, nothing skipped for a missing database; the grep hits only the table row and
`tests/infra/test_config_flags.py`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/config.py .env.example tests/infra/test_config_flags.py tests/planning/test_near_stop_event.py tests/planning/test_plan_manager_feed.py docs/claude/known-traps.md docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): delete EXTENDED_HOURS_EXIT_CHECK, which nothing read (V280-4)"
```

### Task V280-5: Delete `SCALE_OUT_ENABLED` and `ScanParams.scale_out_enabled`

**Model:** sonnet — one dead switch spread over config, replay tables, guide and four documents.

**Files:**
- Modify: `swingbot/config.py` (the `Field` and its `_SEARCH_CLASSES["searchable"]` entry), `.env.example`
- Modify: `swingbot/scan_params.py`, `swingbot/core/backtesting/arms/reachability.py`
- Modify: `swingbot/admin/guide/live_switches.py`
- Modify: `tests/admin/test_guide_switches.py`, `tests/admin/test_guide_chapter_text.py`, `tests/infra/test_config_flags.py`
- Modify: `docs/deploy/DOCKER.md`, `docs/claude/architecture.md`, `docs/features/features-plan-engine.md`, `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes: the V280-2 table.
- Produces: nothing a later task calls. `ScanParams` loses one field. It is compared with the config search classes by
  `tests/infra/test_scan_params_coverage.py`, so the `Field`, the class entry and the dataclass field go together.

Engines and the live plan manager always scale out at TP1; the parameter `scale_out=` of the backtest functions is a
different thing and stays.

- [ ] **Step 1: Change the tests**

`tests/infra/test_config_flags.py`: in `test_flags_default_to_fully_live` delete
`assert config.SCALE_OUT_ENABLED is True`, and add after that function:

```python
def test_scale_out_has_no_switch():
    """v280: every engine and the plan manager always scale out at TP1."""
    import dataclasses

    from swingbot.scan_params import ScanParams

    assert "SCALE_OUT_ENABLED" not in {f.key for f in config.FIELDS}
    assert not hasattr(config, "SCALE_OUT_ENABLED")
    assert "scale_out_enabled" not in {f.name for f in dataclasses.fields(ScanParams)}
```

`tests/admin/test_guide_switches.py`: drop `"SCALE_OUT_ENABLED", ` from `SWITCH_NAMES`, `"SCALE_OUT_ENABLED": True, `
from `DEFAULTS`, and the two rows `("SCALE_OUT_ENABLED", True, "on"),` and `("SCALE_OUT_ENABLED", False, "off"),`.

`tests/admin/test_guide_chapter_text.py`, `test_chapter_7_names_edge_stops_only_as_not_adopted`: the two comment lines
above the last assertion become one; the assertion stays:

```python
    # The live plan manager scales out whenever tp1_fraction < 1; there is no switch (v280).
    assert "SCALE_OUT_ENABLED" not in body
```

Run: `python scripts/dev/testrun.py file tests/infra/test_config_flags.py`
Expected: FAIL in `test_scale_out_has_no_switch`.

- [ ] **Step 2: Confirm nothing reads the field**

Run: `git grep -n "scale_out_enabled\|SCALE_OUT_ENABLED" -- swingbot scripts bot.py admin_ui.py`
Expected: only `config.py` (2), `scan_params.py` (2), `reachability.py` (1) and `live_switches.py` (1). Any other hit:
stop, `BLOCKED`.

- [ ] **Step 3: Delete it**

- `swingbot/config.py`: delete the whole `Field("SCALE_OUT_ENABLED", …)` call: from the line
  `    Field("SCALE_OUT_ENABLED", "SCALE_OUT_ENABLED", "Plan Engine v2", "Scale-out exits enabled",` to the line that ends
  `"VALIDATION run against the new floor is future work, not a gate this shipped behind."),`. The next line is then
  `    Field("INTRADAY_MANAGER_V2", …`. In `_SEARCH_CLASSES["searchable"]` change
  `"MTF_ADJACENT_GATE", "PLAN_ENGINE_V2", "SCALE_OUT_ENABLED",` to `"MTF_ADJACENT_GATE", "PLAN_ENGINE_V2",`.
- `.env.example`: delete `# At TP1 close 50%, stop to break-even, runner trails toward TP2.` and
  `SCALE_OUT_ENABLED=true`.
- `swingbot/scan_params.py`: delete `scale_out_enabled: bool` and `scale_out_enabled=config.SCALE_OUT_ENABLED,`.
- `swingbot/core/backtesting/arms/reachability.py`: delete the `"SCALE_OUT_ENABLED": _outside(...)` row.
- `swingbot/admin/guide/live_switches.py`: delete `"SCALE_OUT_ENABLED": _cfg("SCALE_OUT_ENABLED", _flag),`.

- [ ] **Step 4: Documentation**

`docs/deploy/DOCKER.md` § Plan Engine v2 rollout flags: the first four lines and the last clause become

```text
Two hot-reloadable `.env` flags stage the v2 plan engine rollout
(details in the README's "Plan Engine v2" section): `PLAN_ENGINE_V2`
(`off`/`shadow`/`on`) and `INTRADAY_MANAGER_V2`. Both
**default to fully live** (`on`/`true`) so a fresh deployment
```

and `then enable scale-out + manager only after` becomes `then enable the manager only after`.

`docs/claude/architecture.md`: `` off/shadow/on, `SCALE_OUT_ENABLED`, `INTRADAY_MANAGER_V2`) are documented in `` becomes
`` off/shadow/on, `INTRADAY_MANAGER_V2`) are documented in `` (`AGENTS.md` does not name the key).

`docs/features/features-plan-engine.md`:

- `Rollout is gated by three flags (all in` becomes `Rollout is gated by two flags (both in`;
- delete the `` | `SCALE_OUT_ENABLED` | … | `` table row;
- the paragraph after the table starts with the row's content, which is still true, and drops the flag:

```markdown
Scaling out has no switch: at TP1 every plan closes 50% and moves the stop to
the **runner floor** — entry plus 2/3 of the entry→TP1 move (v39; it was plain
break-even before) — while the runner rides toward TP2 with a chandelier ATR
trail that only ratchets that floor further into profit.

**Defaults ship fully live** (`PLAN_ENGINE_V2=on`, `INTRADAY_MANAGER_V2=true`)
so a fresh deployment runs the validated engine
```

- `enable scale-out + manager.` becomes `enable the manager.`

`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280:

```markdown
| `SCALE_OUT_ENABLED` | `true` (nothing reads it, on any image) | V280-5 |
```

- [ ] **Step 5: Run the tests**

```bash
python scripts/dev/testrun.py file tests/infra/test_config_flags.py
python scripts/dev/testrun.py file tests/infra/test_scan_params_coverage.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/backtesting/arms/test_reachability.py
python scripts/dev/testrun.py file tests/admin/test_guide_switches.py
python scripts/dev/testrun.py file tests/admin/test_guide_chapter_text.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
git grep -n "SCALE_OUT_ENABLED\|scale_out_enabled" -- . ':!docs/superpowers'
```

Expected: every file `0 failed`; the grep hits only the table row, `test_config_flags.py` and
`test_guide_chapter_text.py`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/config.py .env.example swingbot/scan_params.py swingbot/core/backtesting/arms/reachability.py swingbot/admin/guide/live_switches.py tests/admin/test_guide_switches.py tests/admin/test_guide_chapter_text.py tests/infra/test_config_flags.py docs/deploy/DOCKER.md docs/claude/architecture.md docs/features/features-plan-engine.md docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): delete SCALE_OUT_ENABLED and the ScanParams field nothing read (V280-5)"
```

# Phase 3 — Settings page, test pins and defaults

### Task V280-6: Hide the three `*_RESEARCH_MODE` keys from the Settings page

**Model:** sonnet — a new schema attribute with one reader; the save path must keep the hidden values.

**Files:**
- Modify: `swingbot/config.py` (`Field`, three field definitions)
- Modify: `swingbot/admin/api_v1/system.py` (`_visible_sections`, `_settings_document`)
- Modify: `tests/admin/test_api_v1_system_settings.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `config.Field.hidden: bool = False`; `system._visible_sections(sections) -> list[tuple[str, list]]`.
  `_settings_document` is the only reader of `hidden`.

`TURTLE_SOUP_RESEARCH_MODE`, `SHORT_UNIVERSE_RESEARCH_MODE` and `COMPRESSION_SHORT_RESEARCH_MODE` are read only by the
historical replay. They must stay in `config.FIELDS`: `measure_arms.py --knob`, `apply_knobs`, `ScanParams` and the
reachability registry look them up there. The Angular page renders what the endpoint serves, so there is no frontend
change, and layout at the three widths does not change.

- [ ] **Step 1: Write the failing tests**

In `tests/admin/test_api_v1_system_settings.py` replace `test_every_configured_field_is_present` with:

```python
#: v280: read only by the historical replay, so the Settings page leaves them out.
RESEARCH_KEYS = {"SHORT_UNIVERSE_RESEARCH_MODE", "COMPRESSION_SHORT_RESEARCH_MODE",
                 "TURTLE_SOUP_RESEARCH_MODE"}


def test_every_configured_field_but_the_hidden_ones_is_present(logged_in, env_file):
    from swingbot import config

    served = _fields(logged_in.get("/api/v1/system/settings").get_json())
    assert set(served) == {f.key for f in config.FIELDS} - RESEARCH_KEYS


def test_only_the_three_research_settings_are_hidden():
    """A live setting must never vanish from the page: a new hidden field is a
    decision, made here."""
    from swingbot import config

    assert {f.key for f in config.FIELDS if f.hidden} == RESEARCH_KEYS
    assert config.Field("X", "X", "S", "l").hidden is False


def test_a_section_left_empty_is_not_served():
    from swingbot import config
    from swingbot.admin.api_v1.system import _visible_sections

    shown = config.Field("A", "A", "Live", "a")
    hidden = config.Field("B", "B", "Live", "b", hidden=True)
    alone = config.Field("C", "C", "Research", "c", hidden=True)
    assert _visible_sections([("Live", [shown, hidden]), ("Research", [alone])]) == [("Live", [shown])]
    assert _visible_sections([]) == []


def test_a_save_and_an_export_keep_the_hidden_settings(logged_in, env_file):
    """The page never shows them, so a save never names them: they must come
    out of the rewritten .env with the value they had."""
    env_file({"LOG_LEVEL": "INFO", "TURTLE_SOUP_RESEARCH_MODE": "structural"})
    logged_in.put("/api/v1/system/settings", json={"settings": {"LOG_LEVEL": "DEBUG"}})
    saved = env_file.read()
    assert (saved["LOG_LEVEL"], saved["TURTLE_SOUP_RESEARCH_MODE"]) == ("DEBUG", "structural")
    exported = logged_in.get("/api/v1/system/settings/export").get_data(as_text=True)
    assert "TURTLE_SOUP_RESEARCH_MODE=structural" in exported


def test_the_replay_still_reaches_the_hidden_settings():
    from swingbot import config
    from swingbot.core.backtesting.arms import knobs

    assert knobs.parse_knob("SHORT_UNIVERSE_RESEARCH_MODE=broad") == (
        "SHORT_UNIVERSE_RESEARCH_MODE", "broad")
    assert RESEARCH_KEYS <= set(config.searchable_attrs())
```

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py`
Expected: FAIL (`Field` has no `hidden`, `_visible_sections` does not exist). The two route tests need the test
database; a skip is not a result, run `/replicate-prod-db` first. The save/export and replay tests already pass.

- [ ] **Step 2: Add the attribute**

`swingbot/config.py`, class `Field`, directly after `search_class: str = "excluded"`:

```python
    # v280: True keeps the setting off the admin Settings page and changes
    # nothing else -- .env, import, export, knobs and ScanParams still see it.
    # For settings that only the historical replay reads.
    hidden: bool = False
```

Set it on the three fields by extending their `options=` line; `help` and everything else stays:

```python
    # SHORT_UNIVERSE_RESEARCH_MODE and COMPRESSION_SHORT_RESEARCH_MODE
          options=["off", "broad", "isolated"], hidden=True,
    # TURTLE_SOUP_RESEARCH_MODE
          options=["off", "structural"], hidden=True,
```

(The two comment lines above name the fields for you; do not copy them into `config.py`.)

- [ ] **Step 3: Leave hidden fields out of the document**

`swingbot/admin/api_v1/system.py`, directly before `_settings_document`:

```python
def _visible_sections(sections) -> list[tuple[str, list]]:
    """The sections the Settings page shows. v280: a hidden field (a research
    setting only the replay reads) is left out, and so is a section with
    nothing left. Saving, importing and exporting still cover every field."""
    shown = [(section, [f for f in fields if not f.hidden]) for section, fields in sections]
    return [(section, fields) for section, fields in shown if fields]
```

and in `_settings_document` change `for section, fields in FIELDS_BY_SECTION` to
`for section, fields in _visible_sections(FIELDS_BY_SECTION)`. Do not touch `_effective_form`, `_validate` or
`helpers._build_env_text`: they must keep seeing every field, or a save would drop the hidden keys.

- [ ] **Step 4: Run the tests**

```bash
python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py
python scripts/dev/testrun.py file tests/infra/test_scan_params_coverage.py
python scripts/dev/testrun.py file tests/backtesting/test_turtle_soup_knob.py
python scripts/dev/testrun.py file tests/backtesting/arms/test_reachability.py
python scripts/dev/complexity_gate.py
```

Expected: every file `0 failed` and nothing skipped for a missing database; the gate exits 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/config.py swingbot/admin/api_v1/system.py tests/admin/test_api_v1_system_settings.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(v280): research-only settings no longer show on the Settings page (V280-6)"
```

### Task V280-7: Test pins for the G3 keys, and the parity helper

**Model:** sonnet — a small helper with exact rules that every later parity golden depends on.

**Files:**
- Modify: `tests/conftest.py` (`_pin_dotenv_settings`)
- Create: `tests/parity.py`
- Create: `tests/dev/test_parity_helper.py`

**Interfaces:**
- Consumes: `config.FIELDS`, `config._cast(field, raw)`.
- Produces:
  - `parity.PRODUCTION: dict[str, object]` — attr → production value, the fourteen switches v280 removes.
  - `parity.ISOLATED: frozenset[str]` — `BEAR_REGIME_MODE`, `STALE_FRAME_GUARD`, `FRESHNESS_BY_DATE`: these keep
    conftest's pin, because their default reaches the network or rejects old-dated fixture frames.
  - `parity.pin_production(monkeypatch, **over) -> None`
  - `parity.assert_golden(path: Path, payload) -> None`
  - `parity.write_golden(path: Path, payload, *, guards: tuple[str, ...]) -> None`

Two things land here together because V280-8 needs both kinds of protection. The pins keep the existing suite on the
values it was written against, so flipping the defaults cannot change what a test runs. The helper is the opposite
view: production's values, for the goldens recorded in parts 2 and 3. Today the pins equal the schema defaults, so
this task changes no test result.

`PRODUCTION` is the spec's list. If V280-1 read another value for one of the fourteen, stop and return `BLOCKED`.

- [ ] **Step 1: Write the failing test**

Create `tests/dev/test_parity_helper.py`:

```python
"""v280: the parity helper itself (tests/parity.py)."""
import pytest

from swingbot import config
from tests import parity


def _without(monkeypatch, attr):
    """`attr` as it is after its removal: no Field and no module global."""
    monkeypatch.setattr(config, "FIELDS", [f for f in config.FIELDS if f.attr != attr])
    monkeypatch.delattr(config, attr, raising=False)


# --- pin_production -----------------------------------------------------------

def test_production_covers_the_fourteen_switches():
    assert len(parity.PRODUCTION) == 14
    # Emergency switches and the async switch stay; they are never "removed".
    assert not {"SESSION_MODEL", "RTH_BAR_SOURCE", "EXT_ENTRIES", "STALE_FRAME_GUARD",
                "FRESHNESS_BY_DATE", "TRAINING_DATA_SOURCE", "MARKETDATA_ASYNC"} & set(parity.PRODUCTION)


def test_it_sets_production_values(monkeypatch):
    parity.pin_production(monkeypatch)
    fields = {f.attr for f in config.FIELDS}
    for attr, value in parity.PRODUCTION.items():
        if attr in fields:
            assert getattr(config, attr) == value, attr


def test_a_local_env_value_is_replaced_by_the_schema_default(monkeypatch):
    monkeypatch.setattr(config, "MIN_REWARD_PCT", 99.0)
    parity.pin_production(monkeypatch)
    field = next(f for f in config.FIELDS if f.attr == "MIN_REWARD_PCT")
    assert config.MIN_REWARD_PCT == float(field.default)


def test_secrets_the_database_discord_and_the_isolated_modes_are_left_alone(monkeypatch):
    kept = {f.attr for f in config.FIELDS
            if f.sensitive or f.section == "Database" or f.section.startswith("Discord")}
    kept |= parity.ISOLATED
    assert {"DATABASE_URL", "FEED_POSTS_ENABLED", "ALPACA_API_KEY_ID"} <= kept
    before = {attr: getattr(config, attr) for attr in kept}
    parity.pin_production(monkeypatch)
    assert {attr: getattr(config, attr) for attr in kept} == before


def test_over_wins_over_the_default_and_the_isolation(monkeypatch):
    parity.pin_production(monkeypatch, MARKETDATA_ASYNC="shadow", STALE_FRAME_GUARD="log",
                          PROCESS_ROLE="bot")
    assert (config.MARKETDATA_ASYNC, config.STALE_FRAME_GUARD, config.PROCESS_ROLE) == (
        "shadow", "log", "bot")


def test_over_wins_over_production(monkeypatch):
    live = {f.attr for f in config.FIELDS} & set(parity.PRODUCTION)
    parity.pin_production(monkeypatch, **{attr: "over" for attr in live})
    assert {getattr(config, attr) for attr in live} <= {"over"}


@pytest.mark.parametrize("over", [{}, {"ALERT_EARLY_POST": "off"}])
def test_a_removed_switch_is_skipped(monkeypatch, over):
    _without(monkeypatch, "ALERT_EARLY_POST")
    parity.pin_production(monkeypatch, **over)
    assert not hasattr(config, "ALERT_EARLY_POST")


def test_an_unknown_name_raises(monkeypatch):
    with pytest.raises(AttributeError):
        parity.pin_production(monkeypatch, ALERT_EARLY_PSOT="off")


# --- goldens --------------------------------------------------------------------

def test_a_golden_round_trips(tmp_path):
    path = tmp_path / "golden" / "x.json"
    payload = {"b": [1, 2.5, None], "a": {"text": "Stop \u2192 2 %"}, "empty": []}
    parity.write_golden(path, payload, guards=("MARKETDATA_ASYNC",))
    parity.assert_golden(path, payload)
    assert b"\r" not in path.read_bytes()


@pytest.mark.parametrize("moved", [{"size": 10.01}, {"size": 10}, {"size": 10.0, "new": 1}, {}])
def test_any_moved_value_fails_and_shows_it(tmp_path, moved):
    path = tmp_path / "x.json"
    parity.write_golden(path, {"size": 10.0}, guards=())
    with pytest.raises(AssertionError, match="never the golden"):
        parity.assert_golden(path, moved)


def test_a_missing_golden_fails(tmp_path):
    with pytest.raises(AssertionError, match="record it before"):
        parity.assert_golden(tmp_path / "none.json", {})


def test_a_golden_is_never_rewritten(tmp_path):
    path = tmp_path / "x.json"
    parity.write_golden(path, 1, guards=())
    with pytest.raises(FileExistsError):
        parity.write_golden(path, 2, guards=())
    parity.assert_golden(path, 1)


def test_a_golden_is_not_recorded_after_its_switch_is_gone(monkeypatch, tmp_path):
    _without(monkeypatch, "ANALYSIS_CACHE")
    with pytest.raises(ValueError, match="ANALYSIS_CACHE"):
        parity.write_golden(tmp_path / "x.json", 1, guards=("ANALYSIS_CACHE",))
    assert not (tmp_path / "x.json").exists()


def test_a_value_json_cannot_hold_raises(tmp_path):
    with pytest.raises(TypeError):
        parity.write_golden(tmp_path / "x.json", {"at": object()}, guards=())
```

Run: `python scripts/dev/testrun.py file tests/dev/test_parity_helper.py`
Expected: FAIL at collection, `tests.parity` does not exist.

- [ ] **Step 2: Write the helper**

Create `tests/parity.py`:

```python
"""v280 parity helper: production's switch values, and goldens that are frozen.

A parity test runs one harness under ``pin_production`` and compares the result
with a golden recorded before any switch was removed. A removal must reproduce
the golden unchanged, so neither the test nor the golden is edited with it:
``pin_production`` skips a switch that has left ``config.FIELDS``."""
from __future__ import annotations

import difflib
import json
from pathlib import Path

from swingbot import config

#: attr -> the value production runs, for the fourteen switches v280 removes.
PRODUCTION: dict[str, object] = {
    "PLAN_ENGINE_V2": "on",
    "INTRADAY_MANAGER_V2": True,
    "INTRADAY_RTH_ONLY": True,
    "ALPACA_ENABLED": True,
    "PLAN_REBUILD_ENABLED": True,
    "TAPE_SHARED_ENABLED": True,
    "MARKETDATA_LAYER": "on",
    "DAILY_DELTA_FETCH": True,
    "ADMIN_REFRESHER": "on",
    "ADMIN_STORE_SNAPSHOT": "on",
    "ADMIN_PREBUILT_VIEWS": "on",
    "ANALYSIS_CACHE": "on",
    "STREAM_MONITOR": "on",
    "ALERT_EARLY_POST": "on",
}

#: Kept at tests/conftest.py's pin, because their default reaches the network
#: (SPY/^VIX) or rejects old-dated fixture frames. A harness that needs one passes it.
ISOLATED = frozenset({"BEAR_REGIME_MODE", "STALE_FRAME_GUARD", "FRESHNESS_BY_DATE"})

_MAX_DIFF_LINES = 60


def _fields() -> dict[str, config.Field]:
    return {f.attr: f for f in config.FIELDS}


def _pinned_to_default(field: config.Field) -> bool:
    if field.sensitive or field.attr in ISOLATED:
        return False
    return field.section != "Database" and not field.section.startswith("Discord")


def pin_production(monkeypatch, **over) -> None:
    """Schema defaults, then PRODUCTION, then `over`, whatever the local .env says.

    A switch v280 has removed is skipped, in `over` too. Any other name must
    exist on ``config`` (``monkeypatch`` raises), so a typo never passes.

    ``MARKETDATA_LAYER="on"`` reaches the shared store through
    ``config.DATABASE_URL``: the harness gives it a fake or test store."""
    fields = _fields()
    for field in fields.values():
        if _pinned_to_default(field):
            monkeypatch.setattr(config, field.attr, config._cast(field, field.default))
    for attr, value in {**PRODUCTION, **over}.items():
        if attr in PRODUCTION and attr not in fields:
            continue
        monkeypatch.setattr(config, attr, value)


def _dump(payload) -> str:
    """One canonical text. A value JSON cannot hold raises: a parity payload is
    plain data, and a silent str() would hide a type change."""
    return json.dumps(payload, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


def assert_golden(path: Path, payload) -> None:
    """`payload` equals the frozen golden, byte for byte in its canonical form."""
    path = Path(path)
    assert path.exists(), f"no golden at {path}: record it before the first removal"
    want, got = path.read_text(encoding="utf-8"), _dump(payload)
    if want == got:
        return
    diff = list(difflib.unified_diff(want.splitlines(), got.splitlines(),
                                     "golden", "now", lineterm="", n=2))
    raise AssertionError(f"{path.name} moved: fix the code, never the golden\n"
                         + "\n".join(diff[:_MAX_DIFF_LINES]))


def write_golden(path: Path, payload, *, guards: tuple[str, ...]) -> None:
    """Record a golden once. `guards` names the switches it protects: once one of
    them is gone, today's output can no longer stand for "before"."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"{path} is frozen; a parity golden is never rewritten")
    gone = sorted(set(guards) - set(_fields()))
    if gone:
        raise ValueError(f"{gone} already removed: too late to record {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump(payload), encoding="utf-8", newline="\n")
```

- [ ] **Step 3: Pin the old values for the suite**

`tests/conftest.py`, in `_pin_dotenv_settings`, directly after `monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")`:

```python
    # v280: production runs these seven on, and their schema defaults say so. The
    # suite was written against the old values, so it pins them; a test of the
    # live path switches its own on, and tests/parity.py switches all of them on.
    for attr in ("DAILY_DELTA_FETCH", "PLAN_REBUILD_ENABLED", "TAPE_SHARED_ENABLED"):
        monkeypatch.setattr(config, attr, False)
    for attr in ("STREAM_MONITOR", "ALERT_EARLY_POST", "ANALYSIS_CACHE", "MARKETDATA_ASYNC"):
        monkeypatch.setattr(config, attr, "off")
```

(The comment is true once V280-8 lands, in the next commit.)

- [ ] **Step 4: Run the tests**

```bash
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/test_config_v171_keys.py
python scripts/dev/testrun.py file tests/test_config_v263_keys.py
python scripts/dev/testrun.py file tests/marketdata/test_async_mode.py
python scripts/dev/testrun.py file tests/scanning/test_requote.py
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

Expected: every file `0 failed`.

- [ ] **Step 5: Commit**

```bash
git add tests/conftest.py tests/parity.py tests/dev/test_parity_helper.py
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): pin the old switch values for the suite; parity helper with production values and frozen goldens (V280-7)"
```

### Task V280-8: Eight defaults become production's value

**Model:** sonnet — mechanical edits, but a wrong default changes every install without the key.

**Files:**
- Modify: `swingbot/config.py` (eight `default=` values, three help texts), `.env.example`
- Modify: `tests/test_config_v171_keys.py`, `tests/test_config_v262_keys.py`, `tests/test_config_v263_keys.py`, `tests/analysis_cache/test_structure_cache.py`
- Create: `tests/test_config_v280_keys.py`
- Modify: `docs/deploy/DEPLOY_HETZNER.md`, `docs/claude/known-traps.md`, `AGENTS.md`

**Interfaces:**
- Consumes: V280-1's `G3:` line (all eight equal their target, or the partner's answer); V280-7's pins.
- Produces: `tests/test_config_v280_keys.py::V280_DEFAULTS: dict[str, str]`. Each removal deletes its switch's row.

Production sets all eight in its `.env`, so nothing changes there. What changes: a fresh install, and any machine
whose `.env` misses a key. One side effect needs saying in the docs: Alpaca allows one trade stream per account, so
a second compose `bot` container on the same keys would now compete with production for it. A bot started outside
compose never connects (`PROCESS_ROLE`).

`_MODE_FALLBACK` is not touched: a mistyped value still means `off` (index Handoff, call 2). A key V280-1 found at
another value is left out of every step below, `V280_DEFAULTS` included.

- [ ] **Step 1: Write the failing test**

Create `tests/test_config_v280_keys.py`:

```python
"""v280: eight defaults are the value production runs, and no other default moved."""
import logging
import pathlib

import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode

REPO = pathlib.Path(__file__).resolve().parents[1]

#: key -> default. A removal task deletes its switch's row.
V280_DEFAULTS: dict[str, str] = {
    "DAILY_DELTA_FETCH": "true",
    "PLAN_REBUILD_ENABLED": "true",
    "TAPE_SHARED_ENABLED": "true",
    "MARKETDATA_LAYER": "on",
    "STREAM_MONITOR": "on",
    "ALERT_EARLY_POST": "on",
    "ANALYSIS_CACHE": "on",
    "MARKETDATA_ASYNC": "on",
}

#: Deliberately not moved: emergency switches, a live selector, a recorded
#: exception (AVWAP) and a switch production turned off again (simple-first).
UNMOVED = {
    "SESSION_MODEL": "23x5", "RTH_BAR_SOURCE": "provider", "EXT_ENTRIES": "on",
    "STALE_FRAME_GUARD": "on", "FRESHNESS_BY_DATE": "on", "TRAINING_DATA_SOURCE": "alpaca",
    "AVWAP_LEVELS_ENABLED": "true", "ALERT_SIMPLE_FIRST": "off",
}


def _field(key):
    return next(f for f in config.FIELDS if f.key == key)


@pytest.mark.parametrize("key,default", sorted({**V280_DEFAULTS, **UNMOVED}.items()))
def test_the_default(key, default):
    assert _field(key).default == default


@pytest.mark.parametrize("key", sorted(V280_DEFAULTS))
def test_the_default_switches_the_feature_on(key):
    assert config._cast(_field(key), _field(key).default) in (True, "on")


@pytest.mark.parametrize("key", sorted(V280_DEFAULTS))
def test_env_example_ships_the_same_value(key):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{key}={V280_DEFAULTS[key]}\n" in text


@pytest.mark.parametrize("key", sorted(k for k, v in V280_DEFAULTS.items() if v == "on"))
def test_a_typo_still_means_off(key):
    """v280 moved defaults only: a mistyped value keeps falling back to off."""
    assert config._cast(_field(key), "onn") == "off"


def test_the_async_default_runs_without_an_error(monkeypatch, caplog):
    """MARKETDATA_ASYNC=on is refused, with an ERROR, unless the layer is on: the
    two defaults have to agree."""
    async_mode.reset_warned()
    for key in {"MARKETDATA_LAYER", "MARKETDATA_ASYNC"} & set(V280_DEFAULTS):
        monkeypatch.setattr(config, key, config._cast(_field(key), _field(key).default))
    with caplog.at_level(logging.ERROR, logger=async_mode.log.name):
        assert async_mode.effective_mode() == "on"
    assert not caplog.records
```

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`
Expected: FAIL for the eight keys; every `UNMOVED` case passes. If an `UNMOVED` case fails, someone changed that
default: stop and ask.

- [ ] **Step 2: Move the defaults in `swingbot/config.py`**

| Field | `default=` from | to |
|---|---|---|
| `ALERT_EARLY_POST` | `"off"` | `"on"` |
| `STREAM_MONITOR` | `"off"` | `"on"` |
| `MARKETDATA_LAYER` | `"off"` | `"on"` |
| `DAILY_DELTA_FETCH` | `"false"` | `"true"` |
| `PLAN_REBUILD_ENABLED` | `"false"` | `"true"` |
| `TAPE_SHARED_ENABLED` | `"false"` | `"true"` |
| `MARKETDATA_ASYNC` | `"off"` | `"on"` |
| `ANALYSIS_CACHE` | `"off"` | `"on"` |

`ALERT_SIMPLE_FIRST`, directly below `ALERT_EARLY_POST`, keeps `"off"`. Three help texts would become wrong:

- `ALERT_EARLY_POST`: `alerts post once the whole scan finishes (today).` → `alerts post once the whole scan finishes.`
- `DAILY_DELTA_FETCH`: `Off: today's crawl.` → `Off: the pre-v171 crawl.`
- `STREAM_MONITOR`: `so a dev instance never connects.` →
  `so a second bot container on the same keys must set 'off'.`

- [ ] **Step 3: The same values in `.env.example`**

```text
# v263: 'on' posts each alert as its ticker is analysed in the session scan (outbox path).
# 'off' keeps the post-scan batch. Default on since v280. Read once per scan; SIGHUP never changes it mid-scan.
ALERT_EARLY_POST=on
```

```text
# A print is a wake-up for the monitors, never a fill. 'off' closes the socket at the next 60 s resync.
# Default on since v280. Alpaca allows one stream per account: a second bot container on the same keys sets off.
STREAM_MONITOR=on
```

In the v171 block, after the `# Production: count since …` line:

```text
# All four default on since v280, like production.
MARKETDATA_LAYER=on
DAILY_DELTA_FETCH=true
PLAN_REBUILD_ENABLED=true
TAPE_SHARED_ENABLED=true
```

In the v262 block (the last comment line is replaced):

```text
# Production runs on since 2026-12-21 (V262-25); the default is on since v280 (docs/deploy/DEPLOY_HETZNER.md).
MARKETDATA_ASYNC=on
```

```text
# v245 analysis prefix cache: off | on. Alerts are byte-identical in both;
# off is the rollback switch (slower scans). Default on since v280.
ANALYSIS_CACHE=on
```

- [ ] **Step 4: Correct the older key tests**

- `tests/test_config_v171_keys.py`, `V171_FIELDS`: `("select", "on")` for `MARKETDATA_LAYER`; `("checkbox", "true")`
  for `DAILY_DELTA_FETCH`, `PLAN_REBUILD_ENABLED` and `TAPE_SHARED_ENABLED`.
- `tests/test_config_v262_keys.py`, `V262_FIELDS["MARKETDATA_ASYNC"]`: second element `"on"`; its options stay.
- `tests/test_config_v263_keys.py`, `V263_FIELDS`: third element `"on"` for `ALERT_EARLY_POST` and `STREAM_MONITOR`.
- `tests/analysis_cache/test_structure_cache.py`: `assert fields["ANALYSIS_CACHE"].default == "on"`.

Every "a typo falls back to off" assertion in these files stays as it is.

- [ ] **Step 5: Documentation**

`docs/deploy/DEPLOY_HETZNER.md`:

- § v245: `` The code default is `off`: an `.env` that loses the key scans uncached. `` →
  `` The code default is `on` since v280, so an `.env` that loses the key still scans with the cache. ``
- § v262 table: `` deploy default `off` `` → `` code default `on` since v280 ``.
- § v263 Rollback: replace from ``Never set `STREAM_MONITOR=on` on a`` to the end of that paragraph with

```text
Both switches default to `on` since
v280. Alpaca allows one stream socket per account. A bot started outside
compose never connects (`PROCESS_ROLE`), but a second compose `bot` container
on the same Alpaca keys would: set `STREAM_MONITOR=off` in its `.env`.
```

`docs/claude/known-traps.md`:

- § Analysis prefix cache: ``production `on` since 2026-12-04)`` becomes
  ``production `on` since 2026-12-04, code default `on` since v280)``.
- § Early alert path, "One Alpaca websocket per account": after ``**and** `config.PROCESS_ROLE == "bot"`.`` add
  ``The switch defaults to `on` since v280, so a second compose `bot` container on the same keys must set it `off`.``
- directly before `## Async market-data path (v262)` add:

```markdown
## Eight fetch and posting switches default on, the test suite pins them off (v280)

`DAILY_DELTA_FETCH`, `MARKETDATA_LAYER`, `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED`, `STREAM_MONITOR`, `ALERT_EARLY_POST`, `ANALYSIS_CACHE` and `MARKETDATA_ASYNC` default to production's value. `tests/conftest.py::_pin_dotenv_settings` pins the old value for every test, so a green test says nothing about the live path unless it switches its own on or uses `tests/parity.py::pin_production`. The pins are in-process: a spawned worker or a script run from a test imports `config` afresh and gets the defaults.

```

`AGENTS.md`, the `known-traps.md` bullet: replace `` (no alert withdrawal; `off` = byte-identical; `` with
`` (no alert withdrawal; v280: tests pin off; ``. It is shorter on purpose: `AGENTS.md` had no room left on
2026-12-23 (`tests/dev/test_agents_md_size.py`, 32,768 bytes).

- [ ] **Step 6: Run the tests**

```bash
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/test_config_v171_keys.py
python scripts/dev/testrun.py file tests/test_config_v262_keys.py
python scripts/dev/testrun.py file tests/test_config_v263_keys.py
python scripts/dev/testrun.py file tests/test_config_v273_keys.py
python scripts/dev/testrun.py file tests/analysis_cache/test_structure_cache.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py
python scripts/dev/testrun.py suite market-data
```

Expected: `0 failed` everywhere. The `market-data` suite is the one with spawned workers, which see the new defaults
instead of the pins: a failure there is a test that relied on the old default in a child process. Fix it by passing
the value to the child, never by moving a default back. If `test_agents_md_size.py` fails, check it on `main`
without this change first: if it was already over the limit, report that instead of condensing other sessions' text.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v280_keys.py tests/test_config_v171_keys.py tests/test_config_v262_keys.py tests/test_config_v263_keys.py tests/analysis_cache/test_structure_cache.py docs/deploy/DEPLOY_HETZNER.md docs/claude/known-traps.md AGENTS.md
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(v280): eight switch defaults match production; a lost .env line no longer brings the old path back (V280-8)"
```
