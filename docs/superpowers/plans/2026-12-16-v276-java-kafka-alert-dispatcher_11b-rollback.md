# v276 — Java 25 + Kafka alert dispatcher, part 11b: rollback wiring

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Task V276-42b, the second half of ledger row V276-42, moved here from part file `_11-infra.md` for the 1500-line cap. Part 11's header (contracts consumed, decisions on the drain) applies: the drain runs inside the bot container from a script piped on stdin, and returns 3 when the bot is not running unless `DISPATCHER_DRAIN=skip`. Every task verifies with `python scripts/dev/testrun.py file <test>`. No task runs the full suite. The controller commits.

# Phase 11 — Infra: rollback wiring

### Task V276-42b: Both rollback scripts drain first, then stop the dispatcher stack

**Model:** sonnet — marker-located edits to two VM-only scripts and their shape tests; every line and its position is pinned below.

Second half of ledger row V276-42 (split at the 20 KB cap). The Handoff rule holds: each rollback script's shape test is updated in the same commit as the script.

**Files:**
- Modify: `scripts/ops/rollback_to.sh`
- Modify: `scripts/ops/rollback_code.sh`
- Modify: `tests/rollback/test_rollback_to_shape.py`
- Modify: `tests/rollback/test_rollback_code_shape.py`

**Interfaces:**
- Consumes: V276-42's `scripts/ops/lib_dispatcher.sh` (`dispatcher_drain <script>` → 0 / 3, `dispatcher_pin_python`, `dispatcher_stop`) and `scripts/ops/drain_alert_handoffs.py`.
- Produces: `rollback_to.sh` exits **3** when the drain fails (nothing restored, `.env` now on `python`). `rollback_code.sh` refuses with **2** through `refuse`, keeping its exit contract (3 already means "no-op"). `rollback_code.sh` gains the function `drain_dispatcher`.

**Decisions this task pins (spec § Rollback):**
- **Where the drain runs.** In `rollback_to.sh` it runs after the dry-run exit and the "started" log line, before the step-2 checkpoint, so a failed drain stops before any backup or restore. In `rollback_code.sh` it runs after the ERR trap and the "started" log line, before `pull_and_probe`, while `SWITCHING` is still 0. A refusal there never calls `restore_previous`. The drill skips it, because its scratch project runs no bot.
- **Where the code comes from.** `rollback_code.sh` fetches both files from `$TOOLS_REF` into `$WORK`, beside the planner modules, so an older checkout that lacks them still drains. `rollback_to.sh` changes no code, so it sources the library from the tree.
- **After the restored `.env`.** `rollback_to.sh` calls `dispatcher_pin_python` right after `cat "$env_file" > .env`. A target `.env` written in `java` mode would otherwise start the bot relaying to a stopped broker.
- **Nothing restarts the dispatcher stack.** A target older than v276 has no such services. On a newer target, starting it again is a rollout decision for the partner through `mirror-prod`.

- [ ] **Step 1: Update the shape tests (failing)**

`tests/rollback/test_rollback_to_shape.py`: replace `test_the_steps_run_in_the_spec_order` and add three tests:

```python
def test_the_steps_run_in_the_spec_order(src):
    markers = [
        "pitr_resolve.py",                                 # 1 + 3 refuse / resolve
        'if [ "$DRY_RUN" = 1 ]',                           # --dry-run stops here
        "if ! dispatcher_drain scripts/ops/drain_alert_handoffs.py; then",   # v276: drain first
        "--type=diff backup",                              # 2 checkpoint of now
        "scripts/ops/restic_hourly.sh",
        "\ndispatcher_stop\n",                             # v276: the dispatcher stack, then
        "docker compose stop bot admin refresher",                   # 4
        "restic restore",                                  # 5
        'cat "$env_file" > .env',                          # 6 (in place)
        "\ndispatcher_pin_python",                         # v276: never java after a restore
        "env_set.py SWING_BOT_IMAGE",
        "--type=time",                                     # 7
        "scan_paused",                                     # 8 pause before start
        "docker compose up -d --no-build --wait $SERVICES",  # 9
    ]
    positions = [src.index(marker) for marker in markers]
    assert positions == sorted(positions)


def test_the_dispatcher_library_is_sourced_from_the_tree_before_any_step(src):
    source = ". scripts/ops/lib_dispatcher.sh"
    assert source in src
    assert src.index("cd /opt/swing-bot") < src.index(source) < src.index("pitr_resolve.py")


def test_an_undrained_hand_off_stops_the_rollback_with_exit_3(src):
    start = src.index("if ! dispatcher_drain")
    block = src[start:src.index("\nfi\n", start)]
    assert "exit 3" in block and "DISPATCHER_DRAIN=skip" in block
    assert 'stopped: hand-offs not drained" >> "$LOG"' in block


def test_the_broker_volume_survives_the_rollback(src):
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    assert "kafkadata" not in code   # named only in comments: nothing removes it
    assert "down" not in code and "volume rm" not in code
```

`tests/rollback/test_rollback_code_shape.py`:
- In `test_the_planner_modules_come_from_the_tools_ref`, the `TOOLS=` pin becomes
  `'TOOLS="rollback_plan.py rollback_migrations.py rollback_checks.py rollback_window.py drain_alert_handoffs.py lib_dispatcher.sh"'`.
- In `test_the_rollback_steps_run_in_the_spec_order`, insert `"drain_dispatcher"` between `"trap 'on_error $LINENO' ERR"` and `"pull_and_probe"`.
- Add:

```python
def test_the_dispatcher_library_comes_from_the_tools_ref(src):
    m = body(src, "main")
    assert m.index("fetch_tools") < m.index('. "$WORK/lib_dispatcher.sh"')


def test_the_drain_refuses_before_the_switch_and_the_drill_skips_it(src):
    d = body(src, "drain_dispatcher")
    order = ['if [ "$DRILL" = 1 ]; then log "drill: dispatcher drain skipped"; return 0; fi',
             'dispatcher_drain "$WORK/drain_alert_handoffs.py"', "|| refuse", "dispatcher_stop"]
    pos = [d.index(x) for x in order]
    assert pos == sorted(pos)
    b = body(src, "run_rollback")
    assert b.index("drain_dispatcher") < b.index("SWITCHING=1")   # a refusal never restores


def test_the_header_names_the_two_keys_the_drain_sets(src):
    head = src[:src.index("set -Eeuo pipefail")]
    assert "ALERT_DELIVERY=python" in head and "PLAN_EVENTS_PUBLISH=off" in head
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_to_shape.py`
Expected: FAIL — `ValueError: substring not found` for the `dispatcher_drain` marker and the library source line.

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_code_shape.py`
Expected: FAIL — the `TOOLS=` pin, `drain_dispatcher` (no such function) and the header test.

- [ ] **Step 3: Implement in `scripts/ops/rollback_to.sh`**

Directly after `cd /opt/swing-bot`:

```bash
# v276: the alert-dispatcher drain and stop (spec Rollback). This script changes no code,
# so the library comes from the tree it runs in.
. scripts/ops/lib_dispatcher.sh
```

After the line `echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) rollback to $TARGET started (git $git_sha)" >> "$LOG"`:

```bash

# v276, drain first: python delivery and no domain events, SIGHUP, then wait up to 60 s
# until no undelivered row is handed off to the dispatcher. An image older than v276 knows
# neither handed_off_at nor the nonces, so a row still handed off stops here for the partner.
if ! dispatcher_drain scripts/ops/drain_alert_handoffs.py; then
  echo "STOP: alert hand-offs did not drain (report above). ALERT_DELIVERY is python now;" >&2
  echo "  re-run once they clear, or read notify_queue and re-run with DISPATCHER_DRAIN=skip." >&2
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) rollback to $TARGET stopped: hand-offs not drained" >> "$LOG"
  exit 3
fi
```

Replace the step-4 block with:

```bash
# 4. Stop the writers. v276: the dispatcher stack first (alert-dispatcher, kafka); the
# drain above left nothing handed off, and kafkadata is kept for a later re-enable.
dispatcher_stop
docker compose stop bot admin refresher
```

After `cat "$env_file" > .env`:

```bash
dispatcher_pin_python   # v276: a target .env written in java mode must not start relaying
```

Extend the header's "Not rolled back, by design" sentence to read: `… Discord messages already posted, logs, telemetry, caches, and (v276) the dispatcher stack, which stays stopped with kafkadata kept.`

- [ ] **Step 4: Implement in `scripts/ops/rollback_code.sh`**

The header's `Never touched:` sentence becomes: `Never touched: Postgres contents, the db container, .env beyond the SWING_BOT_IMAGE pin and (v276) the drain's ALERT_DELIVERY=python / PLAN_EVENTS_PUBLISH=off, the market data cache.` After `# Exit: 0 pass, …` add: `# A drain refusal (2) has already set ALERT_DELIVERY=python and stopped nothing.`

`TOOLS="rollback_plan.py rollback_migrations.py rollback_checks.py rollback_window.py drain_alert_handoffs.py lib_dispatcher.sh"`

A new function after `safety_backup()`:

```bash
drain_dispatcher() {   # v276 spec Rollback: before the image switch; the drill runs no bot
  if [ "$DRILL" = 1 ]; then log "drill: dispatcher drain skipped"; return 0; fi
  dispatcher_drain "$WORK/drain_alert_handoffs.py" \
    || refuse "alert hand-offs did not drain (report above); ALERT_DELIVERY is python now -- re-run once they clear, or with DISPATCHER_DRAIN=skip after reading notify_queue"
  dispatcher_stop
  log "dispatcher stack stopped after the drain (ALERT_DELIVERY=python); start it again through mirror-prod"
}
```

In `run_rollback`, between `log "rollback to $SHA started (from $FROM_SHA; reason: $REASON)"` and `pull_and_probe`:

```bash
  drain_dispatcher
```

In `main`, directly after `fetch_tools`:

```bash
  . "$WORK/lib_dispatcher.sh"
```

The `|| refuse` keeps `dispatcher_drain`'s non-zero return out of the ERR trap: bash runs neither errexit nor the ERR trap for a command on the left of `||`. `refuse` then exits 2 with `SWITCHING` still 0, so `restore_previous` never runs.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_to_shape.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_code_shape.py`
Expected: PASS. That includes `test_the_script_parses`, every `BAD_ARGS` case (sourcing happens after `parse_args` and the re-exec, so a bad argument still touches nothing), and `test_it_never_touches_schema_db_image_env_contents_or_market_data` (the stop lives in the library, and every `docker compose up` still carries `--no-deps`).

Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_dispatcher_drain.py`
Expected: PASS (unchanged).

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/rollback_to.sh scripts/ops/rollback_code.sh tests/rollback/test_rollback_to_shape.py tests/rollback/test_rollback_code_shape.py
git commit -m "feat(v276): rollback scripts drain dispatcher hand-offs before stopping anything"
```
