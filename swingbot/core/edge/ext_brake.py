"""v267: the extended-hours loss brake (spec section 3, Handoff 2).

The bot never rewrites `.env`: the brake is the `ext_brake` row of the
`killswitch` table, beside the `global` kill switch. Extended-hours entries are
effective only when `EXT_ENTRIES == "on"` and the brake is off. A flip applies
to plans issued afterwards (`ext_eligible` is stamped at issue). The caller
posts the Discord notice when `record_exit` returns `tripped` (V267-16); the
admin clears the brake (V267-19).
"""
import datetime as dt
import logging

from swingbot import config
from swingbot.core.db.engine import transaction
from swingbot.core.db.repositories.killswitch import killswitch_repo
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

BRAKE_KEY = "ext_brake"
_OFF = {"on": False, "reason": None, "at": None, "streak": 0}


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _state(row) -> dict:
    if row is None:
        return dict(_OFF)
    return {"on": bool(row.get("engaged")), "reason": row.get("reason"),
            "at": _iso(row.get("engaged_at")), "streak": int(row.get("streak") or 0)}


def _write(repo, conn, *, on, reason, at, streak):
    repo.upsert({"key": BRAKE_KEY, "engaged": on, "engaged_at": at, "reason": reason,
                 "streak": streak}, conn=conn)


def brake_state() -> dict:
    """The brake as `{on, reason, at, streak}`. Raises on a DB failure."""
    return _state(killswitch_repo().get(BRAKE_KEY))


def _after_exit(prior: dict, outside_regular_stop: bool) -> tuple[int, bool]:
    """(new streak, whether this exit turns the brake on)."""
    streak = prior["streak"] + 1 if outside_regular_stop else 0
    tripped = (outside_regular_stop and not prior["on"]
               and streak >= int(config.EXT_LOSS_STREAK))
    return streak, tripped


def record_exit(*, outside_regular_stop: bool) -> dict:
    """Count one exit; returns the state after it plus `tripped` (off to on only)."""
    repo = killswitch_repo()
    with transaction() as conn:
        prior = _state(repo.get_for_update(BRAKE_KEY, conn=conn))
        streak, tripped = _after_exit(prior, outside_regular_stop)
        if streak == prior["streak"] and not tripped:
            return {**prior, "tripped": False}
        reason, at = prior["reason"], prior["at"]
        if tripped:
            reason, at = f"{streak} consecutive outside-regular stop-outs", _now()
        _write(repo, conn, on=prior["on"] or tripped, reason=reason, at=at, streak=streak)
        after = _state(repo.get(BRAKE_KEY, conn=conn))
    if tripped:
        log.warning("extended-hours brake set: %s", reason)
    return {**after, "tripped": tripped}


def clear_brake() -> dict:
    """Turn the brake off and reset the streak."""
    repo = killswitch_repo()
    with transaction() as conn:
        _write(repo, conn, on=False, reason=None, at=_now(), streak=0)
    log.info("extended-hours brake cleared")
    return brake_state()


def ext_entries_effective() -> bool:
    """Switch on and brake off. Fails closed when the brake cannot be read."""
    if config.EXT_ENTRIES != "on":
        return False
    try:
        return not brake_state()["on"]
    except Exception as exc:
        swallowed(log, "edge.ext_brake.read", exc,
                  "extended-hours brake unreadable; entries regular-hours only")
        return False
