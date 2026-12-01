"""v204: the refresher's snapshot worker.

Every snapshot build runs on its own thread under ``ADMIN_SNAPSHOT_BUDGET_S``,
never inline in the quote cycle. Rows land compare-and-set
(``AdminSnapshotRepository.put``), so an abandoned build that finishes late
cannot overwrite a newer row. The worker feeds the admin SPA only and sends
nothing to Discord.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable, Iterable, Mapping, Sequence

from swingbot import config
from swingbot.core.analytics import admin_snapshots, fingerprints, prebuilt_views
from swingbot.core.analytics.prebuilt_views import StaleBuild
from swingbot.core.db import notify
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from swingbot.core.db.repositories.market_refresh import refresh_mark_repo
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata.shared import admin_refresh

if TYPE_CHECKING:  # loop.py imports this module
    from swingbot.refresher.loop import CycleContext  # noqa: F401

log = logging.getLogger(__name__)

WAKE_POLL_S = 1.0


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def _log_prebuilt(key: str, box: dict, outcome: str) -> None:
    fingerprint = "-" if outcome == "stale" else box.get("fingerprint") or "-"
    log.info("prebuilt view=%s ms=%d fingerprint=%s outcome=%s", key, box.get("ms", 0), fingerprint, outcome)


@dataclass
class _Progress:
    """How far one batch got: keys finished (in order), keys landed, news to announce."""
    done: list[str] = field(default_factory=list)
    landed: list[str] = field(default_factory=list)
    news: bool = False


class SnapshotWorker:
    """Builds submitted snapshot keys on a background thread, one batch at a time."""

    def __init__(self, *, builders_fn: Callable[[], dict] = admin_snapshots.builders,
                 repo_fn: Callable = admin_snapshot_repo, marks_fn: Callable = refresh_mark_repo,
                 publish: Callable[[str], None] = notify.publish,
                 budget_fn: Callable[[], float] = lambda: config.ADMIN_SNAPSHOT_BUDGET_S,
                 clock: Callable[[], datetime] | None = None) -> None:
        self._builders_fn = builders_fn
        self._repo_fn = repo_fn
        self._marks_fn = marks_fn
        self._publish = publish
        self._budget_fn = budget_fn
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()
        self._pending: list[str] = []
        self._active: set[str] = set()
        self._marking: set[str] = set()
        self._abandoned: dict[str, threading.Thread] = {}
        self._landed: list[str] = []
        self._stale: list[str] = []
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()  # never self._lock: start() may join the old thread

    # -- public seam -------------------------------------------------------

    def submit(self, keys: Iterable[str]) -> list[str]:
        """Queue every key not already pending, building or abandoned; mark them, then wake.

        Accepted keys sit in ``_marking`` (busy, but not takeable) until their
        mark is written, so no batch can build and clear a key before its mark.
        """
        with self._lock:
            self._abandoned = {k: t for k, t in self._abandoned.items() if t.is_alive()}
            busy = (set(self._pending) | self._active | set(self._abandoned)
                    | self._marking)
            accepted = [k for k in dict.fromkeys(keys) if k not in busy]
            self._marking.update(accepted)
        if accepted:
            try:
                self._mark(accepted)
            finally:  # even a BaseException never strands a key in _marking
                with self._lock:
                    self._marking.difference_update(accepted)
                    self._pending.extend(accepted)
            self._wake.set()
        return accepted

    def start(self) -> None:
        """Start the worker thread. A thread a timed-out ``stop`` left finishing
        its batch is joined first (it would exit right after), never reused."""
        with self._start_lock:
            old = self._thread
            if old is not None and old.is_alive():
                if not self._stop.is_set():
                    return
                old.join()
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="snapshot-worker", daemon=True)
            self._thread.start()
            self._wake.set()  # take whatever a stopped loop left pending (an empty take is a no-op)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def run_batch(self, keys: list[str]) -> list[str]:
        """Build `keys` in order, synchronously; return the ones that landed.

        Anything escaping mid-batch clears the unfinished keys' marks with the
        error and re-raises; keys that landed before it still count and announce.
        """
        progress = _Progress()
        try:
            self._run_keys(keys, progress)
        except Exception as exc:
            self._fail(keys[len(progress.done):], exc)
            progress.news = True
            raise
        finally:
            with self._lock:
                self._landed.extend(progress.landed)
            if progress.news:
                self._announce()
        return progress.landed

    def _run_keys(self, keys: list[str], progress: "_Progress") -> None:
        builders = self._builders_fn()
        with self._lock:
            self._active.update(keys)
        for key in keys:
            outcome = self._run_one(key, builders.get(key))
            with self._lock:
                self._active.discard(key)
            progress.done.append(key)
            if outcome == "landed":
                progress.landed.append(key)
            progress.news = progress.news or outcome != "kept"

    def _fail(self, keys: list[str], exc: BaseException) -> None:
        with self._lock:
            self._active.difference_update(keys)
        for key in keys:
            self._clear(key, error=_describe(exc))

    def drain_landed(self) -> list[str]:
        with self._lock:
            landed, self._landed = self._landed, []
        return landed

    def drain_stale(self) -> list[str]:
        """Keys discarded as `StaleBuild` since the last call (the poll retries them)."""
        with self._lock:
            stale, self._stale = self._stale, []
        return stale

    # -- helpers -----------------------------------------------------------

    def _mark(self, keys: list[str]) -> None:
        try:
            self._marks_fn().mark([admin_refresh.snapshot_mark_key(k) for k in keys],
                                  timeout_s=admin_refresh.snapshot_mark_timeout_s(),
                                  now=self._clock())
        except Exception as exc:  # noqa: BLE001 - a lost spinner never stops a build
            swallowed(log, "ops.refresher.snapshot.mark_set", exc)

    def _clear(self, key: str, error: str | None = None) -> None:
        try:
            self._marks_fn().clear([admin_refresh.snapshot_mark_key(key)], error=error,
                                   now=self._clock())
        except Exception as exc:  # noqa: BLE001
            swallowed(log, "ops.refresher.snapshot.mark_clear", exc)

    def _announce(self) -> None:
        try:
            self._publish("market")
        except Exception as exc:  # noqa: BLE001 - a missed NOTIFY costs one stale screen
            swallowed(log, "ops.refresher.snapshot.notify", exc)

    def _take(self) -> list[str]:
        with self._lock:
            batch, self._pending = self._pending, []
            self._active.update(batch)
        return batch

    def _run_one(self, key: str, builder) -> str:
        if builder is None:
            self._clear(key, error=f"no builder for {key}")
            return "error"
        self._mark([key])
        budget = float(self._budget_fn())
        box: dict = {}
        thread = threading.Thread(target=self._build_and_put, args=(key, builder, box),
                                  name=f"snapshot-build-{key}", daemon=True)
        thread.start()
        thread.join(budget)
        if thread.is_alive():
            with self._lock:
                self._abandoned[key] = thread
            self._clear(key, error=f"budget exceeded after {budget:g}s")
            log.warning("snapshot %s abandoned: budget exceeded after %gs", key, budget)
            return "error"
        return self._finish(key, box)

    def _finish(self, key: str, box: dict) -> str:
        if "stale" in box:                    # inputs moved during the build: a later poll rebuilds
            with self._lock:
                self._stale.append(key)
            self._clear(key)
            _log_prebuilt(key, box, "stale")
            return "kept"
        if "exc" in box:
            exc = box["exc"]
            self._clear(key, error=_describe(exc))
            swallowed(log, "ops.refresher.snapshot.build", exc, level=logging.WARNING)
            return "error"
        self._clear(key)
        if box.get("fingerprint"):
            _log_prebuilt(key, box, "landed" if box.get("written") else "rejected")
        return "landed" if box.get("written") else "kept"

    def _build_and_put(self, key: str, builder, box: dict) -> None:
        started = time.monotonic()
        try:
            res = builder()
            box["written"] = self._repo_fn().put(
                key, res.doc, res.inputs,
                computed_at=datetime.fromisoformat(res.inputs["computed_at"]),
                stale_inputs=res.stale_inputs)
            box["fingerprint"] = res.inputs.get("fingerprint")
        except StaleBuild as exc:  # reported by _finish as a discard, not an error
            box["stale"] = exc
        except Exception as exc:  # noqa: BLE001 - reported by _finish
            box["exc"] = exc
        finally:
            box["ms"] = int((time.monotonic() - started) * 1000)

    def _loop(self) -> None:
        while not self._stop.is_set():
            # Only submit's _wake.set(), sent after its mark landed, starts a batch:
            # a timed poll taking a key mid-mark would let that mark outlive the build.
            if not self._wake.wait(WAKE_POLL_S):
                continue
            self._wake.clear()
            if self._stop.is_set():
                break
            batch = self._take()
            if not batch:
                continue
            try:
                self.run_batch(batch)
            except Exception as exc:  # noqa: BLE001 - the worker thread never dies
                swallowed(log, "ops.refresher.snapshot.worker", exc)
                with self._lock:  # never leave a key stuck as active
                    self._active.difference_update(batch)


# --- scheduling: which keys the refresher cycle hands the worker -------------------

_last_runs: dict[str, datetime] = {}
_trades_fp: tuple | None = None
_was_scanning: bool = False
_pruned_for: tuple[str, str] | None = None
_prebuilt_seen: dict[str, str] = {}    # view key -> its fingerprint on the previous tick
_prebuilt_taken: dict[str, str] = {}   # view key -> the fingerprint it was handled at
_prebuilt_retried: dict[str, str] = {}   # view key -> the fingerprint its stale retry was spent at
_WORKER: SnapshotWorker | None = None
_WORKER_LOCK = threading.Lock()


def worker() -> SnapshotWorker:
    """The refresher process's one SnapshotWorker, created on first call."""
    global _WORKER
    with _WORKER_LOCK:
        if _WORKER is None:
            _WORKER = SnapshotWorker()
        return _WORKER


def due_keys(now: datetime, last_runs: Mapping[str, datetime], *, session: str,
             builder_keys: Sequence[str], trades_changed: bool, scan_completed: bool,
             queued: Iterable[str]) -> list[str]:
    """Keys to build this cycle: forced, never built or past cadence; then queued keys."""
    cadence = admin_refresh.snapshot_cadence_s(session)
    force = trades_changed or scan_completed
    due = [k for k in builder_keys
           if force or k not in last_runs
           or (now - last_runs[k]).total_seconds() >= cadence]
    known = set(builder_keys)
    for key in queued:
        if key in known and key not in due:
            due.append(key)
    return due


def _trades_fingerprint() -> tuple | None:
    """(row count, newest updated_at) of trades; None when the database cannot say."""
    try:
        import sqlalchemy as sa

        from swingbot.core.db import engine
        with engine.get_engine().connect() as conn:
            row = conn.execute(sa.text("SELECT count(*), max(updated_at) FROM trades")).one()
        return (row[0], row[1])
    except Exception as exc:  # noqa: BLE001 - an unknown fingerprint is never a change
        swallowed(log, "ops.refresher.snapshot.trades_fp", exc, level=logging.DEBUG)
        return None


def _triggers(ctx: CycleContext) -> tuple[bool, bool]:
    """(trades_changed, scan_completed) for this cycle; updates the remembered state."""
    global _trades_fp, _was_scanning
    fp = _trades_fingerprint()
    trades_changed = fp is not None and _trades_fp is not None and fp != _trades_fp
    if fp is not None:
        _trades_fp = fp
    scan_completed = _was_scanning and not ctx.scan_running
    _was_scanning = bool(ctx.scan_running)
    return trades_changed, scan_completed


def _prune_months(now: datetime) -> None:
    """Drop calendar rows outside this and last month, once per month pair."""
    global _pruned_for
    months = admin_refresh.calendar_months(now)
    if months == _pruned_for:
        return
    try:
        admin_snapshot_repo().prune("calendar.pnl:", [admin_refresh.calendar_key(m) for m in months])
    except Exception as exc:  # noqa: BLE001 - retried next cycle
        swallowed(log, "ops.refresher.snapshot.prune", exc)
        return
    _pruned_for = months


def _submit_due(ctx: CycleContext, due: list[str]) -> None:
    accepted = set(worker().submit(due))
    for key in due:
        if key in accepted:
            _last_runs[key] = ctx.now
        else:  # busy: due again next cycle, so a trigger is never lost
            _last_runs.pop(key, None)
    if accepted:
        ctx.report.changed = True


# --- v250: prebuilt views rebuild when the fingerprint of their inputs moves -------

def _view_fingerprints(specs, live: Mapping[str, str]) -> dict[str, str]:
    """View key -> the fingerprint `build_view` would stamp from the reading `live`."""
    day = live["berlin_date"]
    return {s.key: fingerprints.combine(s.inputs, live,
                                        fingerprints.scope_token(s.scope, berlin_date=day))
            for s in specs}


def _stored_fingerprints(keys: list[str]) -> dict[str, str | None]:
    """View key -> its stored row's fingerprint (None when there is none), in one read
    that loads no doc."""
    return admin_snapshot_repo().fingerprints(keys)


def changed_views(live: dict[str, str], stored: dict[str, str | None]) -> list[str]:
    """View keys of `live` whose stored fingerprint differs or is missing, in `live`'s order."""
    return [k for k, f in live.items() if stored.get(k) != f]


def _write_bars() -> None:
    """Refresh the bars signature row first, so a new bar day is in this tick's reading."""
    if not prebuilt_views.CANCEL_PRECISION_PREBUILT:
        return
    try:
        fingerprints.write_bars_signature()
    except Exception as exc:  # noqa: BLE001 - the stored signature stands until the next tick
        swallowed(log, "ops.refresher.prebuilt.bars", exc)


def _submit_changed(settled: dict[str, str], now: datetime) -> list[str]:
    """Submit the settled views whose stored fingerprint differs, cheapest first, unless one
    was already handled at that fingerprint. A view found current, or taken by the worker, is
    handled; a busy one is retried on the next tick. A build that errors is left to the cadence
    safety net; one discarded as stale is retried once per fingerprint (`_retry_stale`)."""
    global _prebuilt_taken
    todo = {k: f for k, f in settled.items() if _prebuilt_taken.get(k) != f}
    if not todo:
        return []
    changed = changed_views(todo, _stored_fingerprints(list(todo)))
    accepted = list(worker().submit(changed)) if changed else []
    handled = (set(todo) - set(changed)) | set(accepted)
    _prebuilt_taken = {**_prebuilt_taken, **{k: todo[k] for k in handled}}
    for key in accepted:
        _last_runs[key] = now
    return accepted


def _retry_stale(stale: list[str], current: Mapping[str, str]) -> None:
    """Forget a stale-discarded view so a later poll resubmits it, once per fingerprint: a
    deterministic FX read failure discards every build, and must not loop every tick."""
    for key in stale:
        fingerprint = current.get(key)
        if fingerprint is None or _prebuilt_retried.get(key) == fingerprint:
            continue
        _prebuilt_retried[key] = fingerprint
        _prebuilt_taken.pop(key, None)


def poll_prebuilt(now: datetime | None = None) -> list[str]:
    """One inner tick's check: submit each view whose inputs moved, one tick after its own
    fingerprint stops moving (an input moving every tick holds back only the views reading
    it). Returns the keys submitted; no SQL with the refresher or switch off."""
    global _prebuilt_seen, _prebuilt_taken, _prebuilt_retried
    if not (admin_refresh.refresher_on() and fingerprints.prebuilt_on()):
        _prebuilt_seen, _prebuilt_taken, _prebuilt_retried = {}, {}, {}
        return []
    _write_bars()
    current = _view_fingerprints(prebuilt_views.views(), fingerprints.read_all())
    _retry_stale(worker().drain_stale(), current)
    settled = {k: f for k, f in current.items() if _prebuilt_seen.get(k) == f}
    _prebuilt_seen = current
    return _submit_changed(settled, now or datetime.now(timezone.utc))


def _only_stale_views(due: list[str], now: datetime) -> list[str]:
    """The cadence safety net: a due prebuilt view stays due only when its stored row is
    stale; a fresh one waits a full cadence. Every other key passes first, then the stale
    views cheapest first, the order the worker builds them in."""
    if not fingerprints.prebuilt_on():
        return due
    wanted = set(due)
    specs = [s for s in prebuilt_views.views() if s.key in wanted]
    if not specs:
        return due
    try:
        live = fingerprints.read_all()
    except Exception as exc:  # noqa: BLE001 - fail open: a build reads again and fails on its own
        swallowed(log, "ops.refresher.prebuilt.cadence", exc, level=logging.DEBUG)
        return due
    current = _view_fingerprints(specs, live)
    stale = changed_views(current, _stored_fingerprints(list(current)))
    _last_runs.update(dict.fromkeys(set(current) - set(stale), now))
    return [k for k in due if k not in current] + stale


def snapshot_step(ctx: CycleContext) -> None:
    """The cycle's snapshot step: schedule keys on the worker; never builds, never publishes."""
    if not admin_refresh.refresher_on():
        return
    trades_changed, scan_completed = _triggers(ctx)
    due = due_keys(ctx.now, _last_runs, session=ctx.session,
                   builder_keys=list(admin_snapshots.builders(ctx.now)),
                   trades_changed=trades_changed, scan_completed=scan_completed,
                   queued=ctx.queued_snapshots)
    due = _only_stale_views(due, ctx.now)
    if due:
        _submit_due(ctx, due)
    ctx.report.snapshots_written = tuple(worker().drain_landed())
    _prune_months(ctx.now)
