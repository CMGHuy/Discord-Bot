"""Instrument v2 statistics (v136 spec §4).

The week-clustered bootstrap: trades are grouped by the ISO week of their
entry date across every ticker and whole weeks are resampled. Trades on one
symbol share a price path (why v1 clusters by ticker), but trades on
different symbols in one week share the market's move, which the ticker
bootstrap counts as independent. The week is the unit that prices both.

numpy only: scipy is NOT in requirements.txt. This module imports nothing
from ``acceptance``, so ``acceptance.cluster_bootstrap`` can import it lazily
for ``cluster="week"`` without an import cycle.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Callable

import numpy as np

#: Pre-registered (spec §4): 10,000 replicates, seeded.
WEEK_BOOTSTRAP_RESAMPLES = 10_000
WEEK_BOOTSTRAP_SEED = 42


def iso_week_key(entry_date) -> str:
    """``"YYYY-Www"`` for an entry date (str, ``str(Timestamp)`` or date).

    A trade with no entry date cannot be placed in a week; refusing is the
    only honest answer, since a catch-all week would invent a cluster."""
    if entry_date is None or not str(entry_date).strip():
        raise ValueError("trade has no entry_date; it cannot be assigned an "
                         "ISO-week cluster")
    year, week, _ = date.fromisoformat(str(entry_date)[:10]).isocalendar()
    return f"{year}-W{week:02d}"


def group_by_week(trades) -> dict:
    """Trades keyed by ISO week of entry, pooled across every ticker."""
    out = defaultdict(list)
    for trade in trades:
        out[iso_week_key(getattr(trade, "entry_date", None))].append(trade)
    return out


def _draw(b_by, c_by, weeks, row):
    """Both arms' populations for one resample row of week indices."""
    b_draw, c_draw = [], []
    for j in row:
        b_draw.extend(b_by.get(weeks[j], ()))
        c_draw.extend(c_by.get(weeks[j], ()))
    return b_draw, c_draw


def week_cluster_bootstrap(baseline, component, statistic, *,
                           n_resamples: int = WEEK_BOOTSTRAP_RESAMPLES,
                           seed: int = WEEK_BOOTSTRAP_SEED) -> np.ndarray:
    """Resample WEEKS with replacement, recomputing ``statistic`` per draw.

    Same contract as ``acceptance.cluster_bootstrap``: both arms are
    resampled with the SAME week draw, so pairing survives; a draw where the
    statistic is undefined is dropped, never zero-filled."""
    b_by, c_by = group_by_week(baseline), group_by_week(component)
    weeks = sorted(set(b_by) | set(c_by))
    if not weeks:
        return np.array([])
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(weeks), size=(n_resamples, len(weeks)))
    out = []
    for row in picks:
        value = statistic(*_draw(b_by, c_by, weeks, row))
        if value is not None:
            out.append(value)
    return np.asarray(out, dtype=float)


def week_sums(items, columns: Callable[[Any], tuple[float, ...]]) -> np.ndarray:
    """Per-ISO-week column sums of ``items`` (grouped as ``group_by_week`` does):
    one row per week in sorted week order, one column per value ``columns``
    returns for an item. ``(0, 0)`` when there are no items."""
    by_week = group_by_week(items)
    weeks = sorted(by_week)
    if not weeks:
        return np.empty((0, 0))
    rows = [[sum(values) for values in zip(*(columns(item) for item in by_week[week]))]
            for week in weeks]
    return np.asarray(rows, dtype=float)


def week_cluster_bootstrap_sums(week_sums: np.ndarray,
                                statistic: Callable[[np.ndarray], np.ndarray], *,
                                n_resamples: int = WEEK_BOOTSTRAP_RESAMPLES,
                                seed: int = WEEK_BOOTSTRAP_SEED) -> np.ndarray:
    """v250: ``week_cluster_bootstrap``'s pick matrix (same seed, same weeks), vectorised
    for statistics of per-week sums. ``statistic`` maps the ``(n_resamples, k)`` totals
    ``counts @ week_sums`` to ``(n_resamples,)``; a NaN draw is dropped, never zero-filled.
    The old function is never edited (tests/backtesting/test_week_bootstrap_pin.py)."""
    sums = np.asarray(week_sums, dtype=float)
    n_weeks = sums.shape[0] if sums.ndim == 2 else 0
    if n_weeks == 0:
        return np.array([])
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, n_weeks, size=(n_resamples, n_weeks))
    flat = (np.arange(n_resamples)[:, None] * n_weeks + picks).ravel()
    counts = np.bincount(flat, minlength=n_resamples * n_weeks).reshape(n_resamples, n_weeks)
    with np.errstate(divide="ignore", invalid="ignore"):
        values = np.asarray(statistic(counts @ sums), dtype=float)
    return values[~np.isnan(values)]


def _checked_p(value) -> float:
    p = float(value)
    if not 0.0 <= p <= 1.0:   # also refuses NaN: every comparison is False
        raise ValueError(f"p-value must lie in [0, 1], got {value!r}")
    return p


def bh_qvalues(pvalues) -> list:
    """Benjamini-Hochberg step-up q-values, aligned with the input.

    ``q_(k) = min over j >= k of (m * p_(j) / j)``, capped at 1. ``None``
    (a pre-registration with no recorded p) passes through as ``None`` and
    does not count toward ``m``. Reported, never gating (v136 §4)."""
    values = list(pvalues)
    present = sorted(((i, _checked_p(p)) for i, p in enumerate(values)
                      if p is not None), key=lambda item: item[1])
    out = [None] * len(values)
    m = len(present)
    running = 1.0
    for rank in range(m, 0, -1):
        index, p = present[rank - 1]
        running = min(running, p * m / rank)
        out[index] = running
    return out


# --------------------------------------------------------------------------
# Pre-registration ledger (v136 §4). A git-tracked record, not a runtime
# store: no Postgres, no Alembic. One row per pre-registration.
# --------------------------------------------------------------------------

LEDGER_PATH = (Path(__file__).resolve().parents[4] / "docs" / "superpowers"
               / "results" / "preregistration-ledger.jsonl")
LEDGER_FIELDS = ("id", "date", "hypothesis", "instrument", "n", "exp_r", "p",
                 "verdict", "record")
#: v140 appends the idea screen's three verdicts and its instrument; v173
#: appends the override-fidelity outcomes. WAITING is never written: a
#: verdict that is not yet evaluable has no row. Existing rows are untouched
#: (a ledger row is never edited). v190 appends DESCRIPTION: a recorded
#: description of an instrument change (the v3 re-baseline); it decides
#: nothing, so it carries `p: null` and stays out of the BH family.
#: v214 appends SCREEN-AVOID-PASS: an avoid-mode screen pass (six clauses
#: against the null and a control arm), which licenses a veto spec only; its
#: p (share of resamples >= 0) is in the same BH family.
#: v238 appends the replication ladder's three verdicts (instrument
#: ladder-v1): a rung holds when the week-clustered lower 95% bound of its net
#: mean R is above zero with N >= 300. LADDER-UNAVAILABLE is a refusal before
#: any outcome is read and is never written. Their p is in the same BH family.
VERDICTS = ("PASS", "FAIL", "NO-LIFT", "UNMEASURABLE", "WITHDRAWN", "OPEN",
            "SCREEN-PASS", "SCREEN-FAIL", "SCREEN-UNDERPOWERED",
            "COST", "SAVED", "INCONCLUSIVE", "DESCRIPTION", "SCREEN-AVOID-PASS",
            "LADDER-HOLD", "LADDER-FAIL", "LADDER-UNDERPOWERED")
INSTRUMENTS = ("v1", "v2", "screen-v1", "v3", "screen-v2", "ladder-v1")
DESCRIPTION = "DESCRIPTION"
#: v162 adds one OPTIONAL field: the bars a verdict was measured on. Rows
#: written before v162 have none and mean yfinance (ledger_data_source); they
#: are never rewritten (schema-evolution.md: an added field, no upcasting
#: beyond that one default).
OPTIONAL_LEDGER_FIELDS = ("data_source",)
LEDGER_DATA_SOURCES = ("alpaca", "yfinance")


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _iso_date(value) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _count(value) -> bool:
    return value is None or (type(value) is int and value >= 0)


def _real(value) -> bool:
    return value is None or (type(value) in (int, float) and math.isfinite(value))


def _probability(value) -> bool:
    return value is None or (_real(value) and 0.0 <= value <= 1.0)


_FIELD_CHECKS = {
    "id": _text, "date": _iso_date, "hypothesis": _text,
    "instrument": INSTRUMENTS.__contains__, "n": _count, "exp_r": _real,
    "p": _probability, "verdict": VERDICTS.__contains__, "record": _text,
    "data_source": LEDGER_DATA_SOURCES.__contains__,
}


def _row_rule_errors(row: dict) -> list[str]:
    """Cross-field rules one field check cannot see. A DESCRIPTION row decides
    nothing, so it may not carry a p-value (exp_r may be null, as anywhere)."""
    if row["verdict"] == DESCRIPTION and row["p"] is not None:
        return ["a DESCRIPTION row decides nothing: p must be null"]
    return []


def validate_ledger_row(row) -> None:
    """Raise ValueError unless ``row`` has exactly LEDGER_FIELDS plus any of
    OPTIONAL_LEDGER_FIELDS, each valid."""
    if not isinstance(row, dict):
        raise ValueError("a ledger row must be a JSON object")
    missing = sorted(set(LEDGER_FIELDS) - set(row))
    extra = sorted(set(row) - set(LEDGER_FIELDS) - set(OPTIONAL_LEDGER_FIELDS))
    if missing or extra:
        raise ValueError(f"ledger row {row.get('id')!r}: missing {missing}, "
                         f"extra {extra}")
    present = [name for name in (*LEDGER_FIELDS, *OPTIONAL_LEDGER_FIELDS) if name in row]
    bad = [name for name in present if not _FIELD_CHECKS[name](row[name])]
    if bad:
        raise ValueError(f"ledger row {row.get('id')!r}: invalid field(s) {bad}")
    rules = _row_rule_errors(row)
    if rules:
        raise ValueError(f"ledger row {row.get('id')!r}: {'; '.join(rules)}")


def ledger_data_source(row: dict) -> str:
    """The bars a ledger row was measured on; a row from before v162 means yfinance."""
    return row.get("data_source") or "yfinance"


def _parse_line(text: str, lineno: int, seen: set) -> dict:
    try:
        row = json.loads(text)
        validate_ledger_row(row)
    except ValueError as exc:   # json.JSONDecodeError is a ValueError
        raise ValueError(f"ledger line {lineno}: {exc}") from exc
    if row["id"] in seen:
        raise ValueError(f"ledger line {lineno}: duplicate id {row['id']!r}")
    seen.add(row["id"])
    return row


def load_ledger(path=LEDGER_PATH) -> list:
    """Every row, validated, in file order. An absent file is an empty ledger."""
    path = Path(path)
    if not path.exists():
        return []
    seen: set = set()
    lines = path.read_text(encoding="utf-8").split("\n")
    return [_parse_line(line, n, seen) for n, line in enumerate(lines, start=1)
            if line.strip()]


def append_ledger_row(row: dict, path=LEDGER_PATH) -> list:
    """Validate, refuse a duplicate id, append one LF line. Returns every row.

    A row is never edited in place: a re-measurement is a new
    pre-registration with a new id."""
    validate_ledger_row(row)
    path = Path(path)
    rows = load_ledger(path)
    if any(existing["id"] == row["id"] for existing in rows):
        raise ValueError(f"duplicate id {row['id']!r}: the ledger already "
                         "holds this pre-registration")
    ordered = {name: row[name] for name in (*LEDGER_FIELDS, *OPTIONAL_LEDGER_FIELDS)
               if name in row}
    lead = "\n" if path.exists() and path.read_bytes()[-1:] not in (b"", b"\n") else ""
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(lead + json.dumps(ordered, ensure_ascii=False) + "\n")
    return rows + [ordered]


def ledger_qvalues(rows) -> dict:
    """``id -> BH q-value`` across every row's p (None where p is null)."""
    rows = list(rows)
    return dict(zip((row["id"] for row in rows),
                    bh_qvalues(row["p"] for row in rows)))
