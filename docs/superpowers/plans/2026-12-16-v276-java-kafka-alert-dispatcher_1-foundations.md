# v276 — Java 25 + Kafka alert dispatcher, part 1: foundations (V276-0..V276-4)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Scope of this part: the v273 gate, the eleven config keys and their two
refusal enforcers, the two new dependencies with the `kafka` test marker and
broker fixture, HKDF/HMAC envelope signing on the stdlib, and the three wire
contracts (JSON Schemas) with their Python validator. V276-1..V276-4 share no
file and form wave 1; none starts before V276-0 passes.

# Phase 1 — Gate and foundations

### Task V276-0: Gate: v273 merged on `main`, its contracts as planned

**Model:** haiku — a read-only checklist of `git` and `git grep` commands with one documented outcome per result.

**Files:**
- Modify (only when a name differs): `docs/superpowers/plans/2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md` § `## Handoff`

**Interfaces:**
- Consumes: v273's planned contracts (index Global Constraints, first line).
- Produces: nothing in code. Either the plan proceeds with every v273 name as planned, or `## Handoff` carries one dated bullet per realised name that differs, which every later task uses instead. When v273 is not merged, the plan stops here.

This task runs on `main` in the main checkout, never in a worktree, because it
reads `main`'s history and edits the plan index.

- [ ] **Step 1: Check v273 is merged on `main`**

Run:

```bash
git fetch origin main --quiet
git log origin/main --oneline --grep "v273" | head -20
ls docs/superpowers/plans/implemented/ | grep -- "-v273-" || echo "v273 plan NOT in implemented/"
ls docs/superpowers/plans/no-lift/ 2>/dev/null | grep -- "-v273-" && echo "v273 CLOSED NO-LIFT"
```

Expected: several `v273` commits on `origin/main` (feature commits, not only
`docs(v273)` ones) and the v273 plan files under `plans/implemented/`.

**If the plan is not under `implemented/`, or only `docs(v273)` commits
exist:** stop, change nothing, and return
`BLOCKED: v273 is not merged on main; v276 waits for it (V276-0)`.
**If v273 sits under `no-lift/` or was reshaped:** stop and return
`BLOCKED: v273 closed no-lift/reshaped; the relay and result tasks (V276-9..V276-18) must be re-planned against the merged code`.

- [ ] **Step 2: Check every planned v273 name exists**

Run, from the repo root:

```bash
python - <<'EOF'
import subprocess
CHECKS = [
    ("swingbot/core/db/repositories/notify_queue.py", "def rehold("),
    ("swingbot/core/db/repositories/notify_queue.py", "def fill_full_payload("),
    ("swingbot/commands/scanning/alert_delivery.py", "def _phase("),
    ("swingbot/commands/scanning/alert_delivery.py", "REHOLD ="),
    ("swingbot/commands/scanning/alert_delivery.py", "REHOLD_UPDATES"),
    ("swingbot/commands/scanning/alert_delivery.py", "SIMPLE_DONE_AT"),
    ("swingbot/config.py", "\"ALERT_FULL_HOLD_S\""),
    ("swingbot/commands/scanning/lifecycle_delivery.py", "reheld"),
]
KEYS = ("full_pending", "simple_done_at", "mirror_posted")
PHASES = ("\"simple\"", "\"full_after_simple\"", "\"two_phase\"")
missing = []
for path, needle in CHECKS:
    if needle not in open(path, encoding="utf-8").read():
        missing.append(f"{path}: {needle}")
hits = subprocess.run(["git", "grep", "-n", "-e", "full_pending", "-e", "simple_done_at",
                       "-e", "mirror_posted", "--", "swingbot/"],
                      capture_output=True, text=True).stdout
missing += [f"payload key {k}" for k in KEYS if k not in hits]
delivery = open("swingbot/commands/scanning/alert_delivery.py", encoding="utf-8").read()
missing += [f"_phase value {p}" for p in PHASES if p not in delivery]
print("\n".join(missing) or "ALL v273 CONTRACTS PRESENT")
EOF
git grep -n "def rehold" -A3 swingbot/core/db/repositories/notify_queue.py
```

Expected: `ALL v273 CONTRACTS PRESENT`, and the `rehold` signature reads
`rehold(self, event_id, token, *, now, hold_s, updates=None, ...)` (extra
trailing keyword arguments such as `conn=None` are fine).

- [ ] **Step 3: Record each deviation in `## Handoff` (only if Step 2 listed any)**

For every missing line, find the realised name with
`git grep -n "<planned name's stem>" -- swingbot/` and append one bullet under
the index's `## Handoff`, below the existing entries, in exactly this shape:

```markdown
- 2026-MM-DD, V276-0 (v273 realised names; later tasks use these):
  - `alert_delivery.REHOLD_UPDATES` is realised as `alert_delivery.<real name>` (`swingbot/commands/scanning/alert_delivery.py:<line>`).
```

A planned contract with **no** realised counterpart (behaviour missing, not
just renamed) is not a deviation to record: return
`BLOCKED: v273 merged without <name>; V276-9..V276-18 need re-planning`.
Change nothing else in the index.

- [ ] **Step 4: Commit (only if Step 3 wrote a bullet)**

```bash
git add docs/superpowers/plans/2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md
git commit -m "docs(v276): V276-0 records v273's realised contract names"
```

With no deviation there is nothing to commit; report `V276-0 passed, v273 contracts as planned`.

### Task V276-1: Config: eleven v276 keys and two refusal enforcers

**Model:** sonnet — a schema change across a 2400-line module with two coupling enforcers wired into `_apply_env`; the pattern exists but the placement and refusal semantics must be exact.

**Files:**
- Modify: `swingbot/config.py` (`FIELDS` after `BEAR_REGIME_MODE`, before `# --- Database ---`; `_MODE_VALUES`, `_MODE_FALLBACK`; new functions after `enforce_gap_reclaim_coupling`; `_apply_env` tail)
- Modify: `.env.example` (new block before `# --- Database ---`)
- Create: `tests/test_config_v276_keys.py` (suite `config`)

**Interfaces:**
- Consumes: `config.Field`, `config._cast`, `config._settle_change(changed, attr, before)`, the `enforce_gap_reclaim_coupling` shape (log ERROR, reset the global, return True).
- Produces (all hot-reloadable except where noted):
  - `config.ALERT_DELIVERY: str` (`"python"`/`"shadow"`/`"java"`), `config.DELIVERY_MODES = ("python", "shadow", "java")`
  - `config.ALERT_HANDOFF_DEADLINE_S: int` (20), `config.ALERT_HELD_MAX_S: int` (300)
  - `config.ALERT_SHADOW_CHANNEL_ID: str` (""), `config.KAFKA_BOOTSTRAP: str` (`"kafka:9092"`)
  - `config.PLAN_EVENTS_PUBLISH: str` (`"off"`/`"on"`), `config.PLAN_EVENTS_SINCE: str` ("")
  - `config.ALERT_SIGNING_SECRET: str`, `config.ALERT_SIGNING_SECRET_PREVIOUS: str` (both `sensitive=True`, "")
  - `config.ALERT_SHADOW_DISCORD_TOKEN: str` (`sensitive=True`, `hot_reloadable=False`, ""), `config.KAFKA_TEST_BOOTSTRAP: str` ("")
  - `config.plan_events_since() -> datetime | None` — aware UTC; `None` when empty, unparseable, or without an offset
  - `config.enforce_plan_events_cutoff() -> bool`, `config.enforce_alert_delivery_secret() -> bool` — True when they reset a value

- [ ] **Step 1: Write the failing test `tests/test_config_v276_keys.py`**

```python
"""v276: the "Alert Dispatcher" config section and its two refusals (spec § Delivery mode flag and config)."""
import logging
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_default_cast_contract import ConfigKeyDefaultCastContract
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract

#: attr -> (type, default, sensitive, hot_reloadable), in FIELDS order. Key == attr.
V276_FIELDS = {
    "ALERT_DELIVERY": ("select", "python", False, True),
    "ALERT_HANDOFF_DEADLINE_S": ("number", "20", False, True),
    "ALERT_HELD_MAX_S": ("number", "300", False, True),
    "ALERT_SHADOW_CHANNEL_ID": ("text", "", False, True),
    "KAFKA_BOOTSTRAP": ("text", "kafka:9092", False, True),
    "PLAN_EVENTS_PUBLISH": ("select", "off", False, True),
    "PLAN_EVENTS_SINCE": ("text", "", False, True),
    "ALERT_SIGNING_SECRET": ("password", "", True, True),
    "ALERT_SIGNING_SECRET_PREVIOUS": ("password", "", True, True),
    "ALERT_SHADOW_DISCORD_TOKEN": ("password", "", True, False),
    "KAFKA_TEST_BOOTSTRAP": ("text", "", False, True),
}
CAST_DEFAULTS = {"ALERT_DELIVERY": "python", "ALERT_HANDOFF_DEADLINE_S": 20,
                 "ALERT_HELD_MAX_S": 300, "ALERT_SHADOW_CHANNEL_ID": "",
                 "KAFKA_BOOTSTRAP": "kafka:9092", "PLAN_EVENTS_PUBLISH": "off",
                 "PLAN_EVENTS_SINCE": "", "ALERT_SIGNING_SECRET": "",
                 "ALERT_SIGNING_SECRET_PREVIOUS": "", "ALERT_SHADOW_DISCORD_TOKEN": "",
                 "KAFKA_TEST_BOOTSTRAP": ""}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V276_FIELDS))
def test_field_shape(attr):
    field = _field(attr)
    kind, default, sensitive, hot = V276_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Alert Dispatcher", kind, default)
    assert field.sensitive is sensitive
    assert field.hot_reloadable is hot
    assert field.help.startswith("v276. ")
    assert attr not in config.searchable_attrs()


def test_section_sits_after_bear_regime_and_before_the_database():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("BEAR_REGIME_MODE") + 1
    assert attrs[start:start + len(V276_FIELDS)] == list(V276_FIELDS)
    assert attrs[start + len(V276_FIELDS)] == "DATABASE_URL"


def test_delivery_modes_and_a_typo_falls_back_to_python():
    field = _field("ALERT_DELIVERY")
    assert config.DELIVERY_MODES == ("python", "shadow", "java")
    assert [value for value, _label in field.options] == list(config.DELIVERY_MODES)
    assert config._MODE_VALUES["ALERT_DELIVERY"] == config.DELIVERY_MODES
    assert config._cast(field, "JAVA") == "java"
    assert config._cast(field, "kafka") == "python"


def test_publish_switch_and_a_typo_stays_off():
    field = _field("PLAN_EVENTS_PUBLISH")
    assert [value for value, _label in field.options] == ["off", "on"]
    assert config._cast(field, "yes") == "off"


@pytest.mark.parametrize("attr, lo, hi", [("ALERT_HANDOFF_DEADLINE_S", 5, 120),
                                          ("ALERT_HELD_MAX_S", 60, 3600)])
def test_number_bounds(attr, lo, hi):
    field = _field(attr)
    assert (field.min, field.max, field.step) == (lo, hi, 1)


@pytest.mark.parametrize("raw, expected", [
    ("", None),
    ("not-a-date", None),
    ("2026-12-20T00:00:00", None),  # no offset: refused, never guessed
    ("2026-12-20T00:00:00Z", datetime(2026, 12, 20, tzinfo=timezone.utc)),
    ("2026-12-20T01:30:00+01:00", datetime(2026, 12, 20, 0, 30, tzinfo=timezone.utc)),
])
def test_plan_events_since(monkeypatch, raw, expected):
    monkeypatch.setattr(config, "PLAN_EVENTS_SINCE", raw)
    got = config.plan_events_since()
    assert got == expected
    if got is not None:
        assert got.utcoffset() == timedelta(0)


@pytest.mark.parametrize("publish, since, refused", [
    ("on", "", True), ("on", "garbage", True), ("on", "2026-12-20T00:00:00Z", False),
    ("off", "", False),
])
def test_cutoff_enforcer(monkeypatch, caplog, publish, since, refused):
    monkeypatch.setattr(config, "PLAN_EVENTS_PUBLISH", publish)
    monkeypatch.setattr(config, "PLAN_EVENTS_SINCE", since)
    with caplog.at_level(logging.ERROR, logger=config.log.name):
        assert config.enforce_plan_events_cutoff() is refused
    assert config.PLAN_EVENTS_PUBLISH == ("off" if refused else publish)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == (1 if refused else 0)


@pytest.mark.parametrize("mode, secret, refused", [
    ("shadow", "", True), ("java", "", True), ("java", "s3cret", False),
    ("shadow", "s3cret", False), ("python", "", False),
])
def test_secret_enforcer(monkeypatch, caplog, mode, secret, refused):
    monkeypatch.setattr(config, "ALERT_DELIVERY", mode)
    monkeypatch.setattr(config, "ALERT_SIGNING_SECRET", secret)
    monkeypatch.setattr(config, "ALERT_SIGNING_SECRET_PREVIOUS", "old-s3cret-value")
    with caplog.at_level(logging.ERROR, logger=config.log.name):
        assert config.enforce_alert_delivery_secret() is refused
    assert config.ALERT_DELIVERY == ("python" if refused else mode)
    assert "old-s3cret-value" not in caplog.text
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == (1 if refused else 0)


def test_apply_env_runs_both_refusals_and_settles_the_change_log(monkeypatch):
    for attr in ("ALERT_DELIVERY", "ALERT_SIGNING_SECRET", "PLAN_EVENTS_PUBLISH",
                 "PLAN_EVENTS_SINCE"):
        monkeypatch.setattr(config, attr, CAST_DEFAULTS[attr])
    monkeypatch.setenv("ALERT_DELIVERY", "java")
    monkeypatch.setenv("ALERT_SIGNING_SECRET", "")
    monkeypatch.setenv("PLAN_EVENTS_PUBLISH", "on")
    monkeypatch.setenv("PLAN_EVENTS_SINCE", "")
    changed = config._apply_env()
    assert config.ALERT_DELIVERY == "python"
    assert config.PLAN_EVENTS_PUBLISH == "off"
    assert "ALERT_DELIVERY" not in changed
    assert "PLAN_EVENTS_PUBLISH" not in changed


def test_apply_env_keeps_a_valid_java_mode(monkeypatch):
    for attr in ("ALERT_DELIVERY", "ALERT_SIGNING_SECRET"):
        monkeypatch.setattr(config, attr, CAST_DEFAULTS[attr])
    monkeypatch.setenv("ALERT_DELIVERY", "java")
    monkeypatch.setenv("ALERT_SIGNING_SECRET", "s3cret")
    changed = config._apply_env()
    assert config.ALERT_DELIVERY == "java"
    assert changed["ALERT_DELIVERY"] == ("python", "java")


class TestConfigKeyDefaultCastContract(ConfigKeyDefaultCastContract):
    @pytest.fixture(params=registry_params(sorted(V276_FIELDS)))
    def default_cast(self, request):
        return (request.param, CAST_DEFAULTS[request.param])


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params(sorted(V276_FIELDS)))
    def env_line(self, request):
        return f"{request.param}={V276_FIELDS[request.param][1]}"
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/test_config_v276_keys.py`
Expected: FAIL — `StopIteration` in `_field` (no such Field) and `AttributeError: ... has no attribute 'DELIVERY_MODES'`.

- [ ] **Step 3: Add the eleven `Field` rows in `swingbot/config.py`**

Insert a `# --- Alert Dispatcher (v276) ---` block directly after the
`BEAR_REGIME_MODE` Field and before `# --- Database ---`, in the order of
`V276_FIELDS`, section `"Alert Dispatcher"`, `search_class` left at its
`"excluded"` default. Types, defaults, `sensitive`, `hot_reloadable` exactly
as in the test table; `ALERT_HANDOFF_DEADLINE_S` `min=5, max=120, step=1`;
`ALERT_HELD_MAX_S` `min=60, max=3600, step=1`; `ALERT_DELIVERY` options
`[("python", "Python -- the bot posts, no Kafka traffic"), ("shadow", "Shadow -- the bot posts; Java re-posts a copy to the shadow channel"), ("java", "Java -- the bot hands every row to the dispatcher")]`;
`PLAN_EVENTS_PUBLISH` options `["off", "on"]`. Every `help` starts `"v276. "`
and says, in one or two sentences, what the spec's config table says for that
key; the two that refuse say so:

- `ALERT_DELIVERY`: `"v276. Who posts notify_queue rows to Discord. shadow and java need ALERT_SIGNING_SECRET; without it the value is refused and treated as python (logged at ERROR)."`
- `PLAN_EVENTS_PUBLISH`: `"v276. on publishes plan-events.v1 in every delivery mode. Needs PLAN_EVENTS_SINCE as an ISO-8601 UTC timestamp with an offset; without it the value is refused and treated as off."`
- `ALERT_SHADOW_DISCORD_TOKEN`: help ends `"Read by the alert-dispatcher container at start; a change needs `docker compose up -d alert-dispatcher` (SIGHUP does not reach it)."`
- `KAFKA_TEST_BOOTSTRAP`: `"v276. Tests only: the broker the @pytest.mark.kafka tests use (localhost:29092 with the documented override). Empty skips them."`

Add `DELIVERY_MODES = ("python", "shadow", "java")` at module level next to
`_MODE_VALUES`; in `_MODE_VALUES` add `"ALERT_DELIVERY": DELIVERY_MODES` and
`"PLAN_EVENTS_PUBLISH": ("off", "on")`; in `_MODE_FALLBACK` add
`"ALERT_DELIVERY": "python"` with the comment `# v276: a typo must keep the bot posting itself.`
(`DELIVERY_MODES` must be defined above `_MODE_VALUES`.)

- [ ] **Step 4: Add `plan_events_since` and the two enforcers after `enforce_gap_reclaim_coupling`**

Add `from datetime import datetime, timezone` to the imports.

```python
def plan_events_since() -> datetime | None:
    """v276: PLAN_EVENTS_SINCE as an aware UTC datetime; None when empty,
    unparseable, or without a UTC offset (a naive value is refused, never guessed)."""
    raw = str(globals().get("PLAN_EVENTS_SINCE", "") or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def enforce_plan_events_cutoff() -> bool:
    """v276: PLAN_EVENTS_PUBLISH=on needs a parseable PLAN_EVENTS_SINCE.
    Otherwise set it to off and log at ERROR. True when it reset the value."""
    g = globals()
    if g.get("PLAN_EVENTS_PUBLISH") == "on" and plan_events_since() is None:
        log.error("PLAN_EVENTS_PUBLISH=on needs an ISO-8601 UTC PLAN_EVENTS_SINCE "
                  "(got %r) -- treated as off", g.get("PLAN_EVENTS_SINCE"))
        g["PLAN_EVENTS_PUBLISH"] = "off"
        return True
    return False


def enforce_alert_delivery_secret() -> bool:
    """v276: ALERT_DELIVERY shadow/java needs ALERT_SIGNING_SECRET. Otherwise set
    it to python and log at ERROR (never a secret). True when it reset the value."""
    g = globals()
    mode = g.get("ALERT_DELIVERY")
    if mode in ("shadow", "java") and not g.get("ALERT_SIGNING_SECRET"):
        log.error("ALERT_DELIVERY=%r needs ALERT_SIGNING_SECRET -- treated as python", mode)
        g["ALERT_DELIVERY"] = "python"
        return True
    return False
```

- [ ] **Step 5: Wire both into `_apply_env`**

Beside `gap_before = g.get("GAP_RECLAIM_ATR")` add
`publish_before = g.get("PLAN_EVENTS_PUBLISH")` and
`delivery_before = g.get("ALERT_DELIVERY")`; after the
`enforce_gap_reclaim_coupling()` line add:

```python
    if enforce_plan_events_cutoff():
        _settle_change(changed, "PLAN_EVENTS_PUBLISH", publish_before)
    if enforce_alert_delivery_secret():
        _settle_change(changed, "ALERT_DELIVERY", delivery_before)
```

`_apply_env` goes from complexity 7 to 9.

- [ ] **Step 6: Add the `.env.example` block before `# --- Database ---`**

```text
# --- Alert Dispatcher (v276; hot-reloadable unless noted) ---
# Who posts notify_queue rows to Discord: python (the bot, no Kafka traffic),
# shadow (the bot posts; the Java dispatcher re-posts a copy to
# ALERT_SHADOW_CHANNEL_ID with ALERT_SHADOW_DISCORD_TOKEN) or java (the bot hands
# every row to the dispatcher on alerts.v1). shadow and java need
# ALERT_SIGNING_SECRET, or the value is refused and treated as python.
ALERT_DELIVERY=python
ALERT_HANDOFF_DEADLINE_S=20
ALERT_HELD_MAX_S=300
ALERT_SHADOW_CHANNEL_ID=
KAFKA_BOOTSTRAP=kafka:9092
# on publishes plan-events.v1 for rows queued at or after PLAN_EVENTS_SINCE
# (ISO-8601 with an offset, e.g. 2026-12-20T00:00:00Z); on without it is refused.
PLAN_EVENTS_PUBLISH=off
PLAN_EVENTS_SINCE=
# HMAC master secret for alerts.v1 envelopes. Rotation: set _PREVIOUS=old and
# the new secret on the dispatcher and restart it, then SIGHUP the bot, then
# clear _PREVIOUS after one deploy.
ALERT_SIGNING_SECRET=
ALERT_SIGNING_SECRET_PREVIOUS=
# A separate, free Discord application for shadow posts. Read by the
# alert-dispatcher container at start: `docker compose up -d alert-dispatcher`.
ALERT_SHADOW_DISCORD_TOKEN=
# Tests only: the broker for @pytest.mark.kafka tests (localhost:29092).
KAFKA_TEST_BOOTSTRAP=
```

- [ ] **Step 7: Run the tests to verify they pass, plus the `.env.example` sync and config reload tests**

Run: `python scripts/dev/testrun.py file tests/test_config_v276_keys.py`
Expected: PASS (0 failed).
Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py` and `python scripts/dev/testrun.py file tests/infra/test_config_reload.py`
Expected: PASS.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new violation.

- [ ] **Step 8: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v276_keys.py
git commit -m "feat(v276): Alert Dispatcher config keys and the two delivery refusals"
```

### Task V276-2: Dependencies, `kafka` marker, broker fixture, testing-cost note

**Model:** haiku — two pins, one marker line, one fixture and a documentation paragraph, all with exact text given.

**Files:**
- Modify: `requirements.txt` (runtime block, after `PyYAML==6.0.3`)
- Modify: `pytest.ini` (`markers =` block)
- Modify: `tests/conftest.py` (new constant and fixture after `_pin_dotenv_settings`)
- Modify: `docs/claude/testing-cost.md` (new section before `## What the pass count means when it changes`)
- Modify: `AGENTS.md` (one condensed line after the "Tests live in suites" paragraph)
- Create: `tests/infra/test_kafka_marker.py` (suite `infra`)

**Interfaces:**
- Consumes: `scripts/dev/ci_skip_guard.py::DB_SKIP_MARKER`, `db_skip_counts(junit_path) -> tuple[int, int]`; `config.KAFKA_TEST_BOOTSTRAP` when V276-1 has landed (read through `getattr(..., "")`, so this task does not depend on V276-1).
- Produces: `confluent-kafka==<pinned>` and `jsonschema==<pinned>` in `requirements.txt`; pytest marker `kafka`; `tests/conftest.py::KAFKA_SKIP_REASON = "KAFKA_TEST_BOOTSTRAP not set: local-only broker test"`; fixture `kafka_bootstrap -> str` (function scope; skips with that reason when no bootstrap is set). V276-13 is the first consumer.

- [ ] **Step 1: Write the failing test `tests/infra/test_kafka_marker.py`**

```python
"""v276: the local-only Kafka test lane (spec § Testing, Suites)."""
import configparser
import pathlib
import re

import pytest

from scripts.dev import ci_skip_guard
from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[2]
REASON = "KAFKA_TEST_BOOTSTRAP not set: local-only broker test"


def test_kafka_marker_is_registered():
    ini = configparser.ConfigParser()
    ini.read(REPO / "pytest.ini", encoding="utf-8")
    markers = [line.split(":")[0].strip() for line in ini["pytest"]["markers"].splitlines()]
    assert "kafka" in markers


@pytest.mark.parametrize("package", ["confluent-kafka", "jsonschema"])
def test_dependency_is_pinned_exactly(package):
    text = (REPO / "requirements.txt").read_text(encoding="utf-8")
    assert re.search(rf"^{re.escape(package)}==\d+\.\d+(\.\d+)?$", text, re.MULTILINE)


def test_dependencies_import_with_the_api_the_plan_uses():
    import confluent_kafka
    import jsonschema
    assert hasattr(confluent_kafka, "Producer") and hasattr(confluent_kafka, "Consumer")
    assert hasattr(jsonschema, "Draft202012Validator")


def test_fixture_skips_without_a_bootstrap(monkeypatch, request):
    monkeypatch.delenv("KAFKA_TEST_BOOTSTRAP", raising=False)
    monkeypatch.setattr(config, "KAFKA_TEST_BOOTSTRAP", "", raising=False)
    with pytest.raises(pytest.skip.Exception, match=re.escape(REASON)):
        request.getfixturevalue("kafka_bootstrap")


def test_fixture_returns_the_environment_bootstrap(monkeypatch, request):
    monkeypatch.setenv("KAFKA_TEST_BOOTSTRAP", " localhost:29092 ")
    assert request.getfixturevalue("kafka_bootstrap") == "localhost:29092"


def test_fixture_falls_back_to_the_config_value(monkeypatch, request):
    monkeypatch.delenv("KAFKA_TEST_BOOTSTRAP", raising=False)
    monkeypatch.setattr(config, "KAFKA_TEST_BOOTSTRAP", "localhost:29092", raising=False)
    assert request.getfixturevalue("kafka_bootstrap") == "localhost:29092"


def test_a_kafka_skip_is_not_counted_as_a_database_skip(tmp_path):
    assert ci_skip_guard.DB_SKIP_MARKER not in REASON
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite><testcase name="t">'
        f'<skipped message="{REASON}"/></testcase></testsuite>', encoding="utf-8")
    assert ci_skip_guard.db_skip_counts(str(junit)) == (0, 1)


def test_testing_cost_documents_the_lane():
    text = (REPO / "docs/claude/testing-cost.md").read_text(encoding="utf-8")
    assert "## Local-only broker tests (`kafka` marker, v276)" in text
    assert "KAFKA_TEST_BOOTSTRAP=localhost:29092" in text
    assert "127.0.0.1:29092:29092" in text
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/infra/test_kafka_marker.py`
Expected: FAIL — `kafka` not in markers, no `confluent-kafka==` line, `ModuleNotFoundError: confluent_kafka`, `fixture 'kafka_bootstrap' not found`.

- [ ] **Step 3: Pin the two dependencies and install them**

Find the newest releases: `python -m pip index versions confluent-kafka` and
`python -m pip index versions jsonschema`. Pin the newest `confluent-kafka`
2.x that ships both a `cp311` `manylinux` x86_64 wheel (the bot image is
`python:3.11-slim`) and a `win_amd64` wheel (the dev host), and the newest
`jsonschema` 4.x. Append after `PyYAML==6.0.3`, before the test-only block:

```text
# v276: the alert relay, the result consumer and the plan-event publisher talk
# to the dispatcher's broker through librdkafka (idempotent producer, acks=all,
# read_committed consumer); the wheel bundles librdkafka, no system package.
confluent-kafka==<newest 2.x found above>
# v276: contracts/*.schema.json (Draft 2020-12) validated in-process by
# swingbot/core/infra/alert_contracts.py and the fixture generator.
jsonschema==<newest 4.x found above>
```

Run: `python -m pip install -r requirements.txt`
Expected: both install from wheels (no build step).

- [ ] **Step 4: Register the marker in `pytest.ini`**

Add under the `invariant:` line in `markers =`:

```text
    kafka: needs a real Kafka broker at KAFKA_TEST_BOOTSTRAP (localhost:29092); local-only, CI has no broker so it skips (docs/claude/testing-cost.md)
```

- [ ] **Step 5: Add the constant and fixture to `tests/conftest.py`, directly after `_pin_dotenv_settings`**

```python
#: v276: the skip reason of every @pytest.mark.kafka test. It must not contain
#: scripts/dev/ci_skip_guard.py's DB_SKIP_MARKER: CI has no broker, and a
#: skipped broker test is expected there, not a broken database service.
KAFKA_SKIP_REASON = "KAFKA_TEST_BOOTSTRAP not set: local-only broker test"


@pytest.fixture
def kafka_bootstrap():
    """v276: the local broker for @pytest.mark.kafka tests -- the
    KAFKA_TEST_BOOTSTRAP environment variable, else config.KAFKA_TEST_BOOTSTRAP;
    skips the test when neither is set."""
    from swingbot import config
    bootstrap = (os.getenv("KAFKA_TEST_BOOTSTRAP")
                 or getattr(config, "KAFKA_TEST_BOOTSTRAP", "") or "").strip()
    if not bootstrap:
        pytest.skip(KAFKA_SKIP_REASON)
    return bootstrap
```

(`os` is already imported at the top of `tests/conftest.py`.)

- [ ] **Step 6: Document the lane in `docs/claude/testing-cost.md`**

Insert before `## What the pass count means when it changes`:

````markdown
## Local-only broker tests (`kafka` marker, v276)

A test that needs a real Kafka broker carries `@pytest.mark.kafka` and takes
the `kafka_bootstrap` fixture (`tests/conftest.py`). Without a bootstrap it
skips with `KAFKA_TEST_BOOTSTRAP not set: local-only broker test`, which is
what CI always does: CI has no broker, exactly as it has no
`data/backtest_cache/`. That reason does not contain
`ci_skip_guard.DB_SKIP_MARKER`, so these skips never trip the 5 % database
skip guard. Each such test adds one skip to a CI run; that is expected.

To run them locally, publish the broker's host listener in your own
`docker-compose.override.yml` (untracked: it is in `.git/info/exclude`, so it
is documented here, never committed):

```yaml
services:
  kafka:
    ports:
      - "127.0.0.1:29092:29092"
```

then `docker compose --profile dispatcher up -d kafka kafka-init`, set
`KAFKA_TEST_BOOTSTRAP=localhost:29092` in `.env` (or the shell) and run the
file with `python scripts/dev/testrun.py file <test>`. The broker's internal
listener `kafka:9092` is what the containers use; `localhost:29092` is the
host listener it advertises for this purpose.
````

- [ ] **Step 7: Mirror one condensed line into `AGENTS.md`**

After the paragraph that starts `**Tests live in suites**`, add:

```markdown
**Broker tests are local-only** (v276): `@pytest.mark.kafka` + the `kafka_bootstrap` fixture skip without `KAFKA_TEST_BOOTSTRAP` (CI has no broker; the skip does not trip `ci_skip_guard`). Detail: `testing-cost.md` § Local-only broker tests.
```

- [ ] **Step 8: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_kafka_marker.py`
Expected: PASS (0 failed).
Run: `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py`
Expected: PASS.

- [ ] **Step 9: Commit (two scoped commits)**

```bash
git add requirements.txt pytest.ini tests/conftest.py tests/infra/test_kafka_marker.py
git commit -m "test(v276): kafka marker, broker fixture, confluent-kafka and jsonschema pins"
git add docs/claude/testing-cost.md AGENTS.md
git commit -m "docs(v276): local-only broker test lane in testing-cost and AGENTS"
```

### Task V276-3: Envelope signing: HKDF-SHA256 and HMAC on the stdlib

**Model:** sonnet — security-relevant crypto with pinned parameters that a Java implementation must match byte for byte; the RFC vectors make it checkable.

**Files:**
- Create: `swingbot/core/infra/envelope_signing.py`
- Create: `tests/infra/test_envelope_signing.py` (suite `infra`)

**Interfaces:**
- Consumes: nothing (stdlib `hmac`, `hashlib` only — no new dependency).
- Produces (V276-12 signs every envelope with `sign`; V276-21 writes the signed cross-language fixture with `topic_key` + `sign`; Java's `EnvelopeVerifier` in V276-26 must agree):
  - `HKDF_INFO = b"alerts.v1"`, `SIG_HEADER = "x-sig"`, `KEY_BYTES = 32`
  - `hkdf_sha256(ikm: bytes, *, info: bytes, length: int = 32, salt: bytes = b"") -> bytes`
  - `topic_key(secret: str) -> bytes`
  - `sign(value: bytes, secret: str) -> str` (64 lowercase hex chars)
  - `verify(value: bytes, signature: str | None, secrets: Sequence[str]) -> bool`

Pinned (Global Constraints, Signing): HKDF-SHA256 per RFC 5869 with **no
salt** (an empty salt means RFC 5869's 32 zero bytes), `info = b"alerts.v1"`,
32-byte output, from `ALERT_SIGNING_SECRET` encoded UTF-8; HMAC-SHA256 over the
exact record value bytes, lowercase hex; constant-time comparison. An empty
secret never signs and never verifies.

- [ ] **Step 1: Write the failing test `tests/infra/test_envelope_signing.py`**

```python
"""v276: envelope signing (spec § Envelope integrity). The literal hex values are
the cross-language pins; Java's EnvelopeVerifier test (V276-26) checks the same ones."""
import pytest

from swingbot.core.infra import envelope_signing as sig

IKM = bytes.fromhex("0b" * 22)
VALUE = b'{"a":1}'
SECRET_KEY_HEX = "657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0"
SIG_TEST_SECRET = "e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390"
SIG_OLD_SECRET = "b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8"


def test_rfc5869_case_3_no_salt_no_info():
    okm = sig.hkdf_sha256(IKM, info=b"", length=42)
    assert okm.hex() == ("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec345"
                         "4e5f3c738d2d9d201395faa4b61a96c8")


def test_rfc5869_case_1_with_salt_and_info():
    okm = sig.hkdf_sha256(IKM, info=bytes.fromhex("f0f1f2f3f4f5f6f7f8f9"), length=42,
                          salt=bytes.fromhex("000102030405060708090a0b0c"))
    assert okm.hex() == ("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db0"
                         "2d56ecc4c5bf34007208d5b887185865")


def test_empty_salt_equals_the_rfc_zero_filled_default():
    assert sig.hkdf_sha256(IKM, info=b"x") == sig.hkdf_sha256(IKM, info=b"x", salt=bytes(32))


@pytest.mark.parametrize("length", [0, 8161])
def test_length_outside_rfc_bounds_is_refused(length):
    with pytest.raises(ValueError):
        sig.hkdf_sha256(IKM, info=b"", length=length)


def test_pinned_parameters():
    assert sig.HKDF_INFO == b"alerts.v1"
    assert sig.SIG_HEADER == "x-sig"
    assert sig.KEY_BYTES == 32


def test_topic_key_is_hkdf_of_the_utf8_secret_with_the_pinned_info():
    key = sig.topic_key("test-secret")
    assert key.hex() == SECRET_KEY_HEX
    assert key == sig.hkdf_sha256("test-secret".encode("utf-8"), info=b"alerts.v1", length=32)


def test_sign_is_lowercase_hex_hmac_sha256_over_the_exact_bytes():
    assert sig.sign(VALUE, "test-secret") == SIG_TEST_SECRET
    assert sig.sign(VALUE, "old-secret") == SIG_OLD_SECRET
    assert sig.sign(VALUE + b" ", "test-secret") != SIG_TEST_SECRET


def test_sign_refuses_an_empty_secret():
    with pytest.raises(ValueError):
        sig.sign(VALUE, "")


def test_verify_accepts_the_current_or_the_previous_secret():
    assert sig.verify(VALUE, SIG_TEST_SECRET, ["test-secret", "old-secret"])
    assert sig.verify(VALUE, SIG_OLD_SECRET, ["test-secret", "old-secret"])


@pytest.mark.parametrize("value, signature, secrets", [
    (b'{"a":2}', SIG_TEST_SECRET, ["test-secret"]),          # tampered value
    (VALUE, SIG_TEST_SECRET, ["wrong-key"]),                 # wrong key
    (VALUE, SIG_OLD_SECRET, ["test-secret", ""]),            # previous cleared
    (VALUE, None, ["test-secret"]),                          # header missing
    (VALUE, "", ["test-secret"]),                            # header empty
    (VALUE, SIG_TEST_SECRET.upper(), ["test-secret"]),       # not lowercase hex
    (VALUE, SIG_TEST_SECRET[:-1] + "é", ["test-secret"]),    # non-ASCII header
    (VALUE, SIG_TEST_SECRET, []),                            # no secret configured
    (VALUE, SIG_TEST_SECRET, ["", ""]),                      # only empty secrets
])
def test_verify_rejects(value, signature, secrets):
    assert sig.verify(value, signature, secrets) is False


def test_verify_compares_in_constant_time(monkeypatch):
    seen = []
    real = sig.hmac.compare_digest
    monkeypatch.setattr(sig.hmac, "compare_digest",
                        lambda a, b: seen.append((a, b)) or real(a, b))
    assert sig.verify(VALUE, SIG_TEST_SECRET, ["test-secret"])
    assert seen and all(isinstance(a, bytes) and isinstance(b, bytes) for a, b in seen)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/infra/test_envelope_signing.py`
Expected: FAIL — `ImportError: cannot import name 'envelope_signing'`.

- [ ] **Step 3: Implement `swingbot/core/infra/envelope_signing.py`**

Module docstring: what is signed (the exact `alerts.v1` record value bytes),
the header, the pinned parameters, that Java derives the same key with
`javax.crypto.KDF` (JEP 510), and that no secret value is ever logged.

```python
import hashlib
import hmac
from collections.abc import Sequence

HKDF_INFO = b"alerts.v1"
SIG_HEADER = "x-sig"
KEY_BYTES = 32
_HASH_LEN = hashlib.sha256().digest_size


def hkdf_sha256(ikm: bytes, *, info: bytes, length: int = KEY_BYTES, salt: bytes = b"") -> bytes:
    """RFC 5869 extract-then-expand with SHA-256. An empty salt is the RFC's
    HashLen zero bytes."""
    if not 0 < length <= 255 * _HASH_LEN:
        raise ValueError(f"HKDF length must be 1..{255 * _HASH_LEN}, got {length}")
    prk = hmac.new(salt or bytes(_HASH_LEN), ikm, hashlib.sha256).digest()
    okm, block, counter = b"", b"", 1
    while len(okm) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        okm += block
        counter += 1
    return okm[:length]
```

`topic_key(secret)` returns `hkdf_sha256(secret.encode("utf-8"), info=HKDF_INFO, length=KEY_BYTES)`.
`sign(value, secret)` raises `ValueError("empty signing secret")` for an empty
secret, else returns `hmac.new(topic_key(secret), value, hashlib.sha256).hexdigest()`.
`verify(value, signature, secrets)` returns False for a falsy signature;
encodes the signature with `signature.encode("utf-8")`; for each **non-empty**
secret compares `sign(value, secret).encode("ascii")` against it with
`hmac.compare_digest` (bytes on both sides, so a non-ASCII header is a plain
mismatch, never a `TypeError`) and returns True on the first match; False
otherwise. It never logs.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_envelope_signing.py`
Expected: PASS (0 failed).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/infra/envelope_signing.py tests/infra/test_envelope_signing.py
git commit -m "feat(v276): HKDF-SHA256 key derivation and HMAC envelope signing"
```

### Task V276-4: Wire contracts: three JSON Schemas and the Python validator

**Model:** sonnet — three cross-language schemas whose field names every later Python and Java task reads; exact but mechanical, pinned by tests.

**Files:**
- Create: `contracts/alert-event.v1.schema.json`
- Create: `contracts/plan-event.v1.schema.json`
- Create: `contracts/delivery-result.v1.schema.json`
- Create: `contracts/README.md`
- Create: `swingbot/core/infra/alert_contracts.py`
- Create: `tests/infra/test_alert_contracts.py` (suite `infra`)

**Interfaces:**
- Consumes: `lifecycle_events.KINDS` (`swingbot/core/infra/lifecycle_events.py:12`); `jsonschema` (pinned by V276-2, already installed on the dev host as 4.17.3; wave 1 merges V276-2 with this task).
- Produces:
  - `alert_contracts.CONTRACTS_DIR: Path` (repo-root `contracts/`), `alert_contracts.SCHEMAS = ("alert-event.v1", "plan-event.v1", "delivery-result.v1")`
  - `alert_contracts.schema(name: str) -> dict` (cached; `ValueError` for a name not in `SCHEMAS`)
  - `alert_contracts.validate(name: str, doc: dict) -> None` (raises `jsonschema.ValidationError`)
  - The **plan-event.v1 shape** V276-19 builds and V276-25 parses: top level `schema_version` 1, `event_id`, `type` ∈ `PlanCreated`/`PlanEnded`/`PlanCancelled`/`TradeClosed`/`MarketStatusChanged`, `plan_id` (string; `null` only for `MarketStatusChanged`), `queued_at` (UTC ISO), `data` (per type, below). Every object is closed (`additionalProperties: false`) except embed/component items and `MarketStatusChanged.data.state`, so an event can never carry an order instruction.

Timestamps everywhere match `$defs.utc` (`…THH:MM:SS[.fraction](Z|+00:00)`), so
Python's `isoformat()` of an aware UTC datetime and Java's `Instant.toString()`
both pass and a naive timestamp fails. Snowflakes (`channel_id`, message ids)
are digit strings, never JSON numbers (Review Focus: precision past 2^53).

- [ ] **Step 1: Write the failing test `tests/infra/test_alert_contracts.py`**

```python
"""v276: the three wire contracts (spec § The envelope, § Domain events, § Kafka topology)."""
import copy
import pathlib

import jsonschema
import pytest

from swingbot.core.infra import alert_contracts as ac
from swingbot.core.infra import lifecycle_events

T = "2026-12-16T10:00:00+00:00"
NONCE = "0123456789abcdef012345678"


def _post(**over):
    post = {"role": "single", "channel_id": "123456789012345678", "content": None,
            "embeds": [{"title": "AAPL"}], "components": None, "flags": 0,
            "attachment": None, "nonce": NONCE, "already_posted_message_id": None}
    return {**post, **over}


def _envelope(**over):
    doc = {"schema_version": 1, "event_id": "e-1", "kind": "alert", "plan_id": "p-1",
           "lease_token": "tok", "deadline": "2026-12-16T10:00:20Z", "queued_at": T,
           "analysed_at": None, "handed_off_at": T, "shadow": False, "phase": "single",
           "posts": [_post(role="mirror"), _post(role="full")]}
    return {**doc, **over}


def _result(**over):
    doc = {"schema_version": 1, "event_id": "e-1", "plan_id": "p-1", "lease_token": "tok",
           "phase": "single", "shadow": False, "kind": "delivered",
           "posts": [{"role": "single", "channel_id": "1", "message_id": "2",
                      "acked_at": "2026-12-16T10:00:01.123Z", "digest": "a" * 64}],
           "handed_off_at": T, "completed_at": T, "error": None,
           "retry_after_s": None, "reason": None}
    return {**doc, **over}


DATA = {
    "PlanCreated": {"ticker": "AAPL", "direction": "LONG", "strategy": "RSI",
                    "entry": 101.5, "stop": 97.0, "targets": [108.0, 112.5],
                    "risk_r": 4.5, "horizon": "2-4w", "analysed_at": T},
    "PlanEnded": {"new_status": "CLOSED", "reason": "target"},
    "PlanCancelled": {"new_status": "CANCELLED", "reason": None},
    "TradeClosed": {"ticker": "AAPL", "direction": "LONG", "outcome": "win",
                    "entry": 101.5, "exit": 108.0, "realised_r": 1.44},
    "MarketStatusChanged": {"status_kind": "market_shock", "state": {"label": "SHOCK"}},
}


def _event(type_, **over):
    doc = {"schema_version": 1, "event_id": "e-9", "type": type_,
           "plan_id": None if type_ == "MarketStatusChanged" else "p-1",
           "queued_at": T, "data": copy.deepcopy(DATA[type_])}
    return {**doc, **over}


def _fails(name, doc):
    with pytest.raises(jsonschema.ValidationError):
        ac.validate(name, doc)


def test_registry_and_files():
    assert ac.SCHEMAS == ("alert-event.v1", "plan-event.v1", "delivery-result.v1")
    assert ac.CONTRACTS_DIR == pathlib.Path(__file__).resolve().parents[2] / "contracts"
    for name in ac.SCHEMAS:
        doc = ac.schema(name)
        jsonschema.Draft202012Validator.check_schema(doc)
        assert doc["title"] == name
        assert doc["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert ac.schema(name) is doc  # cached


def test_unknown_schema_name_is_refused():
    with pytest.raises(ValueError):
        ac.schema("alert-event.v2")


def test_envelope_kind_enum_is_the_queue_kinds():
    assert ac.schema("alert-event.v1")["properties"]["kind"]["enum"] == list(lifecycle_events.KINDS)


@pytest.mark.parametrize("doc", [
    _envelope(), _envelope(phase="simple", posts=[_post(role="mirror", flags=4096)]),
    _envelope(kind="market_shock", plan_id=None, analysed_at="2026-12-16T09:59:00Z"),
    _envelope(shadow=True, posts=[_post(attachment={"filename": "c.png", "png_base64": "iVBO"},
                                        components=[{"type": 1, "components": []}],
                                        content="hi", already_posted_message_id="99")]),
])
def test_valid_envelopes(doc):
    ac.validate("alert-event.v1", doc)


@pytest.mark.parametrize("doc", [
    _envelope(posts=[_post(channel_id=123456789012345678)]),          # snowflake as number
    _envelope(posts=[_post(already_posted_message_id=99)]),
    _envelope(posts=[]), _envelope(posts=[_post()] * 4),
    _envelope(posts=[_post(role="thread")]), _envelope(posts=[_post(flags=64)]),
    _envelope(posts=[_post(nonce="abc")]), _envelope(posts=[_post(nonce=NONCE.upper())]),
    _envelope(posts=[_post(attachment={"filename": "c.png"})]),
    _envelope(posts=[_post(extra=1)]),
    _envelope(kind="fill"), _envelope(phase="two_phase"), _envelope(schema_version=2),
    _envelope(handed_off_at="2026-12-16T10:00:00"),                    # naive
    _envelope(deadline="2026-12-16T11:00:00+01:00"),                   # not UTC
    _envelope(order={"side": "buy"}),
])
def test_invalid_envelopes(doc):
    _fails("alert-event.v1", doc)


def test_envelope_requires_every_field():
    for key in _envelope():
        doc = _envelope()
        del doc[key]
        _fails("alert-event.v1", doc)


@pytest.mark.parametrize("kind", ["delivered", "partial", "retryable", "expired", "rejected"])
def test_every_result_kind_is_valid(kind):
    posts = [] if kind in ("retryable", "expired", "rejected") else _result()["posts"]
    ac.validate("delivery-result.v1", _result(kind=kind, posts=posts, error="x",
                                              retry_after_s=1.5, reason="r"))


@pytest.mark.parametrize("doc", [
    _result(kind="failed"),
    _result(posts=[{**_result()["posts"][0], "message_id": 2}]),
    _result(posts=[{**_result()["posts"][0], "digest": "a" * 63}]),
    _result(posts=[{**_result()["posts"][0], "digest": "A" * 64}]),
    _result(retry_after_s=-1), _result(phase="two_phase"),
    _result(posts=[_result()["posts"][0]] * 4),
])
def test_invalid_results(doc):
    _fails("delivery-result.v1", doc)


@pytest.mark.parametrize("type_", sorted(DATA))
def test_every_plan_event_type_is_valid(type_):
    ac.validate("plan-event.v1", _event(type_))


@pytest.mark.parametrize("doc", [
    _event("PlanCreated", data={**DATA["PlanCreated"], "order_type": "limit"}),  # no orders
    _event("PlanCreated", plan_id=None),
    _event("PlanEnded", data={"new_status": "CANCELLED", "reason": None}),
    _event("PlanCancelled", data={"new_status": "CLOSED", "reason": None}),
    _event("TradeClosed", data={**DATA["TradeClosed"], "outcome": "breakeven"}),
    _event("MarketStatusChanged", plan_id="p-1"),
    _event("MarketStatusChanged", data={"status_kind": "alert", "state": {}}),
    {**_event("PlanEnded"), "type": "PlanFilled"}, _event("PlanCreated", extra=True),
])
def test_invalid_plan_events(doc):
    _fails("plan-event.v1", doc)


def test_readme_names_every_schema_and_the_reserved_consumer():
    text = (ac.CONTRACTS_DIR / "README.md").read_text(encoding="utf-8")
    for name in ac.SCHEMAS:
        assert f"{name}.schema.json" in text
    assert "etoro-demo-executor" in text and "never an order" in text
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/infra/test_alert_contracts.py`
Expected: FAIL — `ImportError: cannot import name 'alert_contracts'`.

- [ ] **Step 3: Write `contracts/alert-event.v1.schema.json`**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://bomeo-capital.com/contracts/alert-event.v1.schema.json",
  "title": "alert-event.v1",
  "description": "v276. One notify_queue row handed to the Java dispatcher on alerts.v1 (key plan_id, or kind when plan_id is null; header x-sig).",
  "type": "object",
  "additionalProperties": false,
  "required": ["schema_version", "event_id", "kind", "plan_id", "lease_token", "deadline", "queued_at",
               "analysed_at", "handed_off_at", "shadow", "phase", "posts"],
  "properties": {
    "schema_version": {"const": 1},
    "event_id": {"type": "string", "minLength": 1},
    "kind": {"enum": ["trade_closed", "plan_transition", "market_shock", "bear_regime", "intraday_trend", "alert"]},
    "plan_id": {"type": ["string", "null"], "minLength": 1},
    "lease_token": {"type": "string", "minLength": 1},
    "deadline": {"$ref": "#/$defs/utc"},
    "queued_at": {"$ref": "#/$defs/utc"},
    "analysed_at": {"oneOf": [{"$ref": "#/$defs/utc"}, {"type": "null"}]},
    "handed_off_at": {"$ref": "#/$defs/utc"},
    "shadow": {"type": "boolean"},
    "phase": {"enum": ["single", "simple", "full"]},
    "posts": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"$ref": "#/$defs/post"}}
  },
  "$defs": {
    "utc": {"type": "string",
            "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]{1,9})?(Z|\\+00:00)$"},
    "snowflake": {"type": "string", "pattern": "^[0-9]{1,20}$"},
    "attachment": {"type": "object", "additionalProperties": false, "required": ["filename", "png_base64"],
                   "properties": {"filename": {"type": "string", "minLength": 1},
                                  "png_base64": {"type": "string", "minLength": 1}}},
    "post": {
      "type": "object",
      "additionalProperties": false,
      "required": ["role", "channel_id", "content", "embeds", "components", "flags", "attachment", "nonce",
                   "already_posted_message_id"],
      "properties": {
        "role": {"enum": ["mirror", "full", "single"]},
        "channel_id": {"$ref": "#/$defs/snowflake"},
        "content": {"type": ["string", "null"]},
        "embeds": {"type": "array", "items": {"type": "object"}},
        "components": {"oneOf": [{"type": "null"}, {"type": "array", "items": {"type": "object"}}]},
        "flags": {"enum": [0, 4096]},
        "attachment": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/attachment"}]},
        "nonce": {"type": "string", "pattern": "^[0-9a-f]{25}$"},
        "already_posted_message_id": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/snowflake"}]}
      }
    }
  }
}
```

- [ ] **Step 4: Write `contracts/delivery-result.v1.schema.json`**

Same `$schema`, `$id` pattern, `title` `delivery-result.v1`, description
`"v276. The dispatcher's outcome for one envelope on delivery-results.v1 (key event_id), written in the same Kafka transaction as the consumed offset."`,
`additionalProperties: false`, every property below required, and the same
`utc` and `snowflake` `$defs` copied verbatim (each file stands alone; no
cross-file `$ref`):

| Property | Schema |
|---|---|
| `schema_version` | `{"const": 1}` |
| `event_id`, `lease_token` | `{"type": "string", "minLength": 1}` |
| `plan_id` | `{"type": ["string", "null"], "minLength": 1}` |
| `phase` | `{"enum": ["single", "simple", "full"]}` |
| `shadow` | `{"type": "boolean"}` |
| `kind` | `{"enum": ["delivered", "partial", "retryable", "expired", "rejected"]}` |
| `posts` | array, `maxItems` 3, items `$defs.posted`: closed object, all required: `role` (`mirror`/`full`/`single`), `channel_id` and `message_id` (`snowflake`), `acked_at` (`utc`), `digest` (`{"type": "string", "pattern": "^[0-9a-f]{64}$"}`) |
| `handed_off_at`, `completed_at` | `utc` |
| `error`, `reason` | `{"type": ["string", "null"]}` |
| `retry_after_s` | `{"type": ["number", "null"], "minimum": 0}` |

- [ ] **Step 5: Write `contracts/plan-event.v1.schema.json`**

Same header (`title` `plan-event.v1`, description
`"v276. A domain fact derived from one notify_queue row on plan-events.v1 (key plan_id, or kind for status notices; header event_id). Facts only, never an order instruction."`),
the same `utc` `$def`, `additionalProperties: false`, required
`schema_version, event_id, type, plan_id, queued_at, data`; properties
`schema_version` `{"const": 1}`, `event_id` non-empty string, `type`
`{"enum": ["PlanCreated", "PlanEnded", "PlanCancelled", "TradeClosed", "MarketStatusChanged"]}`,
`plan_id` `{"type": ["string", "null"], "minLength": 1}`, `queued_at` `utc`,
`data` `{"type": "object"}`. Then one `allOf` entry per type of the form

```json
{"if": {"properties": {"type": {"const": "PlanCreated"}}},
 "then": {"properties": {"plan_id": {"type": "string"}, "data": {"$ref": "#/$defs/PlanCreated"}}}}
```

(`MarketStatusChanged`'s `then` has `"plan_id": {"type": "null"}`), and these
closed `$defs` (every listed key required, `additionalProperties: false`):

| `$def` | Keys |
|---|---|
| `PlanCreated` | `ticker`, `direction`, `strategy` (non-empty strings); `entry`, `stop` (number); `targets` (array of number, `minItems` 1); `risk_r` (number or null: 1R in price units, `abs(entry - stop)`); `horizon` (string or null); `analysed_at` (`utc` or null) |
| `PlanEnded` | `new_status` `{"const": "CLOSED"}`; `reason` (string or null) |
| `PlanCancelled` | `new_status` `{"const": "CANCELLED"}`; `reason` (string or null) |
| `TradeClosed` | `ticker`, `direction` (non-empty strings); `outcome` `{"enum": ["win", "loss", "closed"]}`; `entry` (number); `exit`, `realised_r` (number or null) |
| `MarketStatusChanged` | `status_kind` `{"enum": ["market_shock", "bear_regime", "intraday_trend"]}`; `state` `{"type": "object"}` (open: the notice's facts) |

- [ ] **Step 6: Write `contracts/README.md`**

Sections, short: **What lives here** (the three schemas by file name, one line
each, and `fixtures/`, written by `scripts/dev/gen_alert_fixtures.py` in
V276-21); **Wire bytes** (`json.dumps(doc, sort_keys=True,
separators=(",", ":"), ensure_ascii=False).encode("utf-8")`; snowflakes are
strings; timestamps UTC ISO-8601); **Topics and keys** (the index's topic
table: name, partitions, retention, key, header); **Signing** (`x-sig`,
HKDF-SHA256 no salt, `info` `alerts.v1`, 32 bytes, HMAC-SHA256 over the
value, rotation order current-then-previous); **Changing a contract** (an
additive optional field is a schema edit plus regenerated fixtures validated
by pytest and JUnit; anything else is a new `.v2` file and a new topic);
**Reserved consumer** (consumer group `etoro-demo-executor` is reserved for the
eToro demo stage of `docs/claude/etoro-roadmap.md`; v276 ships no consumer;
an event carries facts only, never an order instruction, and any future
consumer stays on `account: demo`).

- [ ] **Step 7: Implement `swingbot/core/infra/alert_contracts.py`**

```python
CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts"
SCHEMAS = ("alert-event.v1", "plan-event.v1", "delivery-result.v1")
```

`schema(name)` is `functools.lru_cache`d: `ValueError(f"unknown contract {name!r}")`
for a name not in `SCHEMAS`, else `json.loads` of
`CONTRACTS_DIR / f"{name}.schema.json"` (UTF-8). `validate(name, doc)` runs
`jsonschema.Draft202012Validator(schema(name)).validate(doc)`, keeping one
validator per name in a module-level dict so repeated calls do not rebuild it.
Module docstring: the three contracts are the single source for Python and
Java; `contracts/` ships in the bot image through `COPY . .`.

- [ ] **Step 8: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_alert_contracts.py`
Expected: PASS (0 failed).

- [ ] **Step 9: Commit (two scoped commits)**

```bash
git add contracts/alert-event.v1.schema.json contracts/plan-event.v1.schema.json contracts/delivery-result.v1.schema.json contracts/README.md
git commit -m "feat(v276): alert-event, plan-event and delivery-result wire contracts"
git add swingbot/core/infra/alert_contracts.py tests/infra/test_alert_contracts.py
git commit -m "feat(v276): Python contract validator and schema tests"
```

