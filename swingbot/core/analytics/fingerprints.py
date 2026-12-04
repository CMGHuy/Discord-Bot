"""v250: fingerprints over the inputs of the prebuilt Analytics/Dashboard views.

One SQL statement reads every fingerprint at once, so a stored view's key and
the live data it is compared with come from one snapshot (spec B1/B6, B7.1, B7.8):

- trades: ``id:xmin`` of every row with ``status <> 'open'``, plus the count
  (V250-18b). ``xmin`` is the Postgres row version: any committed write to such
  a row moves it, an identical-content or ``updated_at``-only rewrite included
  (an extra rebuild, never a stale hit; a dump/restore rebuilds every view
  once). Never ``max(updated_at)`` (V218-1). An open trade's re-quote writes no
  such row and moves nothing. Whole-row jsonb text cost ~1.4 s a read on
  production; row versions ~0.1 s;
- open_trades: only ``OPEN_TRADE_FIELDS`` of ``status = 'open'`` rows (what
  performance_body reads; a requote writes none of them);
- plans: ``id:xmin`` of ``CLOSED``/``CANCELLED`` rows (as trades), plus only
  ``FILLED_PLAN_FIELDS`` of ``ACTIVE``/``PARTIAL`` rows, a content hash a
  requote never moves (statuses bound from ``PlanStatus``);
- journal: ``id:xmin`` of every row (as trades);
- account: ``account`` + ``account_balance_history`` rows + ``CONFIG_KEYS`` values;
- fx: the daily rates (with bar_date), each symbol's quote code and outcome, and
  the account currency (not ``checked_at``);
- bars: the signature recorded on the ``BARS_ROW_KEY`` admin snapshot row;
- berlin_date: today's Berlin date.

Projections merge like codec.merge_doc: a non-null column beats a stale doc copy.
Content hashes (open_trades, the filled-plan projection, account, fx) stay content
hashes, so a rewrite that leaves their fields alone moves nothing.
An empty table still has a stable value. Imports nothing from the admin or the
refresher: both consume this module.
"""
from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import os
import pathlib
from datetime import datetime, timezone
from typing import Iterable, Mapping

import sqlalchemy as sa

from swingbot import config
from swingbot.core.analytics.scope import BookScope
from swingbot.core.db import engine
from swingbot.core.marketdata import fx, fx_convert
from swingbot.core.planning.plan_types import PlanStatus

FINGERPRINTS = ("trades", "open_trades", "plans", "journal", "account", "fx", "bars", "berlin_date")
FP_LEN = 16
BARS_ROW_KEY = "sig.daily_bars"
TERMINAL_PLAN_STATUSES = (PlanStatus.CLOSED, PlanStatus.CANCELLED)
FILLED_PLAN_STATUSES = (PlanStatus.ACTIVE, PlanStatus.PARTIAL)
#: Every plan cancel_rows/filled_rows can load bars for (never PENDING).
_BARS_PLAN_STATUSES = TERMINAL_PLAN_STATUSES + FILLED_PLAN_STATUSES
#: V250-2b: "bar writes move mtime_ns: yes", so a file's identity needs no st_ctime_ns.
BARS_USE_CTIME = False
#: What performance_body reads of an open trade (pinned by test_open_trade_fields); DB names.
OPEN_TRADE_FIELDS = ("confidence_level", "direction", "entry", "ledger", "legs", "origin", "status",
                     "trade_id")
#: What cancel_rows.filled_rows reads of a filled plan (pinned by test_prebuilt_switch).
FILLED_PLAN_FIELDS = ("badge", "created_at", "direction", "horizon_key", "origin", "plan_id", "source",
                      "status", "status_history", "stop_ceiling_pct", "stop_loss", "strategy", "ticker",
                      "tp1", "trigger_price")
#: Settings a prebuilt body reads: account defaults, account currency, bar basis, stop scope.
CONFIG_KEYS = ("ACCOUNT_BALANCE", "ALPACA_ENABLED", "CURRENCY_SYMBOL", "MAX_OPEN_POSITIONS",
               "MAX_POSITION_SIZE_PCT", "MAX_POSITION_VALUE_ABSOLUTE", "MAX_RISK_AMOUNT_ABSOLUTE",
               "POSITION_SIZE_PCT_OF_ACCOUNT", "POSITION_SIZING_MODE", "RISK_PER_TRADE_PCT",
               "STRUCTURAL_STOP_SCOPE")
CODE_FILES = ("VERSION.json", "swingbot/core/backtesting/validation_registry.json",
              "swingbot/core/backtesting/instrument/stats.py", "swingbot/core/backtesting/registry.py",
              "swingbot/core/edge/strategy_soak.py", "swingbot/core/marketdata/daily_delta.py",
              "swingbot/core/marketdata/fx.py", "swingbot/core/marketdata/fx_convert.py",
              "swingbot/core/marketdata/fx_daily.py", "swingbot/core/marketdata/spot_metals.py",
              "swingbot/core/market/strategy_types.py", "swingbot/core/backtesting/acceptance.py")
#: Whole folders: the bodies, the tracking they read, the plan code they import, and every
#: Alembic revision (a DDL-only migration keeps xmin, so only this token re-keys the views).
CODE_DIRS = ("swingbot/core/analytics", "swingbot/core/tracking", "swingbot/core/planning",
             "swingbot/core/db/migrations/versions")

_READ_ALL = sa.text("""
WITH tr AS (SELECT count(*) AS n, md5(coalesce(string_agg(t.id::text || ':' || t.xmin::text, '|'
                ORDER BY t.id), '')) AS h FROM trades t WHERE t.status <> 'open'),
     ot AS (SELECT count(*) AS n, md5(coalesce(string_agg(
                (SELECT coalesce(jsonb_object_agg(e.key, e.value), '{}'::jsonb)
                   FROM jsonb_each(t.doc || jsonb_strip_nulls(to_jsonb(t) - 'doc' - 'updated_at' - 'id')) e
                  WHERE e.key = ANY(:open_fields))::text, '|' ORDER BY t.trade_id), '')) AS h
              FROM trades t WHERE t.status = 'open'),
     pt AS (SELECT count(*) AS n, md5(coalesce(string_agg(p.id::text || ':' || p.xmin::text, '|'
                ORDER BY p.id), '')) AS h FROM plans p WHERE p.status = ANY(:terminal)),
     pf AS (SELECT count(*) AS n, md5(coalesce(string_agg(
                (SELECT coalesce(jsonb_object_agg(e.key, e.value), '{}'::jsonb)
                   FROM jsonb_each(p.doc || jsonb_strip_nulls(to_jsonb(p) - 'doc' - 'updated_at' - 'id')) e
                  WHERE e.key = ANY(:fields))::text, '|' ORDER BY p.plan_id), '')) AS h
              FROM plans p WHERE p.status = ANY(:filled)),
     jn AS (SELECT count(*) AS n, md5(coalesce(string_agg(j.id::text || ':' || j.xmin::text, '|'
                ORDER BY j.id), '')) AS h FROM journal_entries j),
     ac AS (SELECT md5(coalesce((SELECT string_agg((to_jsonb(a) - 'updated_at')::text, '|' ORDER BY a.key)
                                   FROM account a), '') || '#' ||
                       coalesce((SELECT string_agg((to_jsonb(b) - 'updated_at')::text, '|' ORDER BY b.ts)
                                   FROM account_balance_history b), '')) AS h),
     fx AS (SELECT md5(coalesce((SELECT string_agg(r.base || '/' || r.account || '/' || r.day::text || '='
                                   || r.rate::text || '@' || r.bar_date::text, '|'
                                   ORDER BY r.base, r.account, r.day) FROM fx_daily_rates r), '') || '#' ||
                       coalesce((SELECT string_agg(q.symbol || '=' || coalesce(q.code, '') || '/' || q.outcome,
                                   '|' ORDER BY q.symbol) FROM quote_currencies q), '')) AS h)
SELECT tr.n, tr.h, ot.n, ot.h, pt.n, pt.h, pf.n, pf.h, jn.n, jn.h, ac.h, fx.h,
       (SELECT s.inputs ->> 'signature' FROM admin_snapshots s WHERE s.key = :bars_key) AS bars
  FROM tr, ot, pt, pf, jn, ac, fx
""")

_EQUITY_SAMPLES = sa.text("""
SELECT count(*), md5(coalesce(string_agg((to_jsonb(s) - 'updated_at')::text, '|' ORDER BY s.id), ''))
  FROM equity_samples s WHERE s.source = ANY(:sources)
""")

_TRADES_TABLE = sa.text("""
SELECT count(*), md5(coalesce(string_agg(t.id::text || ':' || t.xmin::text, '|' ORDER BY t.id), ''))
  FROM trades t
""")


def prebuilt_on() -> bool:
    """The ADMIN_PREBUILT_VIEWS switch, read at call time (hot reload)."""
    return str(getattr(config, "ADMIN_PREBUILT_VIEWS", "on")).lower() == "on"


def _config_json() -> str:
    return json.dumps({k: getattr(config, k, None) for k in CONFIG_KEYS}, sort_keys=True, default=str)


def _md5(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _execute(statement, params: dict, conn):
    if conn is not None:
        return conn.execute(statement, params).one()
    with engine.get_engine().connect() as fresh:
        return fresh.execute(statement, params).one()


def read_all(*, conn=None) -> dict[str, str]:
    """Every live fingerprint, in ``FINGERPRINTS`` order, from one statement."""
    params = {"terminal": list(TERMINAL_PLAN_STATUSES), "filled": list(FILLED_PLAN_STATUSES),
              "fields": list(FILLED_PLAN_FIELDS), "open_fields": list(OPEN_TRADE_FIELDS),
              "bars_key": BARS_ROW_KEY}
    (tr_n, tr_h, ot_n, ot_h, pt_n, pt_h, pf_n, pf_h, jn_n, jn_h, ac_h, fx_h,
     bars) = _execute(_READ_ALL, params, conn)
    return {
        "trades": f"{tr_n}:{tr_h}",
        "open_trades": f"{ot_n}:{ot_h}",
        "plans": f"{pt_n}:{pt_h}/{pf_n}:{pf_h}",
        "journal": f"{jn_n}:{jn_h}",
        "account": _md5(f"{ac_h}#{_config_json()}"),
        "fx": _md5(f"{fx_h}#{fx.account_currency_code()}"),
        "bars": bars or "none",
        "berlin_date": fx_convert.berlin_today().isoformat(),
    }


_BARS_TICKERS = sa.text("SELECT DISTINCT ticker FROM plans WHERE status = ANY(:statuses) ORDER BY ticker")


def bars_tickers(*, conn=None) -> list[str]:
    """Sorted distinct tickers of the plans whose bars cancel-precision can load."""
    params = {"statuses": list(_BARS_PLAN_STATUSES)}
    if conn is not None:
        return [row[0] for row in conn.execute(_BARS_TICKERS, params)]
    with engine.get_engine().connect() as fresh:
        return [row[0] for row in fresh.execute(_BARS_TICKERS, params)]


def _file_identity(path: str) -> list:
    name = os.path.basename(path)
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return [name, None, None]
    ident = [name, st.st_mtime_ns, st.st_size]
    if BARS_USE_CTIME:
        ident.append(st.st_ctime_ns)
    return ident


def bars_signature(tickers: Iterable[str]) -> str:
    """One hash over the identity of every daily-bar file bar_loader reads for ``tickers``."""
    from swingbot.core.marketdata import daily_delta, spot_metals

    parts = []
    for ticker in sorted(set(tickers)):
        if spot_metals.is_spot_metal(ticker):        # bar_loader reads no file for them
            continue
        basis = daily_delta.basis_for(ticker)
        parts.append([ticker, basis, _file_identity(daily_delta.cache_file(ticker, basis)),
                      _file_identity(daily_delta.meta_path(ticker, basis))])
    return hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()[:FP_LEN]


def write_bars_signature(repo=None, *, now: datetime | None = None) -> bool:
    """Store the live bars signature on ``BARS_ROW_KEY``; False when it has not moved."""
    from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo

    repo = repo or admin_snapshot_repo()
    tickers = bars_tickers()
    sig = bars_signature(tickers)
    stored = repo.read(BARS_ROW_KEY)
    if stored is not None and (stored.get("inputs") or {}).get("signature") == sig:
        return False
    now = now or datetime.now(timezone.utc)
    n = len(tickers)
    return repo.put(BARS_ROW_KEY, {"tickers": n}, {"computed_at": now.isoformat(), "signature": sig, "tickers": n},
                    computed_at=now, stale_inputs=False)


def _code_paths(root: pathlib.Path) -> list[str]:
    paths = set(CODE_FILES)
    for folder in CODE_DIRS:
        for path in (root / folder).rglob("*.py"):
            if "__pycache__" not in path.parts:
                paths.add(path.relative_to(root).as_posix())
    return sorted(paths)


@functools.cache
def code_token() -> str:
    """A hash of the files the prebuilt bodies depend on (CODE_DIRS and CODE_FILES): an
    edit re-keys every view."""
    root = pathlib.Path(config._PROJECT_ROOT)
    digest = hashlib.sha256()
    for rel in _code_paths(root):
        path = root / rel
        digest.update(rel.encode("utf-8") + b"\0")
        digest.update(path.read_bytes() if path.is_file() else b"missing")
    return digest.hexdigest()[:FP_LEN]


def combine(inputs: Iterable[str], live: Mapping[str, str], scope_token: str = "") -> str:
    """One view's key: its declared input fingerprints, its scope and the code token."""
    names = sorted(set(inputs))
    for name in names:
        if name not in FINGERPRINTS:
            raise ValueError(f"unknown fingerprint {name!r}")
    lines = [f"{n}={live[n]}" for n in names] + [f"scope={scope_token}", f"code={code_token()}"]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:FP_LEN]


def scope_token(scope: BookScope | None, *, berlin_date: str) -> str:
    """The scope part of a key; a dated window also carries today's Berlin date."""
    if scope is None:
        return ""
    token = json.dumps(dataclasses.asdict(scope), sort_keys=True)
    if scope.start or scope.end:
        token += "@" + berlin_date
    return token


def equity_samples_fp(sources: tuple[str, ...], *, conn=None) -> str:
    """Count and content hash of the equity samples from ``sources`` (V250-18)."""
    n, h = _execute(_EQUITY_SAMPLES, {"sources": list(sources)}, conn)
    return f"{n}:{h}"


def trades_table_token(*, conn=None) -> str:
    """Every trades row's id and row version, open rows included (v250 V250-22): any committed
    insert, update or delete moves it, a requote too. Wider than ``read_all()["trades"]``, which
    covers what views read: this vouches for a whole loaded copy of the table, which
    `prebuilt_views` shares between builds."""
    count, digest = _execute(_TRADES_TABLE, {}, conn)
    return f"{count}:{digest}"
