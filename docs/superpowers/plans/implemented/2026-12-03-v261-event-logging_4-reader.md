# v261 — Event logging, part 4: summariser, operator CLI, admin route, refresher Logs source

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v261-event-logging-design.md](../specs/2026-12-02-v261-event-logging-design.md)
**Index:** [2026-12-03-v261-event-logging_0-index.md](2026-12-03-v261-event-logging_0-index.md) — Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes them.

Tasks V261-15..V261-19. V261-15 runs after V261-2 (`events.FILE_RE`,
`events.file_name`) and V261-11 (`percentiles.percentile`); V261-16 after
V261-15 (same file); V261-17 and V261-18 after V261-16 and in parallel with
each other; V261-19 after V261-3 and V261-13.

**What the reader reads.** One JSON object per line, `{"ts", "event",
"container", "pid", "scan_id", **fields}` (V261-2): `ts` is a UTC ISO string
with milliseconds (`2026-12-03T14:30:00.123+00:00`), so plain string
comparison orders it; `scan_id` is JSON `null` outside a scan. A line the
writer cut carries `"truncated": true` and is still valid JSON: it is **used**,
not skipped. `lines_skipped` counts lines that are not a JSON object with a
string `event` — a torn last line written while the file was read, a corrupt
line. Blank lines are neither used nor counted.

**Interim values the summary carries without special-casing** (index
`## Handoff`): `quotes.summary` ages are `null` until spec 3, so freshness
`age_s_p50/p95` stay `None`; `quotes.summary` counts only the `none` source as
`missing`; `alert.posted.signal_to_post_s` is the scan-start→post seconds;
`exit.detected.touch_to_detect_s` is `null` until spec 4, so its stat reads
`{"n": 0, "p50": None, "p90": None}`. A numeric field the summariser cannot use
(`null`, bool, string, NaN, inf) is left out of its percentile and never
turned into 0.

---

# Phase 1 — Summariser

### Task V261-15: Summariser core: file choice, parse, memo, providers / rate limits / budgets

**Model:** opus — the section table, the per-file memo and its eviction fix the shape every later reader task builds on, and a wrong memo key serves stale numbers silently.

**Files:**
- Create: `swingbot/core/infra/events_summary.py`
- Create: `tests/infra/test_events_summary.py` (suite `infra`)

**Interfaces:**
- Consumes: `events.FILE_RE` (`^events-(\d{4}-\d{2}-\d{2})\.jsonl$`), `events.file_name(d: date) -> str` (V261-2); `percentiles.percentile(values, q) -> float | None` (V261-11: drops `None`/NaN/inf itself, rounds to 3 dp, raises `ValueError` for `q` outside 0..100).
- Produces (index `## Contracts`):
  - `ALLOWED_DAYS: tuple[int, ...] = (1, 5, 10)`, `TOP_ERRORS = 10`.
  - `summarize(events_dir: str, days: int = 1, date: str | None = None) -> dict` — after this task the keys `files`, `files_failed`, `lines_skipped`, `providers`, `ratelimits`, `budget_failed_open` (shapes exactly as the index contract); V261-16 appends the other four.
  - `Section(key: str, events: tuple[str, ...], collect: Callable[[list[dict]], object], finish: Callable[[list[object]], object])` (frozen dataclass) and `SECTIONS: tuple[Section, ...]` — V261-16 appends its four sections to this tuple, in contract order.
  - `_num(value) -> float | None` (shared with V261-16's sections), `clear_memo() -> None` (tests).
  - Seams the tests patch through the module: `_read_bytes(path: str) -> bytes`, `_parse_lines(raw: bytes) -> tuple[list[dict], int]`, `_memo` (dict).

**Design** (decided here; the implementer writes the bodies):

- **File choice** `_choose_files(events_dir, days, date) -> list[tuple[str, str]]`
  (`(day, path)`, newest first). `days` not an `int`, a `bool`, or `< 1` →
  `ValueError`. `date` given: `datetime.date.fromisoformat(date)` (a bad
  string raises `ValueError`), then the one path `events.file_name(d)`,
  included only if it exists; `days` is ignored. Otherwise list the directory
  (a missing directory is `[]`), keep names matching `events.FILE_RE` exactly,
  sort by the captured date descending, take `[:days]`. Weekends write no
  file, so "newest `days` files" steps over them with no special case.
- **Per-file digest** `_digest(path) -> dict` = `{"skipped": int, "parts":
  {section.key: accumulator}}`. Memo `_memo: dict[str, tuple[tuple[int, int],
  dict]]` keyed by path, signature `(st_size, st_mtime_ns)` from `os.stat`,
  guarded by a module `threading.Lock` around dict reads/writes only (the
  parse runs outside the lock). A matching signature returns the cached
  digest; otherwise `_read_bytes` → `_parse_lines` → `_by_event` groups the
  lines once by `event` → each `section.collect(lines of its events)`. The
  digest holds accumulators (counters, float lists), never the parsed lines.
- **Eviction** `_evict(events_dir, listed: set[str])`: after listing, drop memo
  keys whose directory is `events_dir` and whose path is not listed, so pruned
  days leave memory.
- **Unreadable file:** `os.stat` or `_read_bytes` raising `OSError` → its day
  goes to `files_failed`, `log.warning("events summary: cannot read %s: %s",
  path, exc)`, the rest is summarised. Only `OSError` is caught (narrow, not
  counted by the swallow ratchet); anything else propagates to the route,
  which answers 500 (V261-18).
- **Parse** `_parse_lines`: split on `b"\n"`; a whitespace-only line is ignored;
  a line that fails `json.loads` (bytes decoded UTF-8 with `errors="replace"`),
  is not a `dict`, or whose `event` is not a `str` adds 1 to `skipped`.
- **Sections in this task** (`collect` sees only its event's lines; `finish`
  gets the per-file accumulators, newest file first):
  - `providers` (`provider.call`): accumulator `{(provider, kind): {"latency":
    [float], "outcomes": Counter}}`; a missing or null key value reads
    `"unknown"`; each line counts one call in `outcomes[str(outcome)]`;
    `_num(latency_ms)` joins `latency` only when not `None`. `finish` merges
    the per-file dicts (extend lists, add counters) **before** taking
    percentiles. Row `{"provider", "kind", "calls"` (= sum of outcomes)`,
    "latency_ms_p50", "latency_ms_p95", "outcomes"` (dict sorted by outcome
    name)`}`; rows sorted by `(-calls, provider, kind)`.
  - `ratelimits` (`ratelimit.hit`): `Counter[(service, endpoint)]` → rows
    `{"service", "endpoint", "hits"}` sorted by `(-hits, service, endpoint)`.
  - `budget_failed_open` (`budget.failed_open`): `Counter[operation]` → rows
    `{"operation", "count"}` sorted by `(-count, operation)`.
- `_num(value)`: `int`/`float`, not `bool`, finite → `float(value)`; anything
  else → `None`.
- `summarize` = choose files → evict → digest each → `{"files",
  "files_failed", "lines_skipped", **{s.key: s.finish([...]) for s in
  SECTIONS}}` in that key order. No per-section branching: every function
  stays under complexity 15.

- [ ] **Step 1: Write the failing tests** — `tests/infra/test_events_summary.py`

```python
"""V261-15: the events summariser core -- file choice, parsing, memo, and the
providers / rate-limit / budget sections. Files are written by hand, never by
the writer, so these tests pin the reader against the line contract alone."""
import json

import pytest

from swingbot.core.infra import events_summary
from swingbot.core.infra.events_summary import ALLOWED_DAYS, TOP_ERRORS, summarize

TS = "2026-12-03T14:30:00.000+00:00"


@pytest.fixture(autouse=True)
def _fresh_memo():
    events_summary.clear_memo()
    yield
    events_summary.clear_memo()


def line(event, ts=TS, **fields):
    return json.dumps({"ts": ts, "event": event, "container": "bot", "pid": 7,
                       "scan_id": None, **fields})


def call(provider="alpaca", kind="bars", latency_ms=100.0, outcome="ok"):
    return line("provider.call", provider=provider, kind=kind, symbols=1,
                latency_ms=latency_ms, outcome=outcome, http_status=None)


def write(folder, day, *lines, tail=b""):
    path = folder / f"events-{day}.jsonl"
    path.write_bytes("".join(f"{l}\n" for l in lines).encode() + tail)
    return path


def test_the_constants_are_the_contract():
    assert ALLOWED_DAYS == (1, 5, 10)
    assert TOP_ERRORS == 10


@pytest.mark.parametrize("make_dir", [False, True])
def test_no_files_is_an_empty_summary_not_an_error(tmp_path, make_dir):
    folder = tmp_path / "events"
    if make_dir:
        folder.mkdir()
    out = summarize(str(folder))
    assert out["files"] == [] and out["files_failed"] == [] and out["lines_skipped"] == 0
    assert out["providers"] == [] and out["ratelimits"] == [] and out["budget_failed_open"] == []


def test_days_reads_the_newest_files_newest_first(tmp_path):
    for day in ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"):
        write(tmp_path, day, call())
    out = summarize(str(tmp_path), days=2)
    assert out["files"] == ["2026-12-03", "2026-12-02"]
    assert out["providers"][0]["calls"] == 2


def test_a_weekend_gap_is_stepped_over(tmp_path):
    write(tmp_path, "2026-11-27", call())          # Friday
    write(tmp_path, "2026-11-30", call())          # Monday; no Sat/Sun files exist
    assert summarize(str(tmp_path), days=2)["files"] == ["2026-11-30", "2026-11-27"]


def test_date_reads_only_that_file_and_ignores_days(tmp_path):
    write(tmp_path, "2026-11-27", call())
    write(tmp_path, "2026-11-30", call(), call())
    out = summarize(str(tmp_path), days=10, date="2026-11-27")
    assert out["files"] == ["2026-11-27"]
    assert out["providers"][0]["calls"] == 1


def test_a_date_without_a_file_is_empty_not_failed(tmp_path):
    out = summarize(str(tmp_path), date="2026-11-26")
    assert out["files"] == [] and out["files_failed"] == []


@pytest.mark.parametrize("kwargs", [{"days": 0}, {"days": -1}, {"days": True},
                                    {"date": "27-11-2026"}, {"date": "2026-13-01"}])
def test_bad_arguments_raise_value_error(tmp_path, kwargs):
    with pytest.raises(ValueError):
        summarize(str(tmp_path), **kwargs)


def test_names_off_the_exact_pattern_are_never_read(tmp_path):
    for name in ("events-2026-12-03.jsonl.bak", "events-2026-12-3.jsonl", "notes.txt"):
        (tmp_path / name).write_text(call() + "\n", encoding="utf-8")
    assert summarize(str(tmp_path), days=10)["files"] == []


def test_corrupt_and_torn_lines_are_skipped_and_counted(tmp_path):
    write(tmp_path, "2026-12-03", call(), "{not json", "[1, 2]", '{"no_event": 1}',
          '{"event": 5}', "", "   ", tail=b'{"ts": "2026-12-')
    out = summarize(str(tmp_path))
    assert out["lines_skipped"] == 5          # blank lines are not counted
    assert out["providers"][0]["calls"] == 1


def test_a_line_the_writer_truncated_is_still_used(tmp_path):
    cut = json.loads(call())
    cut["truncated"] = True
    write(tmp_path, "2026-12-03", json.dumps(cut))
    out = summarize(str(tmp_path))
    assert out["lines_skipped"] == 0 and out["providers"][0]["calls"] == 1


def test_an_unreadable_file_is_listed_and_the_rest_still_summarised(tmp_path, monkeypatch):
    write(tmp_path, "2026-12-02", call())
    bad = write(tmp_path, "2026-12-03", call())
    real = events_summary._read_bytes

    def flaky(path):
        if path == str(bad):
            raise PermissionError("denied")
        return real(path)

    monkeypatch.setattr(events_summary, "_read_bytes", flaky)
    out = summarize(str(tmp_path), days=5)
    assert out["files"] == ["2026-12-02"]
    assert out["files_failed"] == ["2026-12-03"]
    assert out["providers"][0]["calls"] == 1


def test_providers_rows_carry_calls_latency_and_outcomes(tmp_path):
    lines = [call(latency_ms=ms) for ms in (100, 200, 300, 400)]
    lines += [call(latency_ms=500, outcome="error"),
              call("yfinance", "quotes", latency_ms=50, outcome="timeout")]
    write(tmp_path, "2026-12-03", *lines)
    assert summarize(str(tmp_path))["providers"] == [
        {"provider": "alpaca", "kind": "bars", "calls": 5, "latency_ms_p50": 300.0,
         "latency_ms_p95": 480.0, "outcomes": {"error": 1, "ok": 4}},
        {"provider": "yfinance", "kind": "quotes", "calls": 1, "latency_ms_p50": 50.0,
         "latency_ms_p95": 50.0, "outcomes": {"timeout": 1}},
    ]


@pytest.mark.parametrize("bad", [None, "fast", True, float("nan")])
def test_an_unusable_latency_counts_the_call_but_not_the_percentile(tmp_path, bad):
    write(tmp_path, "2026-12-03", call(latency_ms=bad))
    row = summarize(str(tmp_path))["providers"][0]
    assert row["calls"] == 1
    assert row["latency_ms_p50"] is None and row["latency_ms_p95"] is None


def test_ratelimit_rows_count_hits_per_service_and_endpoint(tmp_path):
    def hit(service, endpoint):
        return line("ratelimit.hit", service=service, endpoint=endpoint, retry_after_s=1.5)

    write(tmp_path, "2026-12-03", hit("discord", "POST /channels/1/messages"),
          hit("alpaca", "bars"), hit("discord", "POST /channels/1/messages"))
    assert summarize(str(tmp_path))["ratelimits"] == [
        {"service": "discord", "endpoint": "POST /channels/1/messages", "hits": 2},
        {"service": "alpaca", "endpoint": "bars", "hits": 1},
    ]


def test_budget_rows_count_every_fail_open(tmp_path):
    def fail_open(op):
        return line("budget.failed_open", operation=op, reason="OperationalError")

    write(tmp_path, "2026-12-03", fail_open("quotes.take"), fail_open("bars.take"),
          fail_open("quotes.take"), fail_open("quotes.take"))
    assert summarize(str(tmp_path))["budget_failed_open"] == [
        {"operation": "quotes.take", "count": 3}, {"operation": "bars.take", "count": 1}]


def test_sections_merge_across_files_and_ignore_other_events(tmp_path):
    write(tmp_path, "2026-12-02", call(latency_ms=100),
          line("scan.finished", duration_s=1.0, tickers=3, phases_s={}, alerts=0, errors=0))
    write(tmp_path, "2026-12-03", call(latency_ms=300))
    rows = summarize(str(tmp_path), days=5)["providers"]
    assert len(rows) == 1 and rows[0]["calls"] == 2 and rows[0]["latency_ms_p50"] == 200.0


def test_unchanged_files_are_parsed_once(tmp_path, monkeypatch):
    write(tmp_path, "2026-12-02", call())
    today = write(tmp_path, "2026-12-03", call())
    parsed = []
    real = events_summary._parse_lines
    monkeypatch.setattr(events_summary, "_parse_lines",
                        lambda raw: parsed.append(len(raw)) or real(raw))

    summarize(str(tmp_path), days=5)
    summarize(str(tmp_path), days=5)
    assert len(parsed) == 2, "the second summary must come from the memo"

    with today.open("a", encoding="utf-8") as fh:
        fh.write(call() + "\n")
    out = summarize(str(tmp_path), days=5)
    assert len(parsed) == 3, "only today's grown file is re-read"
    assert out["providers"][0]["calls"] == 3


def test_a_deleted_file_leaves_the_memo(tmp_path):
    old = write(tmp_path, "2026-12-02", call())
    write(tmp_path, "2026-12-03", call())
    summarize(str(tmp_path), days=5)
    old.unlink()
    summarize(str(tmp_path), days=5)
    assert str(old) not in events_summary._memo


def test_the_summary_is_plain_json(tmp_path):
    write(tmp_path, "2026-12-03", call(),
          line("ratelimit.hit", service="alpaca", endpoint="bars", retry_after_s=None))
    out = summarize(str(tmp_path))
    assert json.loads(json.dumps(out)) == out
```

Memo keys are built with `os.path.join(events_dir, name)` and the tests pass
`str(tmp_path)`, so `str(path)` in the tests equals the memo key.

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_summary.py`
Expected: collection error, `ModuleNotFoundError: No module named 'swingbot.core.infra.events_summary'`.

- [ ] **Step 3: Create `swingbot/core/infra/events_summary.py`**

Module docstring: what it reads (the index contract shape), that it reads
files only (never the database), the memo key, and that a cold 10-day read is
CPU work on the single admin worker, which is why the tab never auto-polls.
Imports: stdlib only (`json`, `logging`, `os`, `threading`, `math`,
`collections.Counter`, `dataclasses`, `datetime`, `typing.Callable`) plus
`from swingbot.core.infra import events` and
`from swingbot.core.infra.percentiles import percentile`. Write the functions
named in **Design**, each small: `_num`, `_read_bytes`, `_parse_lines`,
`_choose_files`, `_evict`, `_by_event`, `_digest`, `clear_memo`, the three
`_collect_*` / `_finish_*` pairs and `summarize`. The table:

```python
@dataclass(frozen=True)
class Section:
    key: str                                   # output key in the summary
    events: tuple[str, ...]                    # event names its collect() receives
    collect: Callable[[list[dict]], object]    # one file's lines -> accumulator
    finish: Callable[[list[object]], object]   # accumulators, newest file first -> output


SECTIONS: tuple[Section, ...] = (
    Section("providers", ("provider.call",), _collect_providers, _finish_providers),
    Section("ratelimits", ("ratelimit.hit",), _collect_ratelimits, _finish_ratelimits),
    Section("budget_failed_open", ("budget.failed_open",), _collect_budget, _finish_budget),
)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_summary.py`
Expected: all pass, `0 failed`.

Run: `python -m radon cc -s -n C swingbot/core/infra/events_summary.py`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/infra/events_summary.py tests/infra/test_events_summary.py
git commit -m "feat(v261): events summariser core with per-file memo and provider, rate-limit, budget sections"
```

### Task V261-16: Summariser sections: freshness, scan, latency, top errors

**Model:** sonnet — four more rows in an existing table with fixed shapes; the only judgement is grouping and ordering, decided below.

**Files:**
- Modify: `swingbot/core/infra/events_summary.py` — four `_collect_*` / `_finish_*` pairs appended to `SECTIONS`
- Create: `tests/infra/test_events_summary_sections.py` (suite `infra`)

**Interfaces:**
- Consumes (V261-15): `Section`, `SECTIONS`, `_num`, `clear_memo`, `TOP_ERRORS`, `summarize`; `percentiles.percentile` (V261-11). Event fields per the spec catalogue: `quotes.summary` → `by_source`, `age_s_p50`, `age_s_p95`, `age_s_max`, `missing`; `scan.finished` → `duration_s`, `tickers`, `phases_s` (dict phase → seconds), `alerts`, `errors`; `alert.posted` → `signal_to_post_s`; `exit.detected` → `touch_to_detect_s`; `error` → `logger`, `exc_type`, `message`.
- Produces: `summarize` in the full index-contract shape; key order `files`, `files_failed`, `lines_skipped`, `providers`, `ratelimits`, `budget_failed_open`, `freshness`, `scan`, `latency`, `errors` (V261-17's `render` and V261-18's route rely on it).

**Design** (accumulators are per file; `finish` receives them newest file first):

- **`freshness`** (`quotes.summary`, one line per scan): accumulator
  `{"scans": int, "p50s": [float], "p95s": [float], "by_source": Counter,
  "missing": int}`. Each line adds 1 scan; `_num(age_s_p50)` / `_num(age_s_p95)`
  join their lists only when not `None` (they are `null` until spec 3);
  `by_source` values and `missing` are added through `_num` (unusable → not
  added). Output `{"scans", "age_s_p50": percentile(all p50s, 50), "age_s_p95":
  percentile(all p95s, 50), "by_source", "missing"}` — the **median of the
  per-scan values**, as the spec says, not a pooled percentile. `by_source` is a
  dict of ints ordered by count descending, then name; `missing` an int.
- **`scan`** (`scan.finished`): accumulator `{"scans": int, "durations":
  [float], "phases": {phase: [float]}}`; every line counts a scan, `duration_s`
  joins only when usable, `phases_s` is read only when it is a dict. Output
  `{"scans", "duration_s_p50", "duration_s_p90", "phases": [{"phase", "p50",
  "p90"}]}`; phases ordered by first appearance, merging the files **oldest
  first** (`reversed(accs)`), lines in file order.
- **`latency`** (`alert.posted`, `exit.detected`): accumulator
  `{"signal_to_post_s": [float], "touch_to_detect_s": [float]}` (each event
  feeds only its own field). Output per field `{"n": len(values), "p50", "p90"}`
  — `n` counts usable values only, so `touch_to_detect_s` reads
  `{"n": 0, "p50": None, "p90": None}` until spec 4.
- **`errors`** (`error`): grouped by `(exc_type, logger)` — the two columns the
  Top errors table shows — accumulator `{(exc_type, logger): {"count",
  "first_seen", "last_seen", "message"}}`. `first_seen`/`last_seen` are the min /
  max string `ts` (ISO UTC strings order lexically; a non-string `ts` is
  ignored for them, they stay `None` if none); `message` is the one on the
  latest line. Merge across files the same way. Rows `{"exc_type", "logger",
  "message", "count", "first_seen", "last_seen"}` sorted by count descending,
  then `last_seen` descending, then `logger`, `exc_type`; cut to `TOP_ERRORS`.
  Missing `exc_type`/`logger` read `"unknown"`.

- [ ] **Step 1: Write the failing tests** — `tests/infra/test_events_summary_sections.py`

```python
"""V261-16: the freshness, scan, latency and top-errors sections of the events
summary, and the full key order the CLI and the admin route rely on."""
import json

import pytest

from swingbot.core.infra import events_summary
from swingbot.core.infra.events_summary import summarize


@pytest.fixture(autouse=True)
def _fresh_memo():
    events_summary.clear_memo()
    yield
    events_summary.clear_memo()


def line(event, ts="2026-12-03T14:30:00.000+00:00", **fields):
    return json.dumps({"ts": ts, "event": event, "container": "bot", "pid": 7,
                       "scan_id": "s1", **fields})


def write(folder, day, *lines):
    (folder / f"events-{day}.jsonl").write_text("".join(f"{l}\n" for l in lines),
                                                encoding="utf-8")


def quotes(p50, p95, missing, **by_source):
    return line("quotes.summary", by_source=by_source, age_s_p50=p50, age_s_p95=p95,
                age_s_max=None, missing=missing)


def scan(duration, **phases):
    return line("scan.finished", duration_s=duration, tickers=40, phases_s=phases,
                alerts=1, errors=0)


def err(exc_type, logger, ts, message="boom"):
    return line("error", ts=ts, logger=logger, exc_type=exc_type, message=message)


def test_the_full_summary_has_the_contract_keys_in_order(tmp_path):
    assert list(summarize(str(tmp_path))) == [
        "files", "files_failed", "lines_skipped", "providers", "ratelimits",
        "budget_failed_open", "freshness", "scan", "latency", "errors"]


def test_empty_sections_read_none_never_zero(tmp_path):
    out = summarize(str(tmp_path))
    assert out["freshness"] == {"scans": 0, "age_s_p50": None, "age_s_p95": None,
                                "by_source": {}, "missing": 0}
    assert out["scan"] == {"scans": 0, "duration_s_p50": None, "duration_s_p90": None,
                           "phases": []}
    assert out["latency"] == {"signal_to_post_s": {"n": 0, "p50": None, "p90": None},
                              "touch_to_detect_s": {"n": 0, "p50": None, "p90": None}}
    assert out["errors"] == []


def test_freshness_sums_sources_and_takes_the_median_of_per_scan_ages(tmp_path):
    write(tmp_path, "2026-12-03", quotes(2, 5, 1, alpaca=100, yfinance=10),
          quotes(4, 6, 2, alpaca=120), quotes(9, 20, 0, cache=5))
    fresh = summarize(str(tmp_path))["freshness"]
    assert fresh == {"scans": 3, "age_s_p50": 4.0, "age_s_p95": 6.0,
                     "by_source": {"alpaca": 220, "yfinance": 10, "cache": 5}, "missing": 3}
    assert list(fresh["by_source"]) == ["alpaca", "yfinance", "cache"]


def test_null_ages_until_spec_3_count_the_scan_but_stay_none(tmp_path):
    write(tmp_path, "2026-12-03", quotes(None, None, 4, alpaca=50))
    fresh = summarize(str(tmp_path))["freshness"]
    assert fresh["scans"] == 1 and fresh["missing"] == 4
    assert fresh["age_s_p50"] is None and fresh["age_s_p95"] is None


def test_scan_durations_and_phases(tmp_path):
    write(tmp_path, "2026-12-03",
          *[scan(d, crawl=d / 10, live_prices=1.0) for d in (10, 20, 30, 40, 50)])
    out = summarize(str(tmp_path))["scan"]
    assert out["scans"] == 5
    assert out["duration_s_p50"] == 30.0 and out["duration_s_p90"] == 46.0
    assert out["phases"] == [{"phase": "crawl", "p50": 3.0, "p90": 4.6},
                             {"phase": "live_prices", "p50": 1.0, "p90": 1.0}]


def test_phases_keep_first_seen_order_oldest_file_first(tmp_path):
    write(tmp_path, "2026-12-02", scan(10, crawl=1, analysis=2))
    write(tmp_path, "2026-12-03", scan(10, live_prices=1, crawl=1))
    phases = summarize(str(tmp_path), days=5)["scan"]["phases"]
    assert [p["phase"] for p in phases] == ["crawl", "analysis", "live_prices"]


@pytest.mark.parametrize("bad", [None, "slow", float("nan")])
def test_a_scan_without_a_usable_duration_counts_but_has_no_percentile(tmp_path, bad):
    write(tmp_path, "2026-12-03", line("scan.finished", duration_s=bad, tickers=1,
                                       phases_s="not a dict", alerts=0, errors=0))
    out = summarize(str(tmp_path))["scan"]
    assert out == {"scans": 1, "duration_s_p50": None, "duration_s_p90": None, "phases": []}


def test_latency_reads_each_event_into_its_own_field(tmp_path):
    posted = [line("alert.posted", ticker="AAPL", horizon="swing", direction="bullish",
                   signal_to_post_s=s) for s in (10, 20, 30, 40, 50, None)]
    exits = [line("exit.detected", ticker="AAPL", kind="stop", touch_to_detect_s=None)] * 2
    write(tmp_path, "2026-12-03", *posted, *exits)
    assert summarize(str(tmp_path))["latency"] == {
        "signal_to_post_s": {"n": 5, "p50": 30.0, "p90": 46.0},
        "touch_to_detect_s": {"n": 0, "p50": None, "p90": None},
    }


def test_errors_group_by_type_and_logger_with_first_and_last_seen(tmp_path):
    write(tmp_path, "2026-12-03",
          err("KeyError", "swingbot.a", "2026-12-03T14:00:00.000+00:00", "first"),
          err("ValueError", "swingbot.b", "2026-12-03T14:30:00.000+00:00"),
          err("KeyError", "swingbot.a", "2026-12-03T15:00:00.000+00:00", "latest"),
          err("KeyError", "swingbot.a", "2026-12-03T14:10:00.000+00:00", "middle"))
    rows = summarize(str(tmp_path))["errors"]
    assert rows[0] == {"exc_type": "KeyError", "logger": "swingbot.a", "message": "latest",
                       "count": 3, "first_seen": "2026-12-03T14:00:00.000+00:00",
                       "last_seen": "2026-12-03T15:00:00.000+00:00"}
    assert rows[1]["exc_type"] == "ValueError" and rows[1]["count"] == 1


def test_errors_merge_across_files(tmp_path):
    write(tmp_path, "2026-12-02", err("KeyError", "swingbot.a", "2026-12-02T14:00:00.000+00:00"))
    write(tmp_path, "2026-12-03", err("KeyError", "swingbot.a", "2026-12-03T09:00:00.000+00:00"))
    row = summarize(str(tmp_path), days=5)["errors"][0]
    assert row["count"] == 2
    assert row["first_seen"].startswith("2026-12-02") and row["last_seen"].startswith("2026-12-03")


def test_equal_counts_put_the_most_recent_first(tmp_path):
    write(tmp_path, "2026-12-03",
          err("KeyError", "swingbot.old", "2026-12-03T14:00:00.000+00:00"),
          err("KeyError", "swingbot.new", "2026-12-03T16:00:00.000+00:00"))
    assert [r["logger"] for r in summarize(str(tmp_path))["errors"]] == [
        "swingbot.new", "swingbot.old"]


def test_top_errors_are_capped_at_ten(tmp_path):
    lines = [err("KeyError", f"swingbot.m{n:02d}", "2026-12-03T14:00:00.000+00:00")
             for n in range(1, 13) for _ in range(n)]
    write(tmp_path, "2026-12-03", *lines)
    rows = summarize(str(tmp_path))["errors"]
    assert len(rows) == events_summary.TOP_ERRORS
    assert [r["count"] for r in rows] == list(range(12, 2, -1))
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_summary_sections.py`
Expected: FAIL — `test_the_full_summary_has_the_contract_keys_in_order` sees only seven keys and the section tests raise `KeyError: 'freshness'` / `'scan'` / `'latency'` / `'errors'`.

- [ ] **Step 3: Implement the four sections in `swingbot/core/infra/events_summary.py`**

Add `_collect_freshness`/`_finish_freshness`, `_collect_scan`/`_finish_scan`,
`_collect_latency`/`_finish_latency`, `_collect_errors`/`_finish_errors` per
**Design**, then append to `SECTIONS`, in this order:

```python
    Section("freshness", ("quotes.summary",), _collect_freshness, _finish_freshness),
    Section("scan", ("scan.finished",), _collect_scan, _finish_scan),
    Section("latency", ("alert.posted", "exit.detected"), _collect_latency, _finish_latency),
    Section("errors", ("error",), _collect_errors, _finish_errors),
```

`_collect_latency` maps the event name to its field with a two-entry dict
(`{"alert.posted": "signal_to_post_s", "exit.detected": "touch_to_detect_s"}`),
not an `if` chain. Split any helper that nears complexity 10 (the error merge
is the likeliest: put the per-row merge in `_merge_error(into, row)`).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_events_summary_sections.py`
Expected: all pass, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/infra/test_events_summary.py`
Expected: still all pass (V261-15's tests read only their own keys).

Run: `python -m radon cc -s -n C swingbot/core/infra/events_summary.py`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/infra/events_summary.py tests/infra/test_events_summary_sections.py
git commit -m "feat(v261): events summary freshness, scan, latency and top-errors sections"
```

### Task V261-17: Operator CLI `events_report.py`

**Model:** haiku — a thin argparse wrapper and plain-text tables over a dict whose shape is fixed by the contract.

**Files:**
- Create: `scripts/ops/events_report.py`
- Create: `tests/scripts/test_events_report.py` (suite `tooling`)

**Interfaces:**
- Consumes: `events_summary.summarize(events_dir, days=1, date=None) -> dict` in the full contract shape, `events_summary.clear_memo()` (V261-15/V261-16). `summarize` raises `ValueError` for `days < 1` or a malformed `date`.
- Produces: `render(summary: dict) -> str`; `main(argv: list[str] | None = None) -> int`. V261-24 runs it on the VM: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --days 10"`.

**Design:**

- Shebang `#!/usr/bin/env python3`; docstring with the usage line
  `events_report.py [--days N] [--date YYYY-MM-DD] [--json] [--events-dir DIR]`
  and the VM command above. Same import pattern as `scripts/ops/emit_event.py`
  (V261-14): `REPO = Path(__file__).resolve().parents[2]`, insert `str(REPO)`
  at `sys.path[0]` when absent, then
  `from swingbot.core.infra import events_summary  # noqa: E402`. It never
  imports `swingbot.config`; `--events-dir` defaults to
  `str(REPO / "logs" / "events")` (the bind-mounted `/app/logs/events` in the
  container).
- `_parser()`: `--days` with `type=_positive_int` (`int(text)`, `< 1` or not a
  number → `argparse.ArgumentTypeError`), default 1, help text **"how many of
  the newest event files to read; any positive integer (the admin Events tab
  offers only 1, 5 and 10)"**; `--date` with `type=_iso_date` (returns the
  string after `datetime.date.fromisoformat` accepts it, else
  `ArgumentTypeError`), help "read only this NY trading date's file; overrides
  --days"; `--json` (`store_true`, "print the raw summary as JSON");
  `--events-dir`.
- `main(argv)`: parse, `summary = events_summary.summarize(args.events_dir,
  days=args.days, date=args.date)`, print `json.dumps(summary, indent=2)` with
  `--json`, else `render(summary)`; return 0. Argument errors exit 2 through
  argparse.
- `render(summary)`: one block per section from a table
  `_BLOCKS = (("Providers", _providers), ("Rate limits", _ratelimits),
  ("Budget fail-open", _budget), ("Quote freshness", _freshness),
  ("Scan", _scan), ("Latency", _latency), ("Top errors", _errors))`, each
  `_x(summary) -> list[str]`; preceded by the header lines
  `Event files: <dates comma-separated | none>`, `Unreadable files: <dates>`
  (only when `files_failed` is non-empty), `Lines skipped: <n>`. Blocks are
  separated by a blank line and start with their title.
- `_fmt(value)`: `None` → `"n/a"`, `float` → `f"{value:.1f}"`, else `str(value)`.
  A missing number is never printed as 0.
- `_table(headers: list[str], rows: list[list[str]]) -> list[str]`: left-aligned
  columns padded to the widest cell, two spaces between columns, a header row,
  a dashes row; no rows → `["  none"]`.
- Columns: Providers `provider kind calls p50_ms p95_ms outcomes` (outcomes as
  `ok=11 error=1`); Rate limits `service endpoint hits`; Budget fail-open
  `operation count`; Quote freshness `scans age_p50_s age_p95_s missing
  by_source` (one row, `by_source` as `alpaca=300 yfinance=40`, empty → `-`);
  Scan `scans duration_p50_s duration_p90_s` then a phases table
  `phase p50_s p90_s`; Latency `metric n p50_s p90_s` with the rows
  `signal_to_post` and `touch_to_detect`; Top errors `count exc_type logger
  last_seen message`.

- [ ] **Step 1: Write the failing tests** — `tests/scripts/test_events_report.py`

```python
"""V261-17: scripts/ops/events_report.py, the operator's plain-text view of the
events summary. Loaded from its path: scripts/ops is not a package."""
import importlib.util
import json
import pathlib

import pytest

from swingbot.core.infra import events_summary

REPO = pathlib.Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "events_report", REPO / "scripts" / "ops" / "events_report.py")
events_report = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(events_report)

SUMMARY = {
    "files": ["2026-12-03", "2026-12-02"], "files_failed": ["2026-12-01"], "lines_skipped": 2,
    "providers": [{"provider": "alpaca", "kind": "bars", "calls": 12, "latency_ms_p50": 210.0,
                   "latency_ms_p95": 480.0, "outcomes": {"error": 1, "ok": 11}}],
    "ratelimits": [{"service": "discord", "endpoint": "POST /channels/{id}/messages", "hits": 2}],
    "budget_failed_open": [],
    "freshness": {"scans": 4, "age_s_p50": None, "age_s_p95": None,
                  "by_source": {"alpaca": 300, "yfinance": 40}, "missing": 6},
    "scan": {"scans": 4, "duration_s_p50": 61.2, "duration_s_p90": 75.0,
             "phases": [{"phase": "crawl", "p50": 20.1, "p90": 25.0}]},
    "latency": {"signal_to_post_s": {"n": 3, "p50": 70.1, "p90": 88.0},
                "touch_to_detect_s": {"n": 0, "p50": None, "p90": None}},
    "errors": [{"exc_type": "KeyError", "logger": "swingbot.x", "message": "missing 'k'",
                "count": 5, "first_seen": "2026-12-03T14:30:00.000+00:00",
                "last_seen": "2026-12-03T15:02:11.000+00:00"}],
}


@pytest.fixture(autouse=True)
def _fresh_memo():
    events_summary.clear_memo()
    yield
    events_summary.clear_memo()


def write_day(folder, day, *events):
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"ts": f"{day}T14:30:00.000+00:00", "event": name, "container": "bot",
                         "pid": 1, "scan_id": None, **fields}) for name, fields in events]
    (folder / f"events-{day}.jsonl").write_text("".join(l + "\n" for l in lines), encoding="utf-8")


CALL = ("provider.call", {"provider": "alpaca", "kind": "bars", "symbols": 3,
                          "latency_ms": 210.0, "outcome": "ok", "http_status": None})


def test_render_shows_every_section_and_the_file_header():
    text = events_report.render(SUMMARY)
    for title in ("Providers", "Rate limits", "Budget fail-open", "Quote freshness",
                  "Scan", "Latency", "Top errors"):
        assert title in text
    assert "Event files: 2026-12-03, 2026-12-02" in text
    assert "Unreadable files: 2026-12-01" in text
    assert "Lines skipped: 2" in text
    assert "480.0" in text and "ok=11" in text and "POST /channels/{id}/messages" in text
    assert "alpaca=300 yfinance=40" in text and "crawl" in text and "KeyError" in text


def test_missing_numbers_print_na_never_zero():
    text = events_report.render(SUMMARY)
    touch = next(l for l in text.splitlines() if l.lstrip().startswith("touch_to_detect"))
    assert touch.split()[1:] == ["0", "n/a", "n/a"]
    fresh = next(l for l in text.splitlines() if "alpaca=300" in l)
    assert fresh.split()[:4] == ["4", "n/a", "n/a", "6"]


def test_an_empty_summary_reads_none(tmp_path, capsys):
    assert events_report.main(["--events-dir", str(tmp_path / "events")]) == 0
    out = capsys.readouterr().out
    assert "Event files: none" in out and "  none" in out
    assert "Unreadable files" not in out


def test_the_report_reads_real_files(tmp_path, capsys):
    folder = tmp_path / "events"
    write_day(folder, "2026-12-03", CALL, ("error", {"logger": "swingbot.y",
                                                     "exc_type": "ValueError", "message": "bad"}))
    assert events_report.main(["--events-dir", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "alpaca" in out and "ValueError" in out and "swingbot.y" in out


def test_json_prints_the_summary_itself(tmp_path, capsys):
    folder = tmp_path / "events"
    write_day(folder, "2026-12-03", CALL)
    assert events_report.main(["--events-dir", str(folder), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == events_summary.summarize(str(folder))


def test_days_takes_any_positive_integer(tmp_path, capsys):
    folder = tmp_path / "events"
    for day in ("2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02"):
        write_day(folder, day, CALL)
    events_report.main(["--events-dir", str(folder), "--days", "3", "--json"])
    assert json.loads(capsys.readouterr().out)["files"] == [
        "2026-12-02", "2026-12-01", "2026-11-30"]


def test_date_reads_one_file(tmp_path, capsys):
    folder = tmp_path / "events"
    for day in ("2026-12-01", "2026-12-02"):
        write_day(folder, day, CALL)
    events_report.main(["--events-dir", str(folder), "--date", "2026-12-01", "--json"])
    assert json.loads(capsys.readouterr().out)["files"] == ["2026-12-01"]


@pytest.mark.parametrize("argv", [["--days", "0"], ["--days", "-2"], ["--days", "ten"],
                                  ["--date", "2026-02-30"], ["--date", "yesterday"]])
def test_bad_arguments_exit_2(tmp_path, argv):
    with pytest.raises(SystemExit) as exc:
        events_report.main(["--events-dir", str(tmp_path), *argv])
    assert exc.value.code == 2


def test_help_says_days_accepts_any_positive_integer(capsys):
    with pytest.raises(SystemExit) as exc:
        events_report.main(["--help"])
    assert exc.value.code == 0
    assert "any positive integer" in " ".join(capsys.readouterr().out.split())
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_events_report.py`
Expected: collection error — `FileNotFoundError` for `scripts/ops/events_report.py`.

- [ ] **Step 3: Create `scripts/ops/events_report.py`** per **Design**.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_events_report.py`
Expected: all pass, `0 failed`.

Run: `python -m radon cc -s -n C scripts/ops/events_report.py`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/events_report.py tests/scripts/test_events_report.py
git commit -m "feat(v261): events_report.py operator CLI over the events summary"
```

# Phase 2 — Admin surfaces

### Task V261-18: Admin route `/system/events/summary`

**Model:** sonnet — a new read-only endpoint following the `ops_health.py` pattern, plus the access-matrix row that keeps it admin-only.

**Files:**
- Create: `swingbot/admin/api_v1/system_events.py`
- Modify: `swingbot/admin/api_v1/__init__.py:212-215` — add `system_events` to the endpoint-module import tuple in `register()`
- Modify: `tests/admin/access_expectations.py:47-50` — `_ADMIN_GET` gains `"/system/events/summary"`
- Create: `tests/admin/test_api_v1_system_events.py` (suite `admin`, matched by `tests/admin/test_api*.py`)

**Interfaces:**
- Consumes: `events_summary.summarize(events_dir, days=1, date=None) -> dict`, `events_summary.ALLOWED_DAYS`, `events_summary.clear_memo()` (V261-15/V261-16); `config.EVENTS_DIR` (V261-1); `swallowed(log, tag, exc, msg="", *args, level=..., exc_info=False)` and `swallowed.snapshot() -> dict[str, dict]` (exist, `swingbot/core/infra/swallowed.py:62,77`); `api_v1`, `error(code, message, status)` (`from . import api_v1, error`, as `system.py:44`); `require_auth` (`.auth`). `/api/v1/system*` is already in `ADMIN_ONLY_PREFIXES` (`swingbot/admin/access.py:18`), so the route is admin-only without code of its own.
- Produces (index `## Contracts`): `GET /api/v1/system/events/summary?days=1|5|10` → 200 with the summary dict; a missing `days` means 1; any other value → `error("invalid", "days must be one of [1, 5, 10]", 400)`; a summariser exception → `error("unavailable", "Could not read the event files", 500)` after `swallowed(log, "infra.events_summary.route", exc, level=logging.ERROR, exc_info=True)`. V261-20 calls it from the SPA.

**Design:**

- Module docstring: the route reads event files only, never the database;
  `days` is restricted to `ALLOWED_DAYS` because a cold 10-day summary is CPU
  work on the single admin worker (`deploy/gunicorn.conf.py:20-24`) and the
  tab never auto-polls; the operator CLI takes any positive integer instead.
- `_days(raw: str | None) -> int | None`: `None` → `1`; `int(raw)` raising
  `ValueError` → `None`; a value not in `events_summary.ALLOWED_DAYS` → `None`.
- `get_events_summary()` under `@api_v1.route("/system/events/summary",
  methods=["GET"])` and `@require_auth`: bad `days` → the 400; then
  `events_summary.summarize(config.EVENTS_DIR, days=days)` inside
  `try`/`except Exception` → the tagged swallow and the 500; else
  `jsonify(summary)`. Call `summarize` through the module attribute
  (`events_summary.summarize`) so the tests can replace it.

- [ ] **Step 1: Write the failing tests** — `tests/admin/test_api_v1_system_events.py`

```python
"""V261-18: GET /api/v1/system/events/summary -- the events summary for the
System > Events tab. Admin only, read-only, files only."""
import json

import pytest

from swingbot.core.infra import events_summary
from swingbot.core.infra import swallowed as swallowed_mod
from tests.admin.api_v1_contract import NULLABLE_NUMBER, assert_error, assert_shape

_LOGIN = {"username": "admin", "password": "admin"}
URL = "/api/v1/system/events/summary"


@pytest.fixture
def logged_in(client):
    client.post("/api/v1/session", json=_LOGIN)
    return client


@pytest.fixture(autouse=True)
def _fresh_memo():
    events_summary.clear_memo()
    yield
    events_summary.clear_memo()


@pytest.fixture
def events_dir(admin_app, tmp_path, monkeypatch):
    from swingbot import config

    folder = tmp_path / "events"
    folder.mkdir()
    monkeypatch.setattr(config, "EVENTS_DIR", str(folder))
    return folder


def write_day(folder, day, *events):
    lines = [json.dumps({"ts": f"{day}T14:30:00.000+00:00", "event": name, "container": "bot",
                         "pid": 1, "scan_id": None, **fields}) for name, fields in events]
    (folder / f"events-{day}.jsonl").write_text("".join(l + "\n" for l in lines), encoding="utf-8")


CALL = ("provider.call", {"provider": "alpaca", "kind": "bars", "symbols": 3,
                          "latency_ms": 210.0, "outcome": "ok", "http_status": None})
DAYS = ("2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01")


def test_requires_auth(client):
    assert_error(client.get(URL), "auth", 401)


def test_a_viewer_is_refused(viewer_client):
    client, _row = viewer_client
    assert client.get(URL).status_code == 403


def test_the_contract_shape(logged_in, events_dir):
    write_day(events_dir, "2026-12-01", CALL)
    r = logged_in.get(URL)
    assert r.status_code == 200
    body = r.get_json()
    assert_shape(body, {"files": list, "files_failed": list, "lines_skipped": int,
                        "providers": list, "ratelimits": list, "budget_failed_open": list,
                        "freshness": dict, "scan": dict, "latency": dict, "errors": list})
    assert_shape(body["providers"][0], {"provider": str, "kind": str, "calls": int,
                                        "latency_ms_p50": NULLABLE_NUMBER,
                                        "latency_ms_p95": NULLABLE_NUMBER, "outcomes": dict},
                 where="providers[0]")
    assert_shape(body["freshness"], {"scans": int, "age_s_p50": NULLABLE_NUMBER,
                                     "age_s_p95": NULLABLE_NUMBER, "by_source": dict,
                                     "missing": int}, where="freshness")
    assert body["latency"]["touch_to_detect_s"] == {"n": 0, "p50": None, "p90": None}


def test_no_days_means_one_day(logged_in, events_dir):
    for day in DAYS:
        write_day(events_dir, day, CALL)
    assert logged_in.get(URL).get_json()["files"] == ["2026-12-01"]


@pytest.mark.parametrize("days,expected", [("1", 1), ("5", 5), ("10", 6)])
def test_each_allowed_range_reads_that_many_newest_files(logged_in, events_dir, days, expected):
    for day in DAYS:
        write_day(events_dir, day, CALL)
    body = logged_in.get(f"{URL}?days={days}").get_json()
    assert len(body["files"]) == expected
    assert body["providers"][0]["calls"] == expected


@pytest.mark.parametrize("raw", ["0", "2", "11", "-1", "abc", "", "1.0", "true"])
def test_any_other_days_is_a_400(logged_in, events_dir, raw):
    r = logged_in.get(f"{URL}?days={raw}")
    assert_error(r, "invalid", 400)
    assert r.get_json()["error"]["message"] == "days must be one of [1, 5, 10]"


def test_an_empty_folder_is_a_200_with_empty_sections(logged_in, events_dir):
    body = logged_in.get(URL).get_json()
    assert body["files"] == [] and body["providers"] == [] and body["errors"] == []


def test_the_route_reads_the_configured_events_dir(logged_in, events_dir, monkeypatch):
    seen = []
    monkeypatch.setattr(events_summary, "summarize",
                        lambda folder, days=1, date=None: seen.append((folder, days, date)) or {})
    assert logged_in.get(f"{URL}?days=5").status_code == 200
    assert seen == [(str(events_dir), 5, None)]


def test_a_summariser_failure_is_a_500_and_a_counted_swallow(logged_in, events_dir, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("disk on fire")

    before = swallowed_mod.snapshot().get("infra.events_summary.route", {}).get("count", 0)
    monkeypatch.setattr(events_summary, "summarize", boom)
    r = logged_in.get(URL)
    assert_error(r, "unavailable", 500)
    assert r.get_json()["error"]["message"] == "Could not read the event files"
    after = swallowed_mod.snapshot()["infra.events_summary.route"]["count"]
    assert after == before + 1
```

- [ ] **Step 2: Add the access row** — in `tests/admin/access_expectations.py` `_ADMIN_GET`, after `"/system/health"`:

```python
    "/jobs/tune/defaults", "/system/events/summary", "/system/health", "/system/logs",
```

(keep the list's alphabetical order; the rest of the list is unchanged).

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_events.py`
Expected: FAIL — the authed requests get `404 not_found` (no such route); `test_requires_auth` may already pass.

Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Expected: FAIL in `test_no_row_names_a_rule_that_is_gone` — the new row names a route the app does not serve yet.

- [ ] **Step 4: Create `swingbot/admin/api_v1/system_events.py`** per **Design**; register it

In `swingbot/admin/api_v1/__init__.py::register`, add `system_events` to the
import tuple, keeping it alphabetical:

```python
    from . import (access_hook, analytics, benchmark, calendar, cancel_precision, dashboard,  # noqa: F401
                   equity, feed_posts, guide, jobs, live, market, market_regime,
                   market_updates, ops_health, reports, research, risk, session, system,
                   system_events, trade_commands, trades, users, versions,
                   watchlist)  # (routes + the v207 access hook)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_events.py`
Expected: all pass, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/admin/test_access.py`
Expected: all pass (the parametrised viewer matrix now includes the new route).

Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Expected: all pass.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: pass — the new handler is tagged (`infra.` prefix accepted since V261-3), so the untagged count is unchanged.

Run: `python -m radon cc -s -n C swingbot/admin/api_v1/system_events.py`
Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/system_events.py swingbot/admin/api_v1/__init__.py tests/admin/access_expectations.py tests/admin/test_api_v1_system_events.py
git commit -m "feat(v261): GET /api/v1/system/events/summary admin route"
```

### Task V261-19: Logs page `refresher` source (API + UI)

**Model:** sonnet — a third table row through API and SPA plus a behaviour-preserving helper refactor that lowers the swallow ratchet; spans Python and Angular.

**Files:**
- Modify: `swingbot/admin/helpers.py:432-473` — the four log helpers delegate to two shared ones; two refresher helpers added
- Modify: `swingbot/admin/api_v1/system.py:329, 358-364, 402-407` — `_LOG_SOURCES`, `_log_text`, `_log_path`, `clear_logs`
- Modify: `tests/infra/test_swallowed_ratchet.py:43` — `BASELINE` lowered to the measured value
- Create: `tests/admin/test_api_v1_system_logs_refresher.py` (suite `admin`)
- Modify: `frontend/src/app/stores/system.store.ts:30` — `LogSource`
- Modify: `frontend/src/app/workspaces/system/logs-tab.ts:39, 165` — doc line and `sources`
- Modify: `frontend/src/app/workspaces/system/logs-tab.spec.ts` — new `describe` block

**Interfaces:**
- Consumes: `config.REFRESHER_LOG_FILE = os.path.join(LOG_DIR, "refresher.log")` (V261-1), written by the refresher since V261-13; the swallow ratchet's `infra` tag (V261-3).
- Produces (index `## Contracts`): `_LOG_SOURCES = ("bot", "admin", "refresher")`; frontend `export type LogSource = 'bot' | 'admin' | 'refresher'` (V261-20 edits the same store file after this task). `helpers._tail_refresher_log(n: int = 500) -> str`, `helpers._clear_refresher_log() -> tuple[bool, str]`.

**Design:**

- **helpers.py.** Two shared helpers, each catching `OSError` only (what
  `os.path.exists`/`open`/`readlines`/`write` raise here; reading uses
  `errors="replace"`, so no decode error escapes):
  - `_tail_file(path: str, n: int, label: str, missing: str) -> str` —
    missing file → `missing`; empty → `f"({label} file is empty)"`; read error →
    `f"(could not read {label} file: {e})"`; else the last `n` lines joined.
  - `_clear_file(path: str, label: str) -> tuple[bool, str]` — `Label` = `label`
    with its first letter upper-cased; missing → `(False, f"{Label} file doesn't
    exist yet.")`; truncated → `(True, f"{Label} file cleared.")`; write error →
    `(False, f"Could not clear {label} file: {e}")`.
  - The existing four keep their names, signatures and **exact** messages by
    delegating: `_tail_log` → `(config.LOG_FILE, n, "log", "(no log file yet
    -- nothing has been logged since this file was created)")`;
    `_tail_admin_log` → `(config.ADMIN_LOG_FILE, n, "admin log", "(no admin
    log yet — admin UI activity will appear here after the next page
    interaction)")`; `_clear_log` → `(config.LOG_FILE, "log")`;
    `_clear_admin_log` → `(config.ADMIN_LOG_FILE, "admin log")`.
  - New: `_tail_refresher_log(n=500)` → `(config.REFRESHER_LOG_FILE, n,
    "refresher log", "(no refresher log yet -- the refresher writes here from
    its next start)")`; `_clear_refresher_log()` → `(config.REFRESHER_LOG_FILE,
    "refresher log")`.
  - `config.*` is read at call time (tests monkeypatch it). The four untagged
    `except Exception` handlers disappear, so the ratchet's count falls by 4.
- **system.py.** `_LOG_SOURCES = ("bot", "admin", "refresher")` and three
  lookup tables replace the `if source == "admin"` ternaries:

```python
_LOG_FILES = {"bot": "LOG_FILE", "admin": "ADMIN_LOG_FILE", "refresher": "REFRESHER_LOG_FILE"}
_LOG_TAIL = {"bot": "_tail_log", "admin": "_tail_admin_log", "refresher": "_tail_refresher_log"}
_LOG_CLEAR = {"bot": "_clear_log", "admin": "_clear_admin_log", "refresher": "_clear_refresher_log"}
```

  `_log_path(source)` = `getattr(config, _LOG_FILES[source])`; `_log_text`
  and `clear_logs` keep their lazy `from swingbot.admin import helpers` import
  (the circular-import reason in `api_v1/__init__.py`) and call
  `getattr(helpers, _LOG_TAIL[source])(lines)` /
  `getattr(helpers, _LOG_CLEAR[source])()`. The 400 message now lists three
  sources through the existing f-string.
- **Frontend.** `LogSource` gains `'refresher'`; `LogsTab.sources` becomes
  `['bot', 'admin', 'refresher']`; the class doc reads "bot, admin or
  refresher". `setLogSource`, `clearLogs`, `rawLogUrl` and the page header's
  Clear confirmation already take any `LogSource`, so nothing else changes.
  The three source buttons sit in the toolbar's `source` slot, inline from
  `xs`; three short labels fit at 390 px and keep `sb-button`'s 44 px height.

- [ ] **Step 1: Write the failing API tests** — `tests/admin/test_api_v1_system_logs_refresher.py`

```python
"""V261-19: the refresher log as a third Logs source -- read, raw, clear -- and
the two older sources keeping their exact messages through the helper refactor."""
import pytest

from tests.admin.api_v1_contract import assert_error

_LOGIN = {"username": "admin", "password": "admin"}


@pytest.fixture
def logged_in(client):
    client.post("/api/v1/session", json=_LOGIN)
    return client


@pytest.fixture
def log_files(admin_app, tmp_path, monkeypatch):
    from swingbot import config

    paths = {name: tmp_path / f"{name}.log" for name in ("bot", "admin", "refresher")}
    monkeypatch.setattr(config, "LOG_FILE", str(paths["bot"]))
    monkeypatch.setattr(config, "ADMIN_LOG_FILE", str(paths["admin"]))
    monkeypatch.setattr(config, "REFRESHER_LOG_FILE", str(paths["refresher"]))
    return paths


def test_refresher_source_reads_the_refresher_log(logged_in, log_files):
    log_files["bot"].write_text("BOT LINE\n", encoding="utf-8")
    log_files["refresher"].write_text("REFRESHER LINE\n", encoding="utf-8")
    body = logged_in.get("/api/v1/system/logs?source=refresher").get_json()
    assert body["source"] == "refresher"
    assert body["path"] == str(log_files["refresher"])
    assert "REFRESHER LINE" in body["content"] and "BOT LINE" not in body["content"]


def test_refresher_raw_stays_text_plain(logged_in, log_files):
    log_files["refresher"].write_text("raw refresher\n", encoding="utf-8")
    r = logged_in.get("/api/v1/system/logs/raw?source=refresher")
    assert r.mimetype == "text/plain"
    assert r.get_data(as_text=True) == "raw refresher\n"


def test_delete_clears_only_the_refresher_log(logged_in, log_files):
    for name in log_files:
        log_files[name].write_text(f"{name}\n", encoding="utf-8")
    body = logged_in.delete("/api/v1/system/logs?source=refresher").get_json()
    assert body == {"source": "refresher", "ok": True, "message": "Refresher log file cleared."}
    assert log_files["refresher"].read_text() == ""
    assert log_files["bot"].read_text() == "bot\n" and log_files["admin"].read_text() == "admin\n"


def test_a_missing_refresher_log_is_a_message_not_an_error(logged_in, log_files):
    body = logged_in.get("/api/v1/system/logs?source=refresher").get_json()
    assert body["content"] == "(no refresher log yet -- the refresher writes here from its next start)"
    r = logged_in.delete("/api/v1/system/logs?source=refresher")
    assert r.status_code == 200
    assert r.get_json()["ok"] is False
    assert r.get_json()["message"] == "Refresher log file doesn't exist yet."


def test_an_empty_refresher_log_says_so(logged_in, log_files):
    log_files["refresher"].write_text("", encoding="utf-8")
    body = logged_in.get("/api/v1/system/logs?source=refresher").get_json()
    assert body["content"] == "(refresher log file is empty)"


def test_an_unreadable_refresher_log_reports_the_reason(logged_in, log_files, tmp_path, monkeypatch):
    from swingbot import config

    folder = tmp_path / "a-directory"
    folder.mkdir()
    monkeypatch.setattr(config, "REFRESHER_LOG_FILE", str(folder))   # open() raises an OSError
    body = logged_in.get("/api/v1/system/logs?source=refresher").get_json()
    assert body["content"].startswith("(could not read refresher log file: ")
    cleared = logged_in.delete("/api/v1/system/logs?source=refresher").get_json()
    assert cleared["ok"] is False
    assert cleared["message"].startswith("Could not clear refresher log file: ")


def test_an_unknown_source_names_all_three(logged_in, log_files):
    r = logged_in.get("/api/v1/system/logs?source=nonsense")
    assert_error(r, "invalid", 400)
    assert r.get_json()["error"]["message"] == "source must be one of ['bot', 'admin', 'refresher']"


@pytest.mark.parametrize("source,content,cleared", [
    ("bot", "(no log file yet -- nothing has been logged since this file was created)",
     "Log file doesn't exist yet."),
    ("admin", "(no admin log yet — admin UI activity will appear here after the next page "
              "interaction)", "Admin log file doesn't exist yet."),
])
def test_the_older_sources_keep_their_exact_messages(logged_in, log_files, source, content, cleared):
    body = logged_in.get(f"/api/v1/system/logs?source={source}").get_json()
    assert body["content"] == content
    assert logged_in.delete(f"/api/v1/system/logs?source={source}").get_json()["message"] == cleared


@pytest.mark.parametrize("source,empty,done", [
    ("bot", "(log file is empty)", "Log file cleared."),
    ("admin", "(admin log file is empty)", "Admin log file cleared."),
])
def test_the_older_sources_keep_their_empty_and_cleared_messages(logged_in, log_files, source,
                                                                 empty, done):
    log_files[source].write_text("", encoding="utf-8")
    assert logged_in.get(f"/api/v1/system/logs?source={source}").get_json()["content"] == empty
    assert logged_in.delete(f"/api/v1/system/logs?source={source}").get_json()["message"] == done
```

- [ ] **Step 2: Write the failing frontend tests** — append to `frontend/src/app/workspaces/system/logs-tab.spec.ts`

```ts
describe('LogsTab refresher source (v261)', () => {
  async function ready(): Promise<{
    fixture: ComponentFixture<LogsTab>;
    backend: HttpTestingController;
    el: HTMLElement;
  }> {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne((r) => r.url === '/api/v1/system/logs').flush(payload({ content: 'bot up' }));
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, backend, el: fixture.nativeElement as HTMLElement };
  }

  function sourceButton(el: HTMLElement, name: string): HTMLButtonElement | undefined {
    return [...el.querySelectorAll('button')].find((b) => b.textContent?.trim() === name);
  }

  it('offers bot, admin and refresher, with bot pressed', async () => {
    const { el } = await ready();
    for (const name of ['bot', 'admin', 'refresher']) {
      expect(sourceButton(el, name)).toBeTruthy();
    }
    expect(sourceButton(el, 'bot')!.getAttribute('aria-pressed')).toBe('true');
    expect(sourceButton(el, 'refresher')!.getAttribute('aria-pressed')).toBe('false');
  });

  it('loads the refresher log when its source is picked', async () => {
    const { fixture, backend, el } = await ready();
    sourceButton(el, 'refresher')!.click();
    backend
      .expectOne(
        (r) => r.url === '/api/v1/system/logs' && r.params.get('source') === 'refresher',
      )
      .flush(payload({ source: 'refresher', path: 'logs/refresher.log', content: 'refresher up' }));
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('refresher up');
    expect(sourceButton(el, 'refresher')!.getAttribute('aria-pressed')).toBe('true');
    expect(el.querySelector('a.raw')!.getAttribute('href')).toContain('source=refresher');
  });

  it('clears the refresher log, not the bot log', async () => {
    const { fixture, backend, el } = await ready();
    sourceButton(el, 'refresher')!.click();
    backend
      .expectOne((r) => r.url === '/api/v1/system/logs' && r.method === 'GET')
      .flush(payload({ source: 'refresher', content: 'x' }));
    await fixture.whenStable();

    TestBed.inject(SystemStore).clearLogs();
    const clear = backend.expectOne(
      (r) => r.url === '/api/v1/system/logs' && r.method === 'DELETE',
    );
    expect(clear.request.params.get('source')).toBe('refresher');
  });
});
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_logs_refresher.py`
Expected: FAIL — `source=refresher` is a 400 (`invalid`); the older-source message tests already pass (they pin the refactor).

Run (from `frontend/`): `npx vitest run src/app/workspaces/system/logs-tab.spec.ts`
Expected: the three new tests FAIL (no `refresher` button); the existing ones pass.

- [ ] **Step 4: Implement** `swingbot/admin/helpers.py` and `swingbot/admin/api_v1/system.py` per **Design**, then the three frontend edits.

- [ ] **Step 5: Lower the swallow ratchet to the measured count**

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: FAIL `the untagged count fell to N: lower BASELINE to N`, with `N` four below the current `BASELINE` (227 → 223 unless an earlier v261 task already moved it). Set `BASELINE: int = N` at `tests/infra/test_swallowed_ratchet.py:43` and re-run: PASS.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_logs_refresher.py`
Expected: all pass.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_scan.py`
Expected: all pass (the existing bot/admin log tests are unchanged).

Run (from `frontend/`): `npx vitest run src/app/workspaces/system/logs-tab.spec.ts src/app/stores/system.store.spec.ts src/app/workspaces/system/system.spec.ts`
Expected: all pass.

Run (from `frontend/`): `npx tsc --noEmit -p tsconfig.app.json`
Expected: no errors (every `LogSource` switch still type-checks).

Run: `python -m radon cc -s -n C swingbot/admin/helpers.py swingbot/admin/api_v1/system.py`
Expected: no line for any function this task touched.

- [ ] **Step 7: Check the Logs tab at all three widths**

With the dev server up and signed in (`docs/claude/ui-design.md` § Checklist):
`node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,768,1440`
Expected: exit 0; `/system?tab=logs` (already in `ROUTES`) reports no `overflow`, `tap` or `clipped` finding for the three source buttons.

- [ ] **Step 8: Commit** (two scoped commits)

```bash
git add swingbot/admin/helpers.py swingbot/admin/api_v1/system.py tests/infra/test_swallowed_ratchet.py tests/admin/test_api_v1_system_logs_refresher.py
git commit -m "feat(v261): refresher log as a third Logs source in the admin API"
git add frontend/src/app/stores/system.store.ts frontend/src/app/workspaces/system/logs-tab.ts frontend/src/app/workspaces/system/logs-tab.spec.ts
git commit -m "feat(v261): Logs tab offers the refresher log"
```

