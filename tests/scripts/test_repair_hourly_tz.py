"""v260 B1: scripts/ops/repair_hourly_tz.py rewrites non-UTC intraday CSVs."""
import importlib.util
import pathlib
import sys

import pandas as pd

REPO = pathlib.Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "repair_hourly_tz", REPO / "scripts" / "ops" / "repair_hourly_tz.py")
repair_tz = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(repair_tz)

HEADER = "Datetime,Open,High,Low,Close,Volume\n"


def _ny(day: str) -> pd.DatetimeIndex:
    return pd.date_range(f"{day} 09:30", periods=7, freq="h", tz="America/New_York")


def _write(base: pathlib.Path, rel: str, stamps) -> pathlib.Path:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = "".join(f"{s},1,1,1,1,{i}\n" for i, s in enumerate(stamps))
    path.write_text(HEADER + rows, encoding="utf-8")
    return path


def _iso(index) -> list[str]:
    return [ts.isoformat(sep=" ") for ts in index]


MIXED = _iso(_ny("2026-10-30").append(_ny("2026-11-02")))


def _tree(base: pathlib.Path) -> None:
    _write(base, "hourly/MIX.csv", MIXED)
    _write(base, "hourly/NY.csv", _iso(_ny("2026-11-02")))                      # one -05:00 offset
    _write(base, "5min/M5.csv", MIXED)
    _write(base, "hourly/UTC.csv", _iso(_ny("2026-11-02").tz_convert("UTC")))
    _write(base, "hourly/NAIVE.csv", ["2026-11-02 14:30:00", "2026-11-02 15:30:00"])
    _write(base, "daily/D.csv", ["2026-10-30 00:00:00-04:00", "2026-11-02 00:00:00-05:00"])
    _write(base, "_quarantine/hourly/Q.csv", MIXED)
    _write(base, "hourly/OLD.csv.bak", MIXED)


def _bytes(base: pathlib.Path) -> dict:
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()}


def _rel(base, paths) -> set:
    return {pathlib.Path(p).relative_to(base).as_posix() for p in paths}


def test_find_lists_exactly_the_mixed_and_offset_files(tmp_path):
    _tree(tmp_path)
    assert _rel(tmp_path, repair_tz.find_non_utc(str(tmp_path))) == {
        "hourly/MIX.csv", "hourly/NY.csv", "5min/M5.csv"}


def test_an_unreadable_file_is_skipped_not_fatal(tmp_path):
    _tree(tmp_path)
    (tmp_path / "hourly" / "EMPTY.csv").write_text("", encoding="utf-8")
    skipped: list[str] = []
    found = repair_tz.find_non_utc(str(tmp_path), skipped)
    assert _rel(tmp_path, skipped) == {"hourly/EMPTY.csv"}
    assert "hourly/EMPTY.csv" not in _rel(tmp_path, found)


def test_dry_run_is_the_default_changes_nothing_and_prints_counts_only(tmp_path, capsys):
    _tree(tmp_path)
    before = _bytes(tmp_path)
    assert repair_tz.main(["--base-dir", str(tmp_path)]) == 0
    assert repair_tz.main(["--dry-run", "--base-dir", str(tmp_path)]) == 0
    assert _bytes(tmp_path) == before
    out = capsys.readouterr().out
    assert "3" in out and "hourly=2" in out and "5min=1" in out
    assert "MIX" not in out and "NY.csv" not in out and str(tmp_path) not in out


def test_apply_rewrites_to_utc_and_keeps_a_bak(tmp_path):
    _tree(tmp_path)
    before = _bytes(tmp_path)
    assert repair_tz.main(["--apply", "--base-dir", str(tmp_path)]) == 0
    after = _bytes(tmp_path)
    assert repair_tz.find_non_utc(str(tmp_path)) == []
    for rel in ("hourly/MIX.csv", "hourly/NY.csv", "5min/M5.csv"):
        assert after[rel + ".bak"] == before[rel]
    for rel in ("hourly/UTC.csv", "hourly/NAIVE.csv", "daily/D.csv", "_quarantine/hourly/Q.csv"):
        assert after[rel] == before[rel]
    fixed = pd.read_csv(tmp_path / "hourly" / "MIX.csv", index_col=0, parse_dates=True)
    assert str(fixed.index.tz) == "UTC" and len(fixed) == 14
    assert fixed.index[0] == pd.Timestamp("2026-10-30 13:30", tz="UTC")
    assert fixed.index[7] == pd.Timestamp("2026-11-02 14:30", tz="UTC")


def test_repair_keeps_one_row_per_instant(tmp_path):
    same_instant = ["2026-11-02 09:30:00-05:00", "2026-11-02 14:30:00+00:00", "2026-11-02 10:30:00-05:00"]
    path = _write(tmp_path, "hourly/DUP.csv", same_instant)
    repair_tz.repair(str(path))
    fixed = pd.read_csv(path, index_col=0, parse_dates=True)
    assert list(fixed.index.strftime("%H:%M")) == ["14:30", "15:30"]


def test_a_second_apply_is_a_no_op(tmp_path, capsys):
    _tree(tmp_path)
    repair_tz.main(["--apply", "--base-dir", str(tmp_path)])
    first = _bytes(tmp_path)
    capsys.readouterr()
    repair_tz.main(["--apply", "--base-dir", str(tmp_path)])
    assert _bytes(tmp_path) == first
    assert "repaired 0" in capsys.readouterr().out


def test_purge_bak_deletes_only_bak_files_in_intraday_folders(tmp_path, capsys):
    _tree(tmp_path)
    repair_tz.main(["--apply", "--base-dir", str(tmp_path)])
    _write(tmp_path, "daily/D.csv.bak", ["2026-11-02"])
    assert repair_tz.purge_bak(str(tmp_path)) == 4              # three new + OLD.csv.bak
    left = _bytes(tmp_path)
    assert not [r for r in left if r.endswith(".bak") and not r.startswith("daily/")]
    assert "daily/D.csv.bak" in left
    assert {"hourly/MIX.csv", "hourly/NY.csv", "5min/M5.csv"} <= set(left)


def test_purge_bak_cli_prints_the_count(tmp_path, capsys):
    _tree(tmp_path)
    assert repair_tz.main(["--purge-bak", "--base-dir", str(tmp_path)]) == 0
    assert "deleted 1" in capsys.readouterr().out


def test_bak_files_are_not_tickers_to_the_coverage_scan(tmp_path):
    sys.path.insert(0, str(REPO / "scripts" / "ops"))
    import intraday_archive_coverage as cov

    _write(tmp_path, "5min/AAPL.csv", _iso(_ny("2026-11-02").tz_convert("UTC")))
    _write(tmp_path, "5min/AAPL.csv.bak", MIXED)
    assert cov._symbols(str(tmp_path), "5min") == ["AAPL"]
