"""Measure how much looked-up code agents on one plan fetch again (spec v258 section 6).

    python scripts/dev/shared_lookups.py --root <config root> [--root ...]
        [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--cache <dir>]

A root is a Claude config root (the folder that holds projects/). Each subagent
transcript is reduced to a Run: what it looked up, as short line hashes, never
as text. Transcript discovery, parsing and de-duplication come from agent_cost.

Fixed definitions: a code lookup is an agent_cost lookup that names no excluded
path (packs, briefs, handoffs, findings, specs, plans); lines shorter than
MIN_LINE characters are ignored; a plan is identified by a path in the dispatch
prompt, never by a bare vN.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, Mapping, NamedTuple, Sequence

# scripts/dev is sys.path[0] when run directly, but not when a test loads this
# file via spec_from_file_location (same reason as agent_cost.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_cost  # noqa: E402

UNATTRIBUTED = "unattributed"
MIN_LINE = 25
WRITER = "plan-writer"
REVIEWER = "task-reviewer"
IMPLEMENTER = "task-implementer"

EXCLUDED_RE = re.compile(
    r"\.superpowers[\\/]+(?:ctx|briefs|sdd)(?![\w-])|docs[\\/]+superpowers[\\/]+(?:specs|plans)(?![\w-])")
_DELIVERED_RE = re.compile(
    r"\.superpowers[\\/]+(?:ctx[\\/]+[^\\/\s]+[\\/]+part-|sdd[\\/]+[^\\/\s]+[\\/]+task-[\w-]+-handoff)")
_HANDOFF_RE = re.compile(r"\.superpowers[\\/]+sdd[\\/]+([^\\/\s]+)[\\/]+task-([A-Za-z0-9-]+)-handoff\.md")
_PLAN_RE = re.compile(r"docs[\\/]+superpowers[\\/]+plans[\\/]+(?:[\w.-]+[\\/]+)*(\d{4}-\d\d-\d\d-v\d+-[\w.-]+?)\.md")
_SPEC_RE = re.compile(r"docs[\\/]+superpowers[\\/]+specs[\\/]+(?:[\w.-]+[\\/]+)*(\d{4}-\d\d-\d\d-v\d+-[\w.-]+?)\.md")
_PART_RE = re.compile(r"_\d+[a-z]?(?:-.*)?$")
_MODE_RE = re.compile(r"\bmode=(index|part)\b")
_HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?(?:^[ \t]*\2[ \t]*$|\Z)", re.S | re.M)
_CAT_WRITE_RE = re.compile(r"\bcat\s*>>?[^\n;&|]*")
_NUMBER_RE = re.compile(r"^\s*\d+(?:\t|→|[:-])")
_PATH_NUMBER_RE = re.compile(r"^(?:[A-Za-z]:)?[\w./\\~-]+\.\w+[:-]\d+[:-]")
_SAVED_RE = re.compile(r"Full output saved to: \S*?([\w-]+\.txt)")


class Lookup(NamedTuple):
    lines: tuple[tuple[str, int], ...]  # (line key, UTF-8 bytes) of lines of MIN_LINE+ characters
    size: int                           # UTF-8 bytes of the whole result


class Outcomes(NamedTuple):
    lint_failures: int = 0
    blocked: int = 0
    findings: int = 0                   # reviewer `VERDICT: FINDINGS`


class Run(NamedTuple):
    run_id: str                         # transcript file stem; the de-dup key across roots
    agent: str
    mode: str                           # "index", "part" or "-" (only plan-writer has a mode)
    plan: str                           # "2026-11-30-v258-shared-context-packs" or UNATTRIBUTED
    task: str                           # task id from a handoff path, else ""
    started: str                        # first timestamp, "" when none
    lookups: tuple[Lookup, ...]         # code lookups only
    doc_reads: int                      # lookups of excluded files
    delivered: frozenset[str]           # line keys received from packs and handoffs
    unparsed: int                       # events agent_cost could not parse
    outcomes: Outcomes


def plan_identity(prompt: str) -> tuple[str, str]:
    """(plan, task id or ""), from a handoff path, else a plan path, else a spec path."""
    handoff = _HANDOFF_RE.search(prompt)
    if handoff:
        return handoff.group(1), handoff.group(2)
    plan = _PLAN_RE.search(prompt)
    if plan:
        return _PART_RE.sub("", plan.group(1)), ""
    spec = _SPEC_RE.search(prompt)
    if spec:
        return spec.group(1).removesuffix("-design"), ""
    return UNATTRIBUTED, ""


def run_mode(agent: str, prompt: str) -> str:
    mode = _MODE_RE.search(prompt) if agent == WRITER else None
    return mode.group(1) if mode else "-"


def _bare_line(line: str) -> str:
    """The line without a Read, `grep -n` or `path:12:` prefix, whitespace trimmed."""
    without = _NUMBER_RE.sub("", line, count=1)
    if without == line:
        without = _PATH_NUMBER_RE.sub("", line, count=1)
    return without.strip()


def line_keys(text: str) -> tuple[tuple[str, int], ...]:
    """(short hash, UTF-8 bytes) of every line of MIN_LINE+ characters, repeats kept."""
    keys = []
    for line in text.splitlines():
        bare = _bare_line(line)
        if len(bare) >= MIN_LINE:
            data = bare.encode("utf-8", "surrogatepass")
            keys.append((hashlib.blake2b(data, digest_size=8).hexdigest(), len(data)))
    return tuple(keys)


def _is_read(name: str, tool_input: Mapping) -> bool:
    """An agent_cost lookup, ignoring heredoc bodies and `cat >` / `cat >>` writes."""
    command = tool_input.get("command")
    if name == "Bash" and isinstance(command, str):
        bare = _CAT_WRITE_RE.sub(" ", _HEREDOC_RE.sub(r"\3", command))
        return agent_cost.is_lookup(name, {"command": bare})
    return agent_cost.is_lookup(name, tool_input)


def _input_text(tool_input: Mapping) -> str:
    return "\n".join(value for value in tool_input.values() if isinstance(value, str))


def is_code_lookup(name: str, tool_input: Mapping) -> bool:
    """A lookup that names no excluded path; one that does is excluded whole."""
    return _is_read(name, tool_input) and not EXCLUDED_RE.search(_input_text(tool_input))


def _result_text(block: Mapping) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    items = content if isinstance(content, list) else []
    return "\n".join(str(i.get("text") or "") for i in items
                     if isinstance(i, Mapping) and i.get("type") == "text")


def _blocks(events: Sequence[agent_cost.Event], kind: str, block_type: str) -> Iterator[Mapping]:
    for event in events:
        for block in event.blocks if event.kind == kind else ():
            if isinstance(block, Mapping) and block.get("type") == block_type:
                yield block


def _calls(events: Sequence[agent_cost.Event]) -> list[tuple[str, Mapping, str]]:
    """(tool name, input, result text) of every call; a call without a result gets ""."""
    results = {b.get("tool_use_id"): _result_text(b) for b in _blocks(events, "user", "tool_result")}
    calls = []
    for block in _blocks(events, "assistant", "tool_use"):
        tool_input = block.get("input")
        tool_input = tool_input if isinstance(tool_input, Mapping) else {}
        calls.append((str(block.get("name", "")), tool_input, results.get(block.get("id"), "")))
    return calls


def _split_calls(calls: Sequence[tuple[str, Mapping, str]]) -> tuple[list[str], list[str], list[str]]:
    """Result texts of (code lookups, document lookups, packs and handoffs).

    A large result of a document lookup is saved to a file the agent reads
    next; that second read is a document lookup too.
    """
    code, docs, delivered = [], [], []
    saved: dict[str, bool] = {}  # saved file name -> it holds a pack or a handoff
    for name, tool_input, text in calls:
        if not _is_read(name, tool_input):
            continue
        named = _input_text(tool_input)
        followed = [is_pack for file, is_pack in saved.items() if file in named]
        if is_code_lookup(name, tool_input) and not followed:
            code.append(text)
            continue
        docs.append(text)
        is_pack = bool(_DELIVERED_RE.search(named)) or any(followed)
        if is_pack:
            delivered.append(text)
        saved.update({file: is_pack for file in _SAVED_RE.findall(text)})
    return code, docs, delivered


def _dispatch_prompt(lines: Sequence[str]) -> str:
    """The first user line's text; agent_cost.Event drops a string prompt."""
    for line in lines:
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("type") == "user":
            message = data.get("message")
            return _result_text(message) if isinstance(message, Mapping) else ""
    return ""


def read_run(run: agent_cost.RunFile) -> Run:
    """One subagent transcript, reduced."""
    with run.path.open(encoding="utf-8", errors="replace") as handle:
        lines = list(handle)
    events = agent_cost.dedup(agent_cost.iter_events(lines))
    prompt = _dispatch_prompt(lines)
    plan, task = plan_identity(prompt)
    code, docs, delivered = _split_calls(_calls(events))
    return Run(
        run_id=run.path.stem, agent=run.agent, mode=run_mode(run.agent, prompt), plan=plan, task=task,
        started=next((e.timestamp for e in events if e.timestamp), ""),
        lookups=tuple(Lookup(line_keys(text), len(text.encode("utf-8", "replace"))) for text in code),
        doc_reads=len(docs),
        delivered=frozenset(key for text in delivered for key, _ in line_keys(text)),
        unparsed=sum(event.kind == "unparsed" for event in events),
        outcomes=count_outcomes(events, run.agent),
    )


class Repeat(NamedTuple):
    bytes: int         # looked-up code, over lines of MIN_LINE+ characters
    repeated: int      # of those, already returned to an earlier run, or delivered to this one
    pack_reread: int   # of those, delivered to this run in a pack or a handoff


def _repeat(run: Run, earlier: set[str]) -> Repeat:
    total = repeated = reread = 0
    for lookup in run.lookups:
        for key, size in lookup.lines:
            in_pack = key in run.delivered
            total += size
            reread += size * in_pack
            repeated += size * (in_pack or key in earlier)
    return Repeat(total, repeated, reread)


def repeats(runs: Sequence[Run]) -> dict[str, Repeat]:
    """run_id -> Repeat. A run without a plan has nothing to compare with: Repeat(0, 0, 0)."""
    seen: dict[str, set[str]] = {}
    found: dict[str, Repeat] = {}
    for run in sorted(runs, key=lambda r: (r.started, r.run_id)):
        if run.plan == UNATTRIBUTED:
            found[run.run_id] = Repeat(0, 0, 0)
            continue
        earlier = seen.setdefault(run.plan, set())
        found[run.run_id] = _repeat(run, earlier)
        earlier.update(key for lookup in run.lookups for key, _ in lookup.lines)
    return found


_LINT_RE = re.compile(r"^PLAN LINT: (PASS|FAIL)\s+\d+ file\(s\), (\d+) problem\(s\)\s*$")
_EXPECTED_PROBLEM = "ledger: no ### Task yet"
_BLOCKED_RE = re.compile(r"^\W*(?:STATUS|VERDICT):\W*BLOCKED\b", re.M)
_FINDINGS_RE = re.compile(r"^\W*VERDICT:\W*FINDINGS(?![\w-])", re.M)


def _lint_failures(text: str) -> int:
    """FAIL verdicts whose problems are more than the parts still to be written."""
    failures, problems = 0, []
    for line in text.splitlines():
        verdict = _LINT_RE.match(line)
        if verdict is None:
            problems += [line.strip()] if line.startswith("  ") else []
            continue
        expected = (verdict.group(2) == "1" and bool(problems)
                    and problems[-1].startswith(_EXPECTED_PROBLEM))
        failures += verdict.group(1) == "FAIL" and not expected
        problems = []
    return failures


def _ran_lint(name: str, tool_input: Mapping) -> bool:
    return name == "Bash" and "plan_lint" in str(tool_input.get("command", ""))


def count_outcomes(events: Sequence[agent_cost.Event], agent: str) -> Outcomes:
    """Lint failures the run saw, and what its final report says."""
    calls = _calls(events)
    turns = [event for event in events if event.kind == "assistant"]
    report = agent_cost._report_text(turns, [(name, tool_input) for name, tool_input, _ in calls])
    return Outcomes(
        lint_failures=sum(_lint_failures(text) for name, tool_input, text in calls
                          if _ran_lint(name, tool_input)),
        blocked=int(bool(_BLOCKED_RE.search(report))),
        findings=int(agent == REVIEWER and bool(_FINDINGS_RE.search(report))),
    )


def fix_round_tasks(runs: Sequence[Run]) -> dict[str, set[str]]:
    """plan -> ids of tasks with at least one `VERDICT: FINDINGS`."""
    tasks: dict[str, set[str]] = {}
    for run in runs:
        if run.task and run.outcomes.findings:
            tasks.setdefault(run.plan, set()).add(run.task)
    return tasks


CACHE_VERSION = 1  # raise it whenever Run or any definition behind it changes


def project_roots(config_root: Path, slug: str) -> list[Path]:
    """projects/<slug> and projects/<slug>--claude-worktrees-*, those that exist."""
    projects = config_root / "projects"
    found = [projects / slug, *sorted(projects.glob(f"{slug}--claude-worktrees-*"))]
    return [path for path in found if path.is_dir()]


def _to_json(run: Run) -> str:
    return json.dumps(run._replace(delivered=sorted(run.delivered))._asdict())


def _from_json(text: str) -> Run:
    data = json.loads(text)
    lookups = tuple(Lookup(tuple((key, size) for key, size in lines), total)
                    for lines, total in data["lookups"])
    return Run(**{**data, "lookups": lookups, "delivered": frozenset(data["delivered"]),
                  "outcomes": Outcomes(*data["outcomes"])})


def _cache_file(cache: Path, run: agent_cost.RunFile, stat: os.stat_result) -> Path:
    parts = (CACHE_VERSION, run.path, run.agent, stat.st_size, stat.st_mtime_ns)
    name = hashlib.blake2b("|".join(map(str, parts)).encode("utf-8"), digest_size=16).hexdigest()
    return cache / f"{name}.json"


def _cached(target: Path) -> Run | None:
    try:
        return _from_json(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _read_cached(run: agent_cost.RunFile, stat: os.stat_result, cache: Path | None) -> Run:
    """read_run, stored on disk the moment it is done; a restart skips it."""
    if cache is None:
        return read_run(run)
    target = _cache_file(cache, run, stat)
    found = _cached(target)
    if found is None:
        found = read_run(run)
        cache.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".tmp")
        partial.write_text(_to_json(found), encoding="utf-8")
        partial.replace(target)
    return found


def _before(stat: os.stat_result, since: date | None) -> bool:
    """Last written before the window opens, so the run cannot have started inside it."""
    return since is not None and datetime.fromtimestamp(stat.st_mtime, timezone.utc).date() < since


def _candidates(config_roots: Iterable[Path], slug: str,
                since: date | None) -> list[tuple[agent_cost.RunFile, os.stat_result]]:
    files = [run for root in config_roots for project in project_roots(root, slug)
             for run in agent_cost.find_runs(project)]
    stated = [(run, run.path.stat()) for run in files]
    return [(run, stat) for run, stat in stated if not _before(stat, since)]


def load_runs(config_roots: Sequence[Path], slug: str, since: date | None, until: date | None,
              cache: Path | None) -> list[Run]:
    """Every run of the window, once per run id, with percent progress on stderr."""
    files = _candidates(config_roots, slug, since)
    found: dict[str, Run] = {}
    shown = -1
    for done, (file, stat) in enumerate(files, start=1):
        if file.path.stem not in found:
            run = _read_cached(file, stat, cache)
            if agent_cost._in_window(run.started, since, until):
                found[run.run_id] = run
        percent = done * 100 // len(files)
        if percent // 5 != shown:
            shown = percent // 5
            print(f"shared_lookups: {percent}% ({done}/{len(files)})", file=sys.stderr, flush=True)
    return list(found.values())


TOTAL = "(all)"


class Row(NamedTuple):
    plan: str                           # TOTAL on a total row
    agent: str
    mode: str
    runs: int
    lookups_per_run: float
    doc_reads_per_run: float
    kb_per_run: float
    repeated_share: float               # of looked-up code of attributed runs
    pack_reread_share: float
    lint_failures: int
    blocked: int
    fix_rounds: int                     # tasks with a fix round; reviewer rows only
    unparsed: int


def _share(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def _row(plan: str, agent: str, mode: str, runs: Sequence[Run], repeat: Mapping[str, Repeat]) -> Row:
    count, found = len(runs), [repeat[run.run_id] for run in runs]
    code = sum(r.bytes for r in found)
    fixed = fix_round_tasks(runs) if agent == REVIEWER else {}
    return Row(
        plan=plan, agent=agent, mode=mode, runs=count,
        lookups_per_run=sum(len(run.lookups) for run in runs) / count,
        doc_reads_per_run=sum(run.doc_reads for run in runs) / count,
        kb_per_run=sum(lookup.size for run in runs for lookup in run.lookups) / 1000 / count,
        repeated_share=_share(sum(r.repeated for r in found), code),
        pack_reread_share=_share(sum(r.pack_reread for r in found), code),
        lint_failures=sum(run.outcomes.lint_failures for run in runs),
        blocked=sum(run.outcomes.blocked for run in runs),
        fix_rounds=sum(len(tasks) for tasks in fixed.values()),
        unparsed=sum(run.unparsed for run in runs),
    )


def _rows(runs: Sequence[Run], repeat: Mapping[str, Repeat]) -> list[Row]:
    """Total rows per agent and mode first, then one row per plan, agent and mode."""
    groups: dict[tuple[str, str, str], list[Run]] = {}
    for run in runs:
        for plan in (TOTAL, run.plan):
            groups.setdefault((plan, run.agent, run.mode), []).append(run)
    ordered = sorted(groups, key=lambda key: (key[0] != TOTAL, key))
    return [_row(*key, groups[key], repeat) for key in ordered]


def table(runs: Sequence[Run]) -> list[Row]:
    return _rows(runs, repeats(runs))


def _blocked(runs: Sequence[Run]) -> int:
    return sum(run.outcomes.blocked for run in runs)


def _writer_measures(writers: Sequence[Run], repeat: Mapping[str, Repeat]) -> list[str]:
    parts = [len(run.lookups) for run in writers if run.mode == "part"]
    code = [repeat[run.run_id] for run in writers]
    plans = len({run.plan for run in writers})
    lint = sum(run.outcomes.lint_failures for run in writers)
    share = _share(sum(r.repeated for r in code), sum(r.bytes for r in code))
    return [
        f"- A. `mode=part` lookups per run: {_share(sum(parts), len(parts)):.1f} ({len(parts)} runs)",
        f"- B. Repeated share, writers: {share:.1%}",
        f"- C. Per plan, writers: {_share(lint, plans):.2f} lint failures,"
        f" {_share(_blocked(writers), plans):.2f} BLOCKED ({plans} plans)",
    ]


def _measures(runs: Sequence[Run], repeat: Mapping[str, Repeat]) -> list[str]:
    """Proof measures A-D, over attributed runs; C and D are per plan that has such runs."""
    known = [run for run in runs if run.plan != UNATTRIBUTED]
    writers = [run for run in known if run.agent == WRITER]
    builders = [run for run in known if run.agent == IMPLEMENTER]
    plans = {run.plan for run in builders}
    fixed = sum(len(tasks) for plan, tasks in fix_round_tasks(known).items() if plan in plans)
    return [
        *_writer_measures(writers, repeat),
        f"- D. Per plan: {_share(fixed, len(plans)):.2f} tasks with a fix round,"
        f" {_share(_blocked(builders), len(plans)):.2f} implementer BLOCKED ({len(plans)} plans)",
    ]


def _cell(name: str, value: object) -> str:
    if name.endswith("_share"):
        return f"{value:.1%}"
    return f"{value:.1f}" if isinstance(value, float) else str(value)


def _render(runs: Sequence[Run], repeat: Mapping[str, Repeat]) -> str:
    lost = sum(run.plan == UNATTRIBUTED for run in runs)
    lines = [f"Runs: {len(runs)}; unattributed: {lost} ({lost / len(runs):.1%}); "
             f"unparsed events: {sum(run.unparsed for run in runs)}", "", *_measures(runs, repeat), "",
             "| " + " | ".join(Row._fields) + " |", "|" + "---|" * len(Row._fields)]
    for row in _rows(runs, repeat):
        lines.append("| " + " | ".join(_cell(n, v) for n, v in zip(Row._fields, row)) + " |")
    return "\n".join(lines) + "\n"


def _default_root() -> Path:
    config = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    return Path(config) if config else Path.home() / ".claude"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Looked-up code that agents on one plan fetch again.")
    parser.add_argument("--root", type=Path, action="append",
                        help="a Claude config root; repeat it to sum several")
    parser.add_argument("--since", type=date.fromisoformat)
    parser.add_argument("--until", type=date.fromisoformat)
    parser.add_argument("--cache", type=Path, default=None)
    parser.add_argument("--plan", action="append", default=[], metavar="BASE",
                        help="show only this plan; repeat it for several")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    roots = args.root or [_default_root()]
    slug = agent_cost.repo_slug(agent_cost._main_checkout())
    missing = [str(root) for root in roots if not project_roots(root, slug)]
    if missing:
        print(f"shared_lookups: no transcripts of this repo under {', '.join(missing)}", file=sys.stderr)
        return 1
    runs = load_runs(roots, slug, args.since, args.until, args.cache)
    if not runs:
        print("shared_lookups: no run in the given dates", file=sys.stderr)
        return 1
    unknown = sorted(set(args.plan) - {run.plan for run in runs})
    if unknown:
        print(f"shared_lookups: no run of plan {', '.join(unknown)} in the given dates", file=sys.stderr)
        return 2
    repeat = repeats(runs)  # over every run, before any filter
    shown = [run for run in runs if not args.plan or run.plan in args.plan]
    sys.stdout.buffer.write(_render(shown, repeat).encode("utf-8"))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
