"""Quiet pytest wrapper (plan v7, Task T4) -- the entry point agents call.

Why this exists: a full-suite run costs an agent hundreds-to-thousands of
context tokens in progress dots and tracebacks, and that cost is paid on every
implementation task. This runs pytest, parks the full output in a gitignored
log, streams progress to *stderr*, and prints a 1-3 line verdict to *stdout*.
Reading a run then costs ~50 tokens.

Profiles (see docs/claude/testing-cost.md for the measurements behind them):

    python scripts/dev/testrun.py fast              # -m "not slow", serial   ~27s
    python scripts/dev/testrun.py full              # -n 4                    ~40s
    python scripts/dev/testrun.py full tests/charts/ tests/admin/  # shard, -n 4
    python scripts/dev/testrun.py suite charts      # one suite from tests/suites.toml, -n 4
    python scripts/dev/testrun.py suites            # list the suites (--matrix: CI JSON)
    python scripts/dev/testrun.py lint              # only the undefined-name gate
    python scripts/dev/testrun.py file tests/x.py   # one path, serial         ~7s
    python scripts/dev/testrun.py lf                # --lf, serial          seconds
    python scripts/dev/testrun.py changed          # only tests reaching your diff
    python scripts/dev/testrun.py changed --dry-run  # print the selection, run nothing
    python scripts/dev/testrun.py changed --audit    # selection, then full: report misses

`fast` runs serial on purpose: measured 27.1s serial vs 27.2s at -n 4, i.e. it
is already at the fixed per-invocation overhead floor and workers only add
startup cost. `full` uses -n 4, not -n auto -- over-subscribing 12 logical
cores measured 60.0s against 40.2s.

`full` with extra positional args runs -n 4 over just those paths instead of
all of `tests/` -- this is what the CI backend-test-* shards use
(.github/workflows/deploy.yml) to split the suite across parallel jobs by
topic. Always pass directories, never a hardcoded file list: a shard is
"every test under these paths", so a new test file in an existing shard
directory is picked up automatically, the same failure mode CLAUDE.md already
warns about (`Flask route coverage` list) for a hand-maintained list that
quietly drifts. `--skip-lint-gate` skips the whole-repo pyflakes undefined-
name gate below -- it's not shard-scoped (it scans everything regardless of
`target`), so only one shard needs to run it.

Exit codes: 0 pass, 1 test failure, 2 could not determine the result.
"""
import argparse
import os
import pathlib
import re
import subprocess
import sys
import time

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
LOG = REPO / ".pytest-last-run.log"

WORKERS = "4"

# scripts/dev is sys.path[0] when this is run directly, but NOT when a test
# loads it via spec_from_file_location. Insert explicitly so both work.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from select_tests import ESCALATE_PREFIXES, Selection, select  # noqa: E402
import suites  # noqa: E402
import swing_db  # noqa: E402

# 127.0.0.1, not localhost: docker publishes the port on IPv4 only, and on Windows
# "localhost" tries IPv6 first and stalls ~5s per connection before falling back.
# Kept aligned with tests/db/conftest.py by tests/dev/test_testrun_db_preflight.py.
# Scripts must not import test modules just to discover this value.
# The URL comes from swing_db.local_url(): `.env`'s credentials against the one
# swing-db container (TEST_DATABASE_URL still wins). Never print it.
TEST_DB_URL_DEFAULT = swing_db.FALLBACK_URL

# Neutralise pytest.ini's `addopts = -q`: under -q, pytest 9.1.1 prints no
# summary counts line at all, and a parser that sees no counts must never
# conclude "passed". -v gives per-test node IDs, which is what the progress
# tracker keys off; it is verbose on purpose because it lands in the log,
# not in anyone's context.
BASE = ["-o", "addopts=", "-v", "--tb=short", "-rfE", "-p", "no:cacheprovider"]

# Matches the node id in both serial (`tests/x.py::test_y PASSED [ 5%]`) and
# xdist (`[gw2] [ 5%] PASSED tests/x.py::test_y`) verbose output.
NODE_RE = re.compile(r"(tests[/\\][\w./\\-]+\.py)::")
OUTCOME_RE = re.compile(r"\b(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b")
FAILED_RE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+)")
COUNT_RE = re.compile(r"(\d+) (passed|failed|skipped|xfailed|xpassed|error|errors|deselected)")


def _git_listing(*args: str) -> list[str] | None:
    """NUL-separated (-z) git listing, or None if git can't answer.

    -z because core.quotePath would otherwise wrap non-ASCII names in
    quotes, and a quoted name matches no prefix and no file.
    """
    try:
        out = subprocess.run(["git", *args, "-z"], cwd=REPO,
                             capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    text = out.stdout.decode("utf-8", errors="surrogateescape")
    return [item.replace("\\", "/") for item in text.split("\0") if item]


def changed_paths() -> list[str] | None:
    """Working-tree + staged paths vs HEAD, plus untracked. None if git can't
    answer.

    --no-renames: with rename detection a staged `git mv` lists only the new
    path, so the old one would escape REGISTRY_PREFIXES widening and its
    importers would never be selected. Both sides must be listed.
    """
    diff = _git_listing("diff", "--name-only", "--no-renames", "HEAD")
    untracked = _git_listing("ls-files", "--others", "--exclude-standard")
    if diff is None or untracked is None:
        return None
    return diff + untracked


def should_escalate() -> tuple[bool, str]:
    paths = changed_paths()
    if paths is None:
        # Fail safe, not fast: if we cannot tell what changed, run everything.
        return True, "git unavailable"
    hits = [p for p in paths if p.startswith(ESCALATE_PREFIXES)]
    if hits:
        return True, f"{hits[0]}{'' if len(hits) == 1 else f' (+{len(hits) - 1} more)'} touched"
    return False, ""


def undefined_names(paths: list[str] | None = None) -> list[str]:
    """pyflakes 'undefined name' findings over tracked Python.

    Undefined names only -- not unused imports. This is the class that took
    production down twice (the missing _send_alerts import, the missing
    _MANUAL_CLOSE_QUEUE reference): a NameError that py_compile cannot see,
    that no test covered, and that ran for five days behind a broad
    try/except. Everything else pyflakes reports is style, and gating style
    here would mean either a cleanup first or a blanket suppression.
    """
    if paths is None:
        try:
            listed = subprocess.run(
                ["git", "ls-files", "--", "*.py"], cwd=REPO,
                capture_output=True, text=True, timeout=15,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(
                "git ls-files failed; undefined-name gate unavailable"
            ) from exc
        if listed.returncode != 0:
            raise RuntimeError("git ls-files failed; undefined-name gate unavailable")
        paths = listed.stdout.splitlines()

    if not paths:
        return []

    found: list[str] = []
    for chunk in _argv_chunks(paths):
        found.extend(_pyflakes_undefined(chunk))
    return found


# Windows rejects a command line past ~32767 characters; the tracked .py list
# crossed it, so pyflakes runs over chunks well under that.
_ARGV_BUDGET = 24000


def _argv_chunks(paths: list[str]) -> list[list[str]]:
    chunks: list[list[str]] = [[]]
    size = 0
    for path in paths:
        if chunks[-1] and size + len(path) + 1 > _ARGV_BUDGET:
            chunks.append([])
            size = 0
        chunks[-1].append(path)
        size += len(path) + 1
    return chunks


def _pyflakes_undefined(paths: list[str]) -> list[str]:
    try:
        result = subprocess.run(
            # 180s, not 60: pyflakes over the whole tree measured ~52s on an
            # idle machine, so under the full suite's -n 4 load it overran 60s
            # and failed the gate with no finding at all (2026-09-11).
            [sys.executable, "-m", "pyflakes", *paths], cwd=REPO,
            capture_output=True, text=True, timeout=180,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(
            "pyflakes failed to run; undefined-name gate unavailable"
        ) from exc

    # pyflakes writes ordinary findings (undefined names, unused imports) to
    # stdout, and reserves stderr for problems that mean it could NOT check
    # a file at all -- a syntax error, an unreadable file, or (if pyflakes
    # itself is missing/broken) Python's own "No module named pyflakes".
    # Filtering stdout for "undefined name" alone would silently pass in
    # every one of those cases (each still exits 1, same as an ordinary
    # unused-import finding -- returncode alone cannot tell them apart in a
    # repo that always has some unused-import debt). A non-empty stderr is
    # the one reliable signal something went wrong.
    if result.stderr:
        raise RuntimeError(
            "pyflakes could not check every file; undefined-name gate "
            f"unavailable: {result.stderr.splitlines()[0]}"
        )
    return [line for line in result.stdout.splitlines() if "undefined name" in line]


def suite_paths(target: list[str] | None) -> list[str]:
    """`suite <name>` -> the pytest paths for that suite (exits on a bad name)."""
    if not target or len(target) != 1:
        sys.exit("testrun.py suite <name>: exactly one suite name; "
                 f"known: {', '.join(suites.names())}")
    try:
        return suites.paths_for(target[0])
    except KeyError as exc:
        sys.exit(str(exc.args[0]))


def build_args(profile: str, target: list[str] | None,
               targets: list[str] | None = None) -> list[str]:
    if profile == "fast":
        return BASE + ["-m", "not slow", "tests/"]
    if profile == "full":
        return BASE + ["-n", WORKERS, "--dist", "worksteal", *(target or ["tests/"])]
    if profile == "suite":
        return BASE + ["-n", WORKERS, "--dist", "worksteal", *suite_paths(target)]
    if profile == "lf":
        return BASE + ["--lf", "tests/"]
    if profile == "changed":
        if not targets:
            sys.exit("testrun.py changed: no targets resolved")
        # Serial on purpose: below FULL_THRESHOLD the set is small and xdist's
        # worker startup dominates, the same reason `fast` runs serial.
        return BASE + list(targets)
    if profile == "file":
        if not target:
            sys.exit("testrun.py file <path>: missing path")
        return BASE + target
    sys.exit(f"unknown profile: {profile}")


def db_preflight() -> str | None:
    """Return setup guidance when the optional local test database is offline."""
    import socket
    import urllib.parse

    url = swing_db.local_url()
    parsed = urllib.parse.urlparse(url)
    host, port = parsed.hostname or "localhost", parsed.port or 5432
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return None
    except OSError as exc:
        return (
            f"WARNING: test database unreachable at {host}:{port} ({exc}).\n"
            "  Database tests will SKIP, not fail. Start it with:\n"
            "    docker start swing-db   (the one local database; never `make up`)"
        )


def run(pytest_args: list[str]) -> tuple[dict[str, int], list[str], float, int]:
    """Stream pytest, log everything, emit per-file progress on stderr."""
    cmd = [sys.executable, "-m", "pytest", *pytest_args]
    started = time.time()
    counts: dict[str, int] = {}
    failed: list[str] = []
    seen: set[str] = set()

    # Collection plus xdist worker startup is ~30s of silence before the first
    # test result. Announce immediately so a watcher can tell "starting up"
    # from "hung" -- CLAUDE.md's rule is that a long run must never give zero
    # signal.
    print(f"  running: {' '.join(pytest_args)}", file=sys.stderr, flush=True)
    print("  collecting (no per-file output until the first test finishes)...",
          file=sys.stderr, flush=True)

    with LOG.open("w", encoding="utf-8", errors="replace") as log:
        log.write(f"$ {' '.join(cmd)}\n\n")
        proc = subprocess.Popen(
            cmd, cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
        for line in proc.stdout:
            log.write(line)

            node = NODE_RE.search(line)
            if node and OUTCOME_RE.search(line):
                path = node.group(1).replace("\\", "/")
                if path not in seen:
                    seen.add(path)
                    # stderr, so progress never pollutes the read path
                    print(f"  [{len(seen):3d}] {path}", file=sys.stderr, flush=True)

            hit = FAILED_RE.match(line)
            if hit and hit.group(1) not in failed:
                failed.append(hit.group(1))

            if " in " in line and ("passed" in line or "failed" in line or "error" in line):
                found = COUNT_RE.findall(line)
                if found:
                    counts = {k: int(n) for n, k in found}

        rc = proc.wait()
    return counts, failed, time.time() - started, rc


def resolve_changed(args) -> Selection | None:
    """Print the selection; return it, or None meaning 'run the full profile'.

    --dry-run exits here rather than returning, so a wrong selection is
    visible rather than inferred from a suspiciously fast green run.
    """
    selection = select(changed_paths(), REPO)
    print(f"SELECTION: {selection.reason}")
    if selection.full:
        if args.dry_run:
            sys.exit(0)
        return None
    for path in selection.targets:
        print(f"  {path}")
    if args.dry_run:
        sys.exit(0)
    return selection


def audit_misses(selected: list[str], full_failed: list[str]) -> list[str]:
    """Failing node ids that the selection would NOT have run.

    This set is the only interesting output of an audit: a regression the
    inner loop would have hidden. Directory targets end in '/', so a prefix
    match is the right test for both shapes.
    """
    return [
        node for node in full_failed
        if not any(node.split("::")[0].startswith(t) for t in selected)
    ]


def run_audit(targets: list[str]) -> int:
    """Run the full suite and compare its failures with the selection.

    Returns 1 on a miss, 2 when the full run itself did not complete (no
    parseable counts, or pytest exit code outside 0/1), else 0. An empty selection is audited too: every
    failure is then a miss, which is exactly the claim 'nothing needs running'
    being checked. One clean run is weak evidence, not proof -- hence
    'covered every failure', never 'the selection is safe'.
    """
    print("AUDIT: running the full suite to check the selection...")
    counts, full_failed, full_elapsed, rc = run(build_args("full", None))
    if not counts or rc not in (0, 1):
        # INTERNALERROR, interrupt, collection crash: the full run did not
        # finish, so its (empty) failure list proves nothing either way.
        print(f"AUDIT: UNKNOWN  full run did not complete "
              f"(pytest exit code {rc}); full output: {LOG}")
        return 2
    misses = audit_misses(targets, full_failed)
    if not misses:
        print(f"AUDIT: OK  selection covered every failure  (full: {full_elapsed:.1f}s)")
        return 0
    print(f"AUDIT: MISS  {len(misses)} failure(s) the selection would not have run:")
    for node in misses[:10]:
        print(f"  {node}")
    return 1


def audit_leg(targets: list[str] | None, code: int) -> int:
    """Audit after a `changed` run; a miss turns a green exit code into 1."""
    if targets is None:
        # Widened: that run WAS the full suite, so there is nothing to compare.
        print("AUDIT: SKIPPED  selection widened to the full suite; nothing to compare")
        return code
    return code or run_audit(targets)


def build_parser() -> argparse.ArgumentParser:
    """Split out from main() so tests/dev/test_testrun_ci_invocations.py can
    feed it every `testrun.py` command line deploy.yml actually runs --
    argparse's positional/optional interleaving is stricter than it looks
    (a `--flag` sandwiched between `profile` and a `nargs='*'` target is
    silently NOT the same as one after the target list; CI shipped broken
    2026-09-23 on exactly that), so the only reliable check is parsing the
    real strings, not hand-picked ones.
    """
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("profile", choices=["fast", "full", "file", "lf", "changed", "suite", "suites", "lint"])
    ap.add_argument("target", nargs="*",
                    help="`file`: one or more paths. `full`: shard to these "
                         "paths instead of all of tests/. `suite`: the suite name. "
                         "Ignored otherwise.")
    ap.add_argument("--matrix", action="store_true",
                    help="`suites`: print the GitHub Actions `matrix=` output line")
    ap.add_argument("--no-escalate", action="store_true",
                    help="keep `fast` narrow even if chart/template files changed")
    ap.add_argument("--skip-lint-gate", action="store_true",
                    help="skip the whole-repo pyflakes undefined-name gate "
                         "(for a `full` shard where another shard already runs it)")
    ap.add_argument("--dry-run", action="store_true",
                    help="`changed`: print the selection and exit without running")
    ap.add_argument("--audit", action="store_true",
                    help="`changed`: run the selection, then the full suite, "
                         "and report any failure the selection would have missed")
    ap.add_argument("--junitxml", metavar="PATH",
                    help="write pytest's JUnit XML report here (CI's DB skip guard reads it)")
    return ap


def lint_gate() -> int | None:
    """Undefined-name gate for `full`. Returns an exit code on failure, else None."""
    try:
        findings = undefined_names()
    except RuntimeError as exc:
        print(f"VERDICT: FAIL  {exc}")
        return 1
    if findings:
        print(f"VERDICT: FAIL  {len(findings)} undefined name(s) -- this is the class that caused two production outages")
        for finding in findings[:10]:
            print(f"  {finding}")
        return 1
    return None


def report(counts: dict[str, int], failed: list[str], elapsed: float, rc: int,
           targets: list[str] | None) -> int:
    """Print the verdict and return the exit code."""
    # No parseable counts means we do not know what happened. Never optimistic.
    if not counts:
        print(f"VERDICT: UNKNOWN (could not parse pytest output)  in {elapsed:.1f}s")
        print(f"  pytest exit code {rc}; full output: {LOG}")
        return 2

    order = ["passed", "failed", "error", "errors", "skipped", "xfailed", "xpassed", "deselected"]
    summary = ", ".join(f"{counts[k]} {k}" for k in order if counts.get(k))
    bad = counts.get("failed", 0) + counts.get("error", 0) + counts.get("errors", 0)

    if bad == 0 and rc == 0:
        suffix = f"  ({len(targets)} target(s) selected)" if targets else ""
        print(f"VERDICT: PASS  {summary}  in {elapsed:.1f}s{suffix}")
        return 0

    print(f"VERDICT: FAIL  {summary}  in {elapsed:.1f}s")
    for node in failed[:10]:
        print(f"  {node}")
    if len(failed) > 10:
        print(f"  ... and {len(failed) - 10} more")
    print(f"  full output: {LOG}")
    return 1


def run_no_pytest_profile(profile: str, matrix: bool) -> int:
    """`suites` (list them) and `lint` (the undefined-name gate alone)."""
    if profile == "lint":
        return lint_gate() or 0
    print(suites.github_matrix() if matrix else "\n".join(suites.names()))
    return 0


def main() -> int:
    args = build_parser().parse_args()
    if args.profile in ("suites", "lint"):
        return run_no_pytest_profile(args.profile, args.matrix)
    return run_pytest_profile(args)


def _pytest_args(profile: str, args, targets: list[str] | None) -> list[str]:
    pytest_args = build_args(profile, args.target, targets)
    if args.junitxml:
        pytest_args.append(f"--junitxml={args.junitxml}")
    return pytest_args


def run_pytest_profile(args) -> int:
    profile = args.profile
    targets: list[str] | None = None

    if profile == "changed":
        selection = resolve_changed(args)
        if selection is None:
            profile = "full"
        elif not selection.targets:
            # inert change: nothing to run, and that is a pass -- unless audited
            return run_audit([]) if args.audit else 0
        else:
            targets = selection.targets

    if profile == "fast" and not args.no_escalate:
        escalate, why = should_escalate()
        if escalate:
            print(f"NOTE: {why} -> escalating to full tier")
            profile = "full"

    if profile == "full" and not args.skip_lint_gate:
        failure = lint_gate()
        if failure is not None:
            return failure

    warning = db_preflight()
    if warning:
        print(warning, file=sys.stderr, flush=True)

    counts, failed, elapsed, rc = run(_pytest_args(profile, args, targets))
    code = report(counts, failed, elapsed, rc, targets)
    if args.profile == "changed" and args.audit:
        return audit_leg(targets, code)
    return code


if __name__ == "__main__":
    sys.exit(main())
