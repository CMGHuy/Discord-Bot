"""
Account config storage (balance / risk % / max open positions, editable
via `!account`) and unrealized P/L tracking for `!pnl`.

Position sizing is computed by compute_position_size(), in one of two
modes (account_cfg["sizing_mode"], set via `!account sizing`):

  - "risk_pct" (the original, and still the default, model): risk a fixed
    % of account balance per trade, sized so a full stop-out costs
    exactly that amount --
        risk_amount = balance x risk_pct / 100
        shares      = risk_amount / abs(entry - stop_loss)
    Position size varies with how tight the stop is.

  - "account_pct": a fixed CAPITAL ALLOCATION per trade instead -- the
    position itself is always exactly account_pct% of the account
    balance, regardless of stop distance --
        position_value = balance x position_pct / 100
        shares         = position_value / entry
    e.g. a Ã¢â€šÂ¬1,000,000 account at 0.1% always opens a Ã¢â€šÂ¬1,000 position.

A MAX_POSITION_SIZE_PCT cap prevents the position from consuming too
large a fraction of the account (e.g. a tiny stop on a cheap stock
could otherwise suggest a very large share count in risk_pct mode). The
result is shown in every Discord alert embed as "Suggested size" and is
now also SNAPSHOTTED onto the trade record at the moment it's logged
(see performance.py's log_trade) -- so a later change to the account
balance or sizing mode never retroactively changes what an already-open
trade is considered to be sized at.

Realized P&L bookkeeping: apply_realized_pnl() is called by
performance.py the instant a trade actually closes (SL/TP hit, or the
near-TP timeout exit) -- using the shares snapshotted at open time -- to
record that trade's real currency gain/loss and append one entry to
balance_history so the admin Performance page can chart the account
balance over time, not just the %-based equity curve it already had.

Balance model -- self-healing by design:
  effective balance = base_balance + SUM(realized_pnl_amount over every
                       trade in the trades table that has actually settled)

`base_balance` is the only number a human ever sets directly (via
`!account balance <amount>`) -- it is NOT the displayed balance. The
displayed/usable "balance" is always RECOMPUTED from base_balance plus
the full all-time realized P&L pulled straight from the trades table, every
single time load_account_config() runs, rather than trusted as a single
incrementally-updated running total. This means:
  - Setting the balance back to 10,000 (or up to 100,000,000) never
    discards trading history -- the account immediately reflects
    10,000 (or 100,000,000) PLUS everything ever realized, and keeps
    adding future realized P&L on top of that new base.
  - If the account table is ever lost, corrupted, or accidentally reset to a
    stale/default value (e.g. by a deploy pipeline), the balance simply
    recomputes itself correctly again from base_balance + the trades table --
    there is no drifting running total that can silently lose history.
"""
import logging
import math
import numbers
from dataclasses import dataclass
from datetime import datetime, timezone

from swingbot import config as app_config
from swingbot.core.infra import read_memo
from swingbot.core.edge.sizing import RISK_CEILING_PCT
from swingbot.core.market import opex
from swingbot.core.market.session import BERLIN_TZ as _BERLIN_TZ


log = logging.getLogger(__name__)


# balance_history is append-only and grows one entry per closed trade (plus
# manual balance overrides) -- cheap to keep a very long tail of, but capped
# so a years-old, extremely active account doesn't grow the account table without
# bound. Far more than enough for any chart resolution the admin UI needs.
_MAX_BALANCE_HISTORY = 5000

# The trade statuses whose legs are final, so an amount may be rederived from them.
_SETTLED_STATUSES = ("win", "loss", "closed")


def _with_conn(conn) -> dict:
    """``{"conn": conn}`` inside a caller's transaction, else ``{}`` -- so a
    standalone call stays byte-identical to the pre-v189 call (tests replace
    these functions with zero-argument doubles)."""
    return {} if conn is None else {"conn": conn}


def _realized_rows(conn) -> list[dict]:
    """One row per trade for the realised sum. Inside an admin read scope: the scope's
    memoised full rows. Everywhere else, and always inside a caller's transaction
    (``conn``): v281's narrow read, whose rows say only whether a trade has legs."""
    from swingbot.core.db.codec import normalise
    from swingbot.core.db.repositories.trades import trades_repo
    if conn is None and read_memo.active():
        return read_memo.records(read_memo.TRADE_ROWS, lambda: normalise(trades_repo().list_all()))
    return trades_repo().realized_rows(conn=conn)


def _settled_amount(row: dict) -> float | None:
    """The row's realised P&L, or None while nothing is settled."""
    pnl = row.get("realized_pnl_amount")
    if pnl is None and row.get("legs") and row.get("status") in _SETTLED_STATUSES:
        # v2 two-leg trade whose realized_pnl_amount never got written
        # (e.g. a crash between leg append and settle) -- rederive it
        # from the legs themselves rather than treating it as unsettled.
        from swingbot.core.tracking.performance import settle_legs
        return settle_legs(row)
    return pnl


def _with_legs(row: dict, conn) -> dict:
    """The trade's full row when a narrow row says its amount must come from its legs,
    else ``row``. The full row is judged from scratch, so a trade settled between the
    two reads counts once, by its stored amount."""
    if not row.get("has_legs") or row["realized_pnl_amount"] is not None \
            or row["status"] not in _SETTLED_STATUSES:
        return row
    from swingbot.core.db.codec import normalise
    from swingbot.core.db.repositories.trades import trades_repo
    return normalise(trades_repo().get(row["trade_id"], conn=conn) or {})


def _sum_realized_pnl(*, conn=None) -> float:
    """
    All-time realized P&L: sum of `realized_pnl_amount` across every trade
    in the trades table that has actually settled (i.e. the field is not None).
    Reads the repository directly (rather than importing core.performance's
    TradeLog) to avoid a circular import -- performance.py already imports
    this module at load time. This is the single source of truth the
    effective account balance is layered on top of. A stored balance self-heals
    on reload, but a premature balance_history point does not: history feeds
    throttle.drawdown_pct (the kill-switch), growth_path, and the equity chart,
    so an open trade must never be treated as settled merely because it has a
    banked scale-out leg.
    """
    total = 0.0
    for row in _realized_rows(conn):
        pnl = _settled_amount(_with_legs(row, conn))
        if pnl is not None:
            try:
                total += float(pnl)
            except (TypeError, ValueError):
                pass
    return round(total, 2)


# v187 D2: account key -> the .env key that seeds it on a brand-new row.
_SEED_ENV_KEYS: dict[str, str] = {
    "base_balance": "ACCOUNT_BALANCE",
    "risk_pct": "RISK_PER_TRADE_PCT",
    "max_open_positions": "MAX_OPEN_POSITIONS",
    "max_position_pct": "MAX_POSITION_SIZE_PCT",
    "position_pct": "POSITION_SIZE_PCT_OF_ACCOUNT",
    "max_position_value_absolute": "MAX_POSITION_VALUE_ABSOLUTE",
    "max_risk_amount_absolute": "MAX_RISK_AMOUNT_ABSOLUTE",
}


def _field_default(env_key: str) -> str:
    """The schema default for an .env key (swingbot.config.FIELDS)."""
    return next(f.default for f in app_config.FIELDS if f.key == env_key)


def _validated_seed(defaults: dict) -> dict:
    """`defaults` with every seeded setting validated; an invalid .env value
    falls back to its schema default, with a warning."""
    seeded = dict(defaults)
    for key, env_key in _SEED_ENV_KEYS.items():
        try:
            seeded[key] = _validated(key, defaults[key])
        except ValueError as exc:
            seeded[key] = _validated(key, float(_field_default(env_key)))
            log.warning("account seed: %s=%r is invalid (%s); seeding the default %r instead",
                        env_key, defaults[key], exc, seeded[key], exc_info=True)
    return seeded


def load_account_config(*, conn=None) -> dict:
    # Canonical defaults -- every key that exists in the account config schema.
    # Used both as the seed for a brand-new account row AND as a fallback for
    # keys that were added after an existing file was first created (so loading
    # an old file never returns a dict that's missing a key downstream code
    # assumes will be there).
    defaults = {
        "base_balance":       app_config.ACCOUNT_BALANCE,
        "risk_pct":           app_config.RISK_PER_TRADE_PCT,
        "max_open_positions": app_config.MAX_OPEN_POSITIONS,
        "max_position_pct":   app_config.MAX_POSITION_SIZE_PCT,
        "sizing_mode":        app_config.POSITION_SIZING_MODE,
        "position_pct":       app_config.POSITION_SIZE_PCT_OF_ACCOUNT,
        "max_position_value_absolute": app_config.MAX_POSITION_VALUE_ABSOLUTE,
        "max_risk_amount_absolute":    app_config.MAX_RISK_AMOUNT_ABSOLUTE,
        "balance_history":    [],
    }
    from swingbot.core.db.repositories.account import account_repo
    stored = account_repo().load(**_with_conn(conn))
    if stored:
        # Merge: stored values win over defaults, but any key that doesn't
        # exist in the stored file gets the default value.
        merged = {**defaults, **stored}
        needs_save = False
        if "base_balance" not in stored:
            # Migrating from the old schema, where "balance" was a single
            # incrementally-updated running total with no separate base.
            old_balance = float(stored.get("balance", defaults["base_balance"]))
            realized_so_far = _sum_realized_pnl(**_with_conn(conn))
            merged["base_balance"] = round(old_balance - realized_so_far, 2)
            needs_save = True
        # The displayed/usable balance is ALWAYS recomputed fresh -- never
        # trusted from storage -- so it cannot silently lose realized P&L.
        merged["balance"] = round(merged["base_balance"] + _sum_realized_pnl(**_with_conn(conn)), 2)
        if needs_save:
            save_account_config(merged, **_with_conn(conn))
        return merged
    # Brand-new account -- seed balance_history with a starting point so the
    # "balance over time" chart has something to plot from before the first
    # trade ever closes, instead of an empty series until then.
    defaults = _validated_seed(defaults)  # .env values obey the setters' validation rules
    defaults["balance"] = round(defaults["base_balance"] + _sum_realized_pnl(**_with_conn(conn)), 2)
    defaults["balance_history"] = [{
        "ts": datetime.now(timezone.utc).isoformat(),
        "balance": defaults["balance"],
        "pnl_amount": None,
        "reason": "account created",
    }]
    save_account_config(defaults, **_with_conn(conn))
    return dict(defaults)


def save_account_config(config: dict, *, conn=None) -> None:
    from swingbot.core.db.repositories.account import account_repo
    account_repo().save(config, **_with_conn(conn))


def _append_balance_history(cfg: dict, entry: dict) -> dict:
    history = cfg.setdefault("balance_history", [])
    history.append(entry)
    if len(history) > _MAX_BALANCE_HISTORY:
        cfg["balance_history"] = history[-_MAX_BALANCE_HISTORY:]
    return cfg


# v187 D2: every account setter (and the .env seed, see _validated_seed)
# goes through _validated. key: (lower bound, lower bound inclusive,
# upper bound or None, message). "{ceiling}" renders RISK_CEILING_PCT, so
# the 2% never appears as a second literal here.
_SETTING_RULES: dict[str, tuple[float, bool, float | None, str]] = {
    "risk_pct": (0.0, False, None,
                 "Risk per trade must be above 0% and at most {ceiling}% (got {value})."),
    "position_pct": (0.0, False, 100.0,
                     "Position size must be above 0% and at most 100% of the account (got {value})."),
    "max_position_pct": (0.0, False, 100.0,
                         "Max position size must be above 0% and at most 100% of the account (got {value})."),
    "max_position_value_absolute": (0.0, True, None, "Max position value must be 0 (off) or more (got {value})."),
    "max_risk_amount_absolute": (0.0, True, None, "Max risk per trade must be 0 (off) or more (got {value})."),
    "base_balance": (0.0, False, None, "Balance must be above 0 (got {value})."),
    "max_open_positions": (1.0, True, None,
                           "Max open positions must be a whole number of 1 or more (got {value})."),
}
_INTEGER_SETTINGS = frozenset({"max_open_positions"})


def _upper_bound(key: str, high: float | None) -> float | None:
    # risk_pct's ceiling is read at call time so it always tracks the constant.
    return RISK_CEILING_PCT if key == "risk_pct" else high


def _as_finite_number(value) -> float | None:
    """`value` as a finite float, or None for a bool, a non-number, NaN, +-inf
    or an int too large for a float."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _in_range(number: float, low: float, low_inclusive: bool, high: float | None) -> bool:
    above = number >= low if low_inclusive else number > low
    return above and (high is None or number <= high)


def _validated(key: str, value) -> float | int:
    """Normalised value for an account setting, or ValueError naming the setting and its range."""
    low, low_inclusive, high, message = _SETTING_RULES[key]
    error = ValueError(message.format(value=value, ceiling=RISK_CEILING_PCT))
    number = _as_finite_number(value)
    if number is None or not _in_range(number, low, low_inclusive, _upper_bound(key, high)):
        raise error
    if key in _INTEGER_SETTINGS:
        if not number.is_integer():
            raise error
        return int(number)
    return number


def set_balance(balance: float) -> dict:
    """
    Sets the account's BASE balance -- not the final displayed balance.
    The effective balance shown everywhere is always base_balance + all-time
    realized P&L (see module docstring), so setting this to e.g. 10,000 or
    100,000,000 does not discard trading history: the account immediately
    reflects that new base plus everything ever realized on top of it, and
    keeps adding future realized P&L to that new base going forward.
    """
    balance = _validated("base_balance", balance)
    config = load_account_config()
    config["base_balance"] = balance
    realized_total = _sum_realized_pnl()
    effective_balance = round(balance + realized_total, 2)
    config["balance"] = effective_balance
    # A manual override is a real, visible jump in the balance-over-time
    # chart -- record it as its own history entry (pnl_amount=None
    # distinguishes it from a real trade settlement) rather than silently
    # losing that point between two trade-driven entries.
    _append_balance_history(config, {
        "ts": datetime.now(timezone.utc).isoformat(),
        "balance": effective_balance,
        "pnl_amount": None,
        "reason": "manual override",
        "base_balance": balance,
        "realized_pnl_total": realized_total,
    })
    save_account_config(config)
    return config


def set_risk_pct(risk_pct: float) -> dict:
    value = _validated("risk_pct", risk_pct)
    config = load_account_config()
    config["risk_pct"] = value
    save_account_config(config)
    return config


def set_max_open_positions(max_open: int) -> dict:
    value = _validated("max_open_positions", max_open)
    config = load_account_config()
    config["max_open_positions"] = value
    save_account_config(config)
    return config


def set_max_position_pct(max_pct: float) -> dict:
    value = _validated("max_position_pct", max_pct)
    config = load_account_config()
    config["max_position_pct"] = value
    save_account_config(config)
    return config


def set_max_position_value_absolute(amount: float) -> dict:
    """Hard currency cap on position value -- see compute_position_size()'s
    docstring for why this exists alongside (not instead of) max_position_pct."""
    value = _validated("max_position_value_absolute", amount)
    config = load_account_config()
    config["max_position_value_absolute"] = value
    save_account_config(config)
    return config


def set_max_risk_amount_absolute(amount: float) -> dict:
    """Hard currency cap on real risk-if-stopped -- see compute_position_size()'s
    docstring for why this exists alongside (not instead of) risk_pct."""
    value = _validated("max_risk_amount_absolute", amount)
    config = load_account_config()
    config["max_risk_amount_absolute"] = value
    save_account_config(config)
    return config


def set_sizing_mode(mode: str) -> dict:
    mode = mode.strip().lower()
    if mode in ("account", "account_pct", "alloc", "allocation"):
        mode = "account_pct"
    elif mode in ("risk", "risk_pct"):
        mode = "risk_pct"
    elif mode == "kelly":
        mode = "kelly"
    elif mode in ("vol_target", "voltarget", "vol"):
        mode = "vol_target"
    elif mode in ("min_of_all", "minofall", "min"):
        mode = "min_of_all"
    else:
        raise ValueError(
            f"Unknown sizing mode {mode!r} -- use 'risk', 'account', 'kelly', 'vol_target', or 'min_of_all'.")
    config = load_account_config()
    config["sizing_mode"] = mode
    save_account_config(config)
    return config


def set_position_pct(pct: float) -> dict:
    value = _validated("position_pct", pct)
    config = load_account_config()
    config["position_pct"] = value
    save_account_config(config)
    return config


def get_balance_history() -> list:
    """Chronological list of {ts, balance, pnl_amount, reason/trade_id/ticker}
    entries -- one per closed trade settlement plus any manual `!account
    balance` overrides -- for the admin Performance page's balance-over-time
    chart."""
    from swingbot.core.db.codec import normalise
    from swingbot.core.db.repositories.account import account_repo
    return normalise(account_repo().history())


def get_balance_history_points() -> list:
    """Adapter: (date_str, balance) tuples from balance_history for growth_path()."""
    return [(entry["ts"][:10], entry["balance"]) for entry in get_balance_history()]


def _to_berlin(ts_iso: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(ts_iso)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_BERLIN_TZ)


def get_daily_summary() -> dict:
    """
    Today's account-balance movement (Europe/Berlin calendar day, matching
    the same day boundary performance.py's by-day-of-week breakdown
    already uses), for the dashboard's Account Balance stat card:

      - balance: current account balance (right now)
      - balance_start_of_day: balance as of the last event BEFORE today
        started -- i.e. what the balance was at midnight -- or None if
        there's no history from before today (a brand-new account whose
        very first entry IS today).
      - pct_change_today: (balance - balance_start_of_day) / balance_start_of_day
        x 100 -- reflects EVERYTHING that moved the balance today,
        including a manual `!account balance` override, since that's a
        real change to the balance regardless of cause.
      - pnl_today: sum of pnl_amount across today's entries that came from
        an actual trade settlement (pnl_amount is not None) -- i.e.
        EXCLUDING manual overrides, since "today's win/loss" should mean
        "what today's trades actually made or lost", not an unrelated
        manual balance correction.
      - wins_amount_today / losses_amount_today: pnl_today split into its
        positive and negative (shown as a positive magnitude) parts, for a
        two-color "+X won / -Y lost" display if wanted.
      - trades_closed_today: count of trade-settlement entries today.

    All currency fields are None if there's no balance_history at all
    (shouldn't normally happen -- load_account_config always seeds at
    least one entry -- but guards against a hand-edited account row).
    """
    cfg = load_account_config()
    balance = float(cfg.get("balance", 0))
    history = get_balance_history()
    if not history:
        return {
            "balance": balance, "balance_start_of_day": None, "pct_change_today": None,
            "pnl_today": None, "wins_amount_today": None, "losses_amount_today": None,
            "trades_closed_today": 0,
        }

    now_berlin = datetime.now(_BERLIN_TZ)
    today = now_berlin.date()

    before_today = None    # most recent entry strictly before today
    today_trade_pnls = []  # pnl_amount for today's real trade settlements only
    for entry in history:
        dt = _to_berlin(entry.get("ts", ""))
        if dt is None:
            continue
        if dt.date() < today:
            if before_today is None or dt > _to_berlin(before_today.get("ts", "")):
                before_today = entry
        elif dt.date() == today and entry.get("pnl_amount") is not None:
            today_trade_pnls.append(float(entry["pnl_amount"]))

    balance_start_of_day = float(before_today["balance"]) if before_today else None
    pct_change_today = (
        round((balance - balance_start_of_day) / balance_start_of_day * 100, 3)
        if balance_start_of_day else None
    )

    wins_amount_today   = round(sum(p for p in today_trade_pnls if p > 0), 2)
    losses_amount_today = round(-sum(p for p in today_trade_pnls if p < 0), 2)   # positive magnitude
    pnl_today = round(sum(today_trade_pnls), 2) if today_trade_pnls else 0.0

    return {
        "balance": balance,
        "balance_start_of_day": balance_start_of_day,
        "pct_change_today": pct_change_today,
        "pnl_today": pnl_today,
        "wins_amount_today": wins_amount_today,
        "losses_amount_today": losses_amount_today,
        "trades_closed_today": len(today_trade_pnls),
    }


def apply_realized_pnl(pnl_amount: float, meta: dict = None, *, conn=None) -> dict:
    """
    Records one trade's realized currency P&L in balance_history (for the
    Performance page's balance-over-time chart) and returns the resulting
    effective balance. Called once, right when a trade actually closes (see
    performance.py's TradeLog._settle_account_balance) -- NOT on every price
    tick, so a trade that's merely unrealized-in-profit never moves the real
    account balance, only its own eventual close does.

    Note: this trade's realized_pnl_amount is written onto the trade record
    itself by the caller AFTER this returns (see _settle_account_balance's
    docstring), so the trades table doesn't yet include it when load_account_config()
    (and its _sum_realized_pnl() call) runs a few lines below -- pnl_amount is
    therefore added explicitly here on top of the freshly-computed balance,
    rather than trusting a stored running total. Once the caller saves the
    trade, the trades table and the computed balance are back in agreement, so
    every subsequent load recomputes the exact same figure independently --
    nothing here is a drifting increment that could ever get out of sync.

    `meta` (e.g. {"trade_id":..., "ticker":..., "status":...}) is merged
    into the history entry so it's traceable back to the trade that caused
    it. Returns the account config dict with "balance" reflecting this
    trade's settlement (already saved to disk).

    v189 D3.2: with ``conn`` this runs inside the closing transaction. It first
    locks the account config row, so two closes committing at once compute
    their balance points one after the other (the second sees the first's
    saved trade), and a rollback removes the point together with the close.
    """
    if conn is not None:
        from swingbot.core.db.repositories.account import CONFIG_KEY, account_repo
        account_repo().get_for_update(CONFIG_KEY, conn=conn)
    config = load_account_config(**_with_conn(conn))
    new_balance = round(float(config.get("balance", 0)) + pnl_amount, 2)
    config["balance"] = new_balance
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "balance": new_balance,
        "pnl_amount": round(pnl_amount, 2),
    }
    if meta:
        entry.update(meta)
    _append_balance_history(config, entry)
    save_account_config(config, **_with_conn(conn))
    return config


def _sizing_distance(entry: float, stop_distance: float, gap_floor_pct: float | None) -> float:
    """v183: the per-share distance the risk budget is divided by --
    the stop distance, or entry x gap_floor_pct% when that is wider."""
    if gap_floor_pct is None:
        return stop_distance
    return max(stop_distance, entry * float(gap_floor_pct) / 100.0)


def _gap_fields(shares: float, uncut_shares: float, sizing_distance: float,
                gap_floor_pct: float | None, *, basis_for_figures: float | None = None) -> dict:
    """v183: the gap keys of a floored sizing; {} without a floor, so every
    stop-only result keeps today's exact key set. gap_sized is true only
    when the floor actually lowered the final share count. v187 supplies
    the settled basis for money figures without attributing other cuts to gaps."""
    if gap_floor_pct is None:
        return {}
    basis = shares if basis_for_figures is None else basis_for_figures
    return {"gap_risk_amount": round(basis * sizing_distance, 2),
            "gap_sized": round(shares, 2) < round(uncut_shares, 2),
            "gap_floor_pct": float(gap_floor_pct)}


_EDGE_SIZING_MODES = ("kelly", "vol_target", "min_of_all")


def _edge_risk_pct(mode: str, risk_pct: float, strategy_stats, ticker_atr_pct,
                   open_positions) -> tuple[float, str]:
    """Resolve edge modes to risk_pct; a missing estimator does not participate."""
    if mode not in _EDGE_SIZING_MODES:
        return risk_pct, mode
    from swingbot.core.edge import sizing as edge_sizing
    kelly = vol = None
    if mode in ("kelly", "min_of_all") and strategy_stats:
        kelly = edge_sizing.kelly_risk_pct(strategy_stats)
    if mode in ("vol_target", "min_of_all") and ticker_atr_pct:
        vol = edge_sizing.vol_target_risk_pct(
            ticker_atr_pct, app_config.PORTFOLIO_TARGET_DAILY_VOL_PCT, open_positions)
    return edge_sizing.effective_risk_pct(risk_pct, kelly_risk=kelly, vol_risk=vol), "risk_pct"


def _uncut_size_caps(shares: float, entry: float, stop_distance: float, balance: float,
                     max_position_pct: float, max_value_abs: float, max_risk_abs: float) -> float:
    """The stop-only comparison for v183's gap_sized flag, with the original caps."""
    shares = min(shares, (balance * max_position_pct / 100.0) / entry)
    if max_value_abs > 0:
        shares = min(shares, max_value_abs / entry)
    if max_risk_abs > 0 and stop_distance > 0:
        shares = min(shares, max_risk_abs / stop_distance)
    return shares


def _apply_size_caps(raw_shares: float, position_value: float, entry: float, stop_distance: float,
                     balance: float, max_position_pct: float, max_value_abs: float,
                     max_risk_abs: float, *, sizing_distance: float | None = None) -> tuple[float, bool]:
    """Apply the existing caps in order, preserving the mode's original position_value.

    v183's gap floor only changes the absolute-risk divisor, never the zero-stop guard.
    """
    capped = False
    max_position_value = balance * max_position_pct / 100.0
    if position_value > max_position_value:
        raw_shares = max_position_value / entry
        capped = True
    if max_value_abs > 0 and raw_shares > max_value_abs / entry:
        raw_shares = max_value_abs / entry
        capped = True
    if max_risk_abs > 0 and stop_distance > 0:
        distance = stop_distance if sizing_distance is None else sizing_distance
        max_shares_for_risk = max_risk_abs / distance
        if raw_shares > max_shares_for_risk:
            raw_shares = max_shares_for_risk
            capped = True
    return raw_shares, capped


# Relative slack on the 2% ceiling, so a config sitting exactly at
# RISK_CEILING_PCT is not reported as capped because of float noise.
_RISK_TOLERANCE = 1e-9


def _risk_limit(balance: float) -> float:
    return balance * RISK_CEILING_PCT / 100.0


def _cap_to_risk_ceiling(raw_shares: float, stop_distance: float, balance: float) -> tuple[float, bool]:
    """Shares cut so shares x stop_distance <= RISK_CEILING_PCT of balance, in
    both sizing modes (v187 D2); (shares, capped). No stop risk, no cut."""
    if stop_distance <= 0:
        return raw_shares, False
    limit = _risk_limit(balance)
    if raw_shares * stop_distance > limit * (1 + _RISK_TOLERANCE):
        return limit / stop_distance, True
    return raw_shares, False


def _settle_shares(raw_shares: float, stop_distance: float, balance: float) -> tuple[float, float]:
    """(basis_for_figures, reported_shares). Today's round(raw, 2), unless the
    rounded figure would breach the ceiling: then floored to 2 decimals and the
    floored count is also the basis for risk_amount / position_value."""
    rounded = round(raw_shares, 2)
    if stop_distance > 0 and rounded * stop_distance > _risk_limit(balance) * (1 + _RISK_TOLERANCE):
        floored = math.floor(raw_shares * 100) / 100
        return floored, floored
    return raw_shares, rounded


def _sizing_inputs_finite(balance: float, entry: float, stop_loss: float, ticker: str | None) -> bool:
    """Refuse non-finite inputs, including overflow of an otherwise finite price pair."""
    stop_distance = entry - stop_loss
    if all(math.isfinite(x) for x in (balance, entry, stop_loss, stop_distance)):
        return True
    log.warning("sizing: ticker=%s non-finite input (balance=%r entry=%r stop_loss=%r "
                "stop_distance=%r); alert left unsized", ticker or "?", balance, entry, stop_loss, stop_distance)
    return False


def _usable_risk_pct(stored: float, effective: float, ticker: str | None) -> float | None:
    """Refuse corrupt stored/effective risk and clamp oversized risk; throttles stay silent."""
    name = ticker or "?"
    if not math.isfinite(stored) or stored <= 0:
        log.warning("sizing: ticker=%s stored risk_pct=%r is not a positive finite number; alert left unsized",
                    name, stored)
        return None
    if not math.isfinite(effective):
        log.warning("sizing: ticker=%s effective risk_pct=%r (stored %r) is not finite; alert left unsized",
                    name, effective, stored)
        return None
    if effective <= 0:
        return None
    if effective > RISK_CEILING_PCT:
        log.warning("sizing: ticker=%s risk_pct=%r (stored %r) is above the %s%% hard cap; sized at %s%%",
                    name, effective, stored, RISK_CEILING_PCT, RISK_CEILING_PCT)
        return RISK_CEILING_PCT
    return effective


def compute_position_size(entry: float, stop_loss: float, account_cfg: dict = None,
                          *, strategy_stats: dict = None, ticker_atr_pct: float = None,
                          open_positions: int = 0, gap_floor_pct: float | None = None,
                          ticker: str | None = None) -> dict | None:
    """
    Position sizing -- see this module's docstring for the two modes
    (account_cfg["sizing_mode"]: "risk_pct" or "account_pct").

    Four caps are applied, in order, and the TIGHTEST one wins:
      1. max_position_pct  -- position_value never exceeds this % of balance.
      2. MAX_POSITION_VALUE_ABSOLUTE -- position_value never exceeds this
         many currency units, full stop, regardless of balance or any %
         setting. This is what actually guarantees "every trade costs at
         most $X" -- a %-only cap silently stops guaranteeing that the
         moment the balance changes (0.1% of 1,000,000 is 1,000, but 0.1%
         of 10,000,000 is 10,000), which is exactly the drift that made
         unrealized P&L balloon into the thousands even after the % knobs
         were tuned down.
      3. MAX_RISK_AMOUNT_ABSOLUTE -- the REAL risk (final shares x stop
         distance) never exceeds this many currency units either, again
         regardless of mode/%/balance.
      4. RISK_CEILING_PCT (v187) -- in BOTH modes, the real risk (final
         shares x stop distance) never exceeds this % of balance; shares
         are floored instead of rounded when rounding would breach it.

    v183 gap_floor_pct (shorts only, passed by planning.gap_sizing): the
    risk budget and the MAX_RISK_AMOUNT_ABSOLUTE cap divide by
    max(stop distance, entry x gap_floor_pct%) instead of the stop
    distance, so shares can only shrink. risk_amount stays shares x STOP
    distance; the result adds gap_risk_amount, gap_sized, gap_floor_pct.
    None (every other caller) -> today's result, key for key.

    Once every cap is applied, `risk_amount` and `position_value` are ALWAYS
    recomputed from the final (possibly capped) share count -- never left
    as a pre-cap "intended" number -- so what's displayed is always what
    would actually happen if this trade were stopped out, not a theoretical
    figure the real position was never actually sized at.

    Returns None when balance <= 0, entry <= 0, an input or final share count
    is non-finite, or (risk_pct mode only) stop distance is zero or risk is
    unusable. Stored risk must be positive and finite; effective risk must
    be finite and positive. Effective risk above RISK_CEILING_PCT is clamped
    to it. Invalid values and clamps log a sizing: warning naming ticker;
    deliberate nonpositive effective risk remains a silent throttle.

    Return dict keys:
        shares          -- suggested whole/fractional share count
        risk_amount     -- REAL currency at risk if stop-loss is hit
        position_value  -- REAL total capital deployed (shares x entry)
        capped          -- True if any cap (%, or either absolute) reduced shares
        balance         -- account balance used in calculation
        risk_pct        -- risk % used (risk_pct mode)
        position_pct    -- account allocation % used (account_pct mode)
        max_position_pct -- position size cap % used
        max_position_value_absolute -- absolute position cap used (currency)
        max_risk_amount_absolute    -- absolute risk cap used (currency)
        mode            -- "risk_pct" or "account_pct", whichever was used
    """
    if account_cfg is None:
        account_cfg = load_account_config()

    balance = float(account_cfg.get("balance", 0))
    stored_risk_pct = float(account_cfg.get("risk_pct", 1.0))
    position_pct = float(account_cfg.get("position_pct", app_config.POSITION_SIZE_PCT_OF_ACCOUNT))
    max_position_pct = float(account_cfg.get("max_position_pct", app_config.MAX_POSITION_SIZE_PCT))
    max_position_value_absolute = float(account_cfg.get(
        "max_position_value_absolute", app_config.MAX_POSITION_VALUE_ABSOLUTE))
    max_risk_amount_absolute = float(account_cfg.get(
        "max_risk_amount_absolute", app_config.MAX_RISK_AMOUNT_ABSOLUTE))
    risk_pct, mode = _edge_risk_pct(account_cfg.get("sizing_mode", "risk_pct"), stored_risk_pct,
                                    strategy_stats, ticker_atr_pct, open_positions)

    # Opex size reduction, applied after the edge estimators so it composes
    # with kelly/vol_target rather than being overwritten by them. BOTH modes
    # are scaled: account_pct never reads risk_pct, so scaling only that one
    # would silently exempt every account_pct user.
    _opex_size_mult = opex.size_mult()
    if _opex_size_mult != 1.0:
        risk_pct *= _opex_size_mult
        position_pct *= _opex_size_mult

    if balance <= 0 or entry <= 0:
        return None
    if not _sizing_inputs_finite(balance, entry, stop_loss, ticker):
        return None

    stop_distance = abs(entry - stop_loss)
    sizing_distance = _sizing_distance(entry, stop_distance, gap_floor_pct)   # v183

    if mode == "account_pct":
        # Fixed allocation: the position is always exactly position_pct% of
        # the account, independent of how far away the stop sits.
        position_value = balance * position_pct / 100.0
        raw_shares = position_value / entry
        uncut_shares = raw_shares                                              # v183
    else:
        mode = "risk_pct"   # normalize anything unrecognized to the documented default
        if stop_distance <= 0:
            return None
        risk_pct = _usable_risk_pct(stored_risk_pct, risk_pct, ticker)
        if risk_pct is None:
            return None
        risk_amount = balance * risk_pct / 100.0
        raw_shares = risk_amount / sizing_distance                             # v183 (was / stop_distance)
        uncut_shares = risk_amount / stop_distance                             # v183
        position_value = raw_shares * entry

    uncut_shares = _uncut_size_caps(
        uncut_shares, entry, stop_distance, balance, max_position_pct,
        max_position_value_absolute, max_risk_amount_absolute)
    raw_shares, capped = _apply_size_caps(
        raw_shares, position_value, entry, stop_distance, balance,
        max_position_pct, max_position_value_absolute, max_risk_amount_absolute,
        sizing_distance=sizing_distance)
    gap_comparison_shares = raw_shares  # Keep the gap flag independent of later safety cuts.
    # The 2% ceiling binds last, in both modes, and on the RETURNED figure.
    raw_shares, ceiling_capped = _cap_to_risk_ceiling(raw_shares, stop_distance, balance)
    capped |= ceiling_capped
    if not math.isfinite(raw_shares):
        log.warning("sizing: ticker=%s share count %r is not finite; alert left unsized", ticker or "?", raw_shares)
        return None
    basis, shares = _settle_shares(raw_shares, stop_distance, balance)

    # Always the REAL figures for the final (possibly capped) share count --
    # never a pre-cap "intended" number -- so what's shown is always what
    # this trade would actually do to the account.
    position_value = basis * entry
    risk_amount = basis * stop_distance

    result = {
        "shares":           shares,
        "risk_amount":      round(risk_amount, 2),
        "position_value":   round(position_value, 2),
        "capped":           capped,
        "balance":          balance,
        "risk_pct":         risk_pct,
        "position_pct":     position_pct,
        "max_position_pct": max_position_pct,
        "max_position_value_absolute": max_position_value_absolute,
        "max_risk_amount_absolute":    max_risk_amount_absolute,
        "mode":             mode,
    }
    result.update(_gap_fields(gap_comparison_shares, uncut_shares, sizing_distance, gap_floor_pct,
                              basis_for_figures=basis))   # v183
    return result


@dataclass
class UnrealizedPnL:
    current_price: float
    pct_change: float           # positive = in profit, negative = in loss, relative to entry
    distance_to_sl_pct: float   # how close (in %) current price is to the stop-loss
    distance_to_tp_pct: float   # how close (in %) current price is to the recommended TP


def compute_unrealized_pnl(entry: float, stop_loss: float, take_profit: float, direction: str,
                            current_price: float) -> UnrealizedPnL:
    """Mark-to-market % P/L for a still-open paper trade, given the current market price."""
    if entry <= 0:
        return UnrealizedPnL(current_price=current_price, pct_change=0.0,
                             distance_to_sl_pct=0.0, distance_to_tp_pct=0.0)

    is_bull = direction == "bullish"
    sign = 1 if is_bull else -1
    pct_change = (current_price - entry) / entry * sign * 100

    distance_to_sl_pct = abs(current_price - stop_loss) / current_price * 100 if current_price else 0.0
    distance_to_tp_pct = abs(take_profit - current_price) / current_price * 100 if current_price else 0.0

    return UnrealizedPnL(
        current_price=round(current_price, 4),
        pct_change=round(pct_change, 2),
        distance_to_sl_pct=round(distance_to_sl_pct, 2),
        distance_to_tp_pct=round(distance_to_tp_pct, 2),
    )
