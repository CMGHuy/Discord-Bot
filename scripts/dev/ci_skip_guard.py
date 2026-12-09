"""Fail a CI suite whose database tests silently skipped (v260 B6).

A CI run where every DB test skipped for "test database unreachable" used to
report green. This reads pytest's JUnit XML and returns 1 when more than 5 %
of the suite's tests skipped for that reason. It prints counts only, never the
database URL the skip message carries.
"""
import argparse
import sys
from xml.etree import ElementTree

DB_SKIP_MARKER = "test database unreachable"
THRESHOLD = 0.05


def _is_db_skip(testcase) -> bool:
    return any(DB_SKIP_MARKER in (el.get("message") or "") + (el.text or "")
               for el in testcase.findall("skipped"))


def db_skip_counts(junit_path: str) -> tuple[int, int]:
    """(database skips, total tests) of one JUnit report."""
    root = ElementTree.parse(junit_path).getroot()
    cases = list(root.iter("testcase"))
    return sum(1 for case in cases if _is_db_skip(case)), len(cases)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("junit")
    ap.add_argument("--suite", default="?")
    args = ap.parse_args(argv)
    try:
        skips, total = db_skip_counts(args.junit)
    except (OSError, ElementTree.ParseError):
        print(f"ci_skip_guard: suite={args.suite} no readable JUnit report", file=sys.stderr)
        return 2
    pct = 100.0 * skips / total if total else 0.0
    print(f"ci_skip_guard: suite={args.suite} db_skips={skips} total={total} "
          f"({pct:.1f}%) threshold 5%")
    if total and skips / total > THRESHOLD:
        print("TEST_DATABASE_URL is not reaching the db-test service", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
