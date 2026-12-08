"""v140 screen_idea.py: universe, per-ticker pipeline, CLI, one shot per idea."""
import functools
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "backtest"))

import screen_idea  # noqa: E402

from swingbot.core.backtesting.screen import forward, null, race, trail, verdict  # noqa: E402
from swingbot.core.backtesting.screen.ideas import IDEAS  # noqa: E402
from tests.backtesting.screen.helpers import random_walk  # noqa: E402

pytestmark = pytest.mark.usefixtures("screen_null_v1")   # v230: these pin the v1 null

ALWAYS = [("2000-01-01", "9999-12-31")]


@pytest.fixture(autouse=True)
def fast_bootstrap(monkeypatch):
    """500 week resamples instead of 10,000: same code path, test-speed."""
    monkeypatch.setattr(screen_idea.verdict, "decide",
                        functools.partial(verdict.decide, n_resamples=500))


def _write_csv(path, df):
    df.rename_axis("Date").to_csv(path)


@pytest.mark.invariant
def test_load_frame_never_returns_a_bar_after_the_window(tmp_path):
    df = random_walk(2700)                      # 2010-01-04 .. mid 2020
    messy = pd.concat([df, df.iloc[[5]]])       # a duplicated date
    messy.iloc[10, messy.columns.get_loc("Close")] = np.nan
    _write_csv(tmp_path / "AAA.csv", messy)
    out = screen_idea.load_frame(tmp_path / "AAA.csv")
    assert out.index.max() <= pd.Timestamp("2019-12-31")
    assert out.index.is_monotonic_increasing and not out.index.duplicated().any()
    assert not out.isna().any().any()
    assert list(out.columns) == ["Open", "High", "Low", "Close", "Volume"]


def test_load_frame_is_none_when_nothing_falls_in_the_window(tmp_path):
    _write_csv(tmp_path / "LATE.csv", random_walk(30, start="2021-01-04"))
    assert screen_idea.load_frame(tmp_path / "LATE.csv") is None


def test_load_universe_splits_cached_from_missing(tmp_path):
    membership = tmp_path / "membership.csv"
    membership.write_text(
        "ticker,start_date,end_date\nAAA,2000-01-01,\nBBB,2012-01-01,2015-01-01\n"
        "CCC,2021-01-01,\nBRK.B,2005-01-01,\n", encoding="utf-8")
    cache = tmp_path / "cache"
    cache.mkdir()
    for ticker in ("AAA", "BRK-B", "CCC"):
        _write_csv(cache / f"{ticker}.csv", random_walk(10))
    uni = screen_idea.load_universe(cache, membership)
    assert uni.members == ["AAA", "BBB", "BRK-B"]       # CCC joined after 2019
    assert uni.cached == ["AAA", "BRK-B"]
    assert uni.missing == ["BBB"]


def test_load_universe_refuses_an_absent_membership_file(tmp_path):
    with pytest.raises(ValueError):
        screen_idea.load_universe(tmp_path, tmp_path / "absent.csv")


def test_screen_ticker_accounts_for_every_raw_event():
    df = random_walk(2600)
    idea = IDEAS["turn_of_month"]
    raw = int(idea.events(df).sum())
    out = screen_idea.screen_ticker(idea, "AAA", df, ALWAYS)
    assert set(out.counters) == set(screen_idea.COUNTER_ORDER)
    assert sum(out.counters.values()) + len(out.events) == raw
    assert out.counters["dropped_warmup"] > 0         # no SMA200 for ~10 months
    assert out.events and set(out.excess) == set(forward.HORIZONS)
    assert all(row["exit_date"] >= row["entry_date"] for row in out.events)


def test_events_before_2011_count_as_warmup_not_events():
    df = random_walk(2600)
    out = screen_idea.screen_ticker(IDEAS["turn_of_month"], "AAA", df, ALWAYS)
    assert min(row["entry_date"] for row in out.events) >= screen_idea.EVENT_START


def test_a_ticker_that_was_never_a_member_keeps_no_event():
    df = random_walk(2600)
    idea = IDEAS["turn_of_month"]
    out = screen_idea.screen_ticker(idea, "AAA", df, [])
    assert out.events == []
    assert out.counters["dropped_nonmember"] == int(idea.events(df).sum())


def test_rank_frame_holds_only_member_and_warm_bars():
    df = random_walk(2600)
    idea = IDEAS["turn_of_month"]
    spans = [("2014-01-01", "2016-01-01")]
    rank = screen_idea.screen_ticker(idea, "AAA", df, spans).rank
    assert len(rank) and set(rank["year"]) <= {2014, 2015}
    assert {"year", "event"} | {f"fwd_{h}" for h in forward.HORIZONS} <= set(rank.columns)


def test_screen_ticker_passes_raw_events_to_the_null(monkeypatch):
    seen = {}
    real = null.matched_null

    def spy(df, event_pos, eligible, *args, **kwargs):
        seen["eligible"] = eligible
        return real(df, event_pos, eligible, *args, **kwargs)

    monkeypatch.setattr(null, "matched_null", spy)
    df = random_walk(2600)
    idea = IDEAS["turn_of_month"]
    raw = idea.events(df).to_numpy()
    screen_idea.screen_ticker(idea, "AAA", df, ALWAYS)
    assert raw.any() and not seen["eligible"][raw].any()


def test_screen_ticker_is_deterministic():
    df = random_walk(2600)
    idea = IDEAS["turn_of_month"]
    a = screen_idea.screen_ticker(idea, "AAA", df, ALWAYS)
    b = screen_idea.screen_ticker(idea, "AAA", df, ALWAYS)
    assert a.events == b.events


@pytest.mark.invariant
def test_screen_reads_no_2020_bar_end_to_end(tmp_path):
    _write_csv(tmp_path / "AAA.csv", random_walk(2700))        # runs into 2020
    uni = screen_idea.Universe(intervals={"AAA": ALWAYS}, members=["AAA"],
                               cached=["AAA"], missing=[])
    screens, skipped = screen_idea.screen_universe(
        IDEAS["turn_of_month"], uni, tmp_path, out=lambda *a, **k: None)
    rows = screens[0].events
    assert rows and max(row["exit_date"] for row in rows) <= "2019-12-31"
    assert screens[0].rank["year"].max() <= 2019
    assert skipped == Counter()


from swingbot.core.backtesting.instrument import stats  # noqa: E402


def _universe_fixture(tmp_path, tickers=("AAA", "BBB")):
    cache = tmp_path / "cache"
    cache.mkdir()
    for seed, ticker in enumerate(tickers, start=1):
        _write_csv(cache / f"{ticker}.csv", random_walk(2700, seed=seed))
    membership = tmp_path / "membership.csv"
    membership.write_text("ticker,start_date,end_date\n"
                          + "".join(f"{t},2000-01-01,\n" for t in tickers)
                          + "ZZZ,2005-01-01,2016-01-01\n", encoding="utf-8")
    return cache, membership


def _argv(tmp_path, cache, membership, *extra, idea="turn_of_month"):
    return ["--idea", idea, "--cache-dir", str(cache), "--membership", str(membership),
            "--ledger", str(tmp_path / "ledger.jsonl"),
            "--results-dir", str(tmp_path / "results"), "--date", "2026-10-09", *extra]


def test_a_run_writes_the_results_doc_and_one_ledger_row(tmp_path):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership)) == 0
    doc = tmp_path / "results" / "2026-10-09-screen-turn_of_month.md"
    text = doc.read_text(encoding="utf-8")
    rows = stats.load_ledger(tmp_path / "ledger.jsonl")
    assert [row["id"] for row in rows] == ["screen-turn_of_month"]
    assert rows[0]["instrument"] == "screen-v1"
    assert rows[0]["verdict"] == "SCREEN-UNDERPOWERED"   # two tickers cannot reach N = 300
    assert rows[0]["record"].endswith("2026-10-09-screen-turn_of_month.md")
    for needle in ("SCREEN-UNDERPOWERED", "dropped_nonmember", "dropped_warmup",
                   "dropped_window", "skipped_overlap", "dropped_no_match",
                   "missing from the cache", "ZZZ", "Mean R_event", "mean R_null",
                   "## Per year", "## Forward drift", "Spearman", "gap_stop",
                   "timeout", "BH q"):
        assert needle in text, needle


def test_second_run_of_a_ledgered_idea_is_refused_and_changes_nothing(tmp_path, capsys):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership)) == 0
    ledger = tmp_path / "ledger.jsonl"
    doc = tmp_path / "results" / "2026-10-09-screen-turn_of_month.md"
    before = (ledger.read_bytes(), doc.read_bytes())
    capsys.readouterr()
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--date", "2026-10-10")) == 2
    assert "one shot per idea" in capsys.readouterr().err
    assert (ledger.read_bytes(), doc.read_bytes()) == before
    assert not (tmp_path / "results" / "2026-10-10-screen-turn_of_month.md").exists()


def test_dry_run_of_a_ledgered_idea_is_refused(tmp_path):
    stats.append_ledger_row(
        {"id": "screen-turn_of_month", "date": "2026-10-09", "hypothesis": "x",
         "instrument": "screen-v1", "n": 1, "exp_r": 0.0, "p": 0.5,
         "verdict": "SCREEN-FAIL", "record": "docs/x.md"},
        path=tmp_path / "ledger.jsonl")
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--dry-run")) == 2


def test_refuses_a_window_end_after_2019(tmp_path, capsys):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--end", "2020-01-02")) == 2
    assert "never reads 2020+" in capsys.readouterr().err
    assert not (tmp_path / "ledger.jsonl").exists()


def test_tickers_without_dry_run_is_refused(tmp_path):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--tickers", "AAA")) == 2
    assert not (tmp_path / "ledger.jsonl").exists()


def test_dry_run_prints_the_doc_and_writes_nothing(tmp_path, capsys):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--dry-run",
                                  "--tickers", "AAA")) == 0
    assert "# v140 screen: `turn_of_month`" in capsys.readouterr().out
    assert not (tmp_path / "ledger.jsonl").exists()
    assert not (tmp_path / "results").exists()


def test_an_unknown_idea_is_an_argparse_error():
    with pytest.raises(SystemExit):
        screen_idea.main(["--idea", "nope"])


def test_ledger_row_validates_and_rounds():
    v = verdict.Verdict("SCREEN-FAIL", 412, 0.031234567, -0.01, 0.07, 0.2345678,
                        6, {}, {})
    row = screen_idea.ledger_row(IDEAS["gap_volume"], v,
                                 "docs/superpowers/results/x.md", "2026-10-09")
    stats.validate_ledger_row(row)
    assert row["id"] == "screen-gap_volume" and row["instrument"] == "screen-v1"
    assert row["exp_r"] == 0.0312 and row["p"] == 0.2346 and row["n"] == 412


def test_summarise_pairs_each_event_with_its_null_mean():
    empty_rank = pd.DataFrame(columns=["year", "event"]
                              + [f"fwd_{h}" for h in forward.HORIZONS])
    screen = screen_idea.TickerScreen(
        ticker="AAA", counters=Counter(dropped_window=2),
        events=[{"ticker": "AAA", "entry_date": "2012-03-01", "exit_date": "2012-03-05",
                 "r_event": 1.0, "r_null": 0.25, "outcome": "target"},
                {"ticker": "AAA", "entry_date": "2013-04-01", "exit_date": "2013-04-02",
                 "r_event": -1.0, "r_null": -0.5, "outcome": "stop"}],
        null_outcomes=Counter(timeout=30),
        excess={h: [0.5] for h in forward.HORIZONS}, rank=empty_rank)
    out = screen_idea.summarise([screen], Counter(empty_frame=1))
    assert out["verdict"].n == 2
    assert out["verdict"].delta_exp_r == pytest.approx((0.75 - 0.5) / 2)
    assert out["mean_r_event"] == 0.0 and out["mean_r_null"] == pytest.approx(-0.125)
    assert out["counters"]["dropped_window"] == 2 and out["skipped"]["empty_frame"] == 1
    assert out["event_outcomes"] == Counter(target=1, stop=1)
    assert out["drift"][5] == (1, 0.5) and out["rank"] == {}


@pytest.mark.parametrize("flag,value", [("--start", "2013-01-01"), ("--end", "2015-12-31")])
def test_a_non_registered_window_is_refused_on_a_real_run(tmp_path, capsys, flag, value):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, flag, value)) == 2
    assert "pre-registered window" in capsys.readouterr().err
    assert not (tmp_path / "ledger.jsonl").exists()
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize("flag,value", [("--start", "2013-01-01"), ("--end", "2015-12-31")])
def test_a_non_registered_window_is_allowed_with_dry_run(tmp_path, flag, value):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--dry-run", "--tickers",
                                  "AAA", flag, value)) == 0
    assert not (tmp_path / "ledger.jsonl").exists()


def test_results_doc_states_the_event_start_and_year_rule(tmp_path, capsys):
    cache, membership = _universe_fixture(tmp_path)
    screen_idea.main(_argv(tmp_path, cache, membership, "--dry-run", "--tickers", "AAA"))
    out = capsys.readouterr().out
    assert (f"events count from {screen_idea.EVENT_START}" in out
            and f"{verdict.MIN_POSITIVE_YEARS} of {len(verdict.YEARS)} calendar years" in out)


# --- v163: a fixed idea's results doc and ledger row stay byte-identical ---

from swingbot.core.backtesting.screen import race  # noqa: E402


def _fixed_doc_inputs():
    """A hand-built fixed-idea summary: every section of the doc renders and
    nothing depends on a bootstrap or a cache."""
    idea = IDEAS["gap_volume"]
    per_year = {year: (40 + year - 2011, 0.01 * (year - 2015)) for year in verdict.YEARS}
    v = verdict.Verdict("SCREEN-FAIL", 412, 0.031234567, -0.01, 0.07, 0.2345678, 4,
                        per_year, {"exp_r": False, "ci": False, "years": False, "n": True})
    summary = {
        "verdict": v,
        "counters": Counter(dropped_nonmember=7, dropped_warmup=11, dropped_window=2,
                            skipped_overlap=5, dropped_no_match=1),
        "skipped": Counter(empty_frame=1),
        "event_outcomes": Counter(gap_stop=12, stop=200, target=150, timeout=50),
        "null_outcomes": Counter(gap_stop=200, gap_target=40, stop=4000, target=2900,
                                 timeout=1100),
        "mean_r_event": 0.1234567, "mean_r_null": 0.0921,
        "drift": {5: (412, 0.05), 10: (412, -0.02), 20: (410, None), 60: (0, None)},
        "rank": {5: {2011: 0.01, 2012: -0.03}, 10: {2011: None, 2012: 0.02}},
    }
    universe = screen_idea.Universe(intervals={}, members=["AAA", "BBB", "ZZZ"],
                                    cached=["AAA", "BBB"], missing=["ZZZ"])
    run = {"ledger_id": "screen-gap_volume", "q": 0.1234, "date": "2026-10-09",
           "start": "2010-01-01", "end": "2019-12-31", "slippage_bps": 5.0,
           "commission": 0.02}
    return idea, summary, universe, run


# Rendered on main @ 7fcccfed (screen code == 316c57e9), before v163. Never edit.
FIXED_DOC = (
    '# v140 screen: `gap_volume` -> SCREEN-FAIL\n'
    '\n'
    '**Ledger id:** `screen-gap_volume` (instrument `screen-v1`); BH q = 0.1234 across the ledger (reported, never gating).\n'
    '\n'
    '**Run:** 2026-10-09; window 2010-01-01..2019-12-31; events count from 2011-01-01 (earlier bars only prime the indicators); the year rule is 7 of 9 calendar years (2011-2019); `python scripts/backtest/screen_idea.py --idea gap_volume`; null K = 20, seed 42 per (idea, ticker); bootstrap 10,000 week resamples, seed 42.\n'
    '\n'
    '**Trigger:** open >= prior close + 1.0 x prior ATR14, volume >= 2 x the 50-bar mean volume ending the prior bar, close >= open (earnings/news gap drift; volume as the news proxy); params gap_atr=1.0, atr_n=14, volume_mult=2.0, volume_window=50; time cap 20 bars; long only.\n'
    '\n'
    '**Trade:** entry next open; stop 1.5 x ATR14; target 3.0 x ATR14; a gap through either level fills at the open; stop first on a bar touching both; costs 5.0 bps a side + 0.0200R commission.\n'
    '\n'
    '**Spec:** `docs/superpowers/specs/implemented/2026-10-08-v140-idea-screen-design.md`\n'
    '\n'
    '## Universe and counters\n'
    '\n'
    '| | count |\n'
    '|---|---|\n'
    '| point-in-time S&P 500 members in the window | 3 |\n'
    '| cached and screened | 2 |\n'
    '| missing from the cache (survivorship that remains) | 1 |\n'
    '| cached but empty inside the window | 1 |\n'
    '| raw events | 438 |\n'
    '| `dropped_nonmember` | 7 |\n'
    '| `dropped_warmup` | 11 |\n'
    '| `dropped_window` | 2 |\n'
    '| `skipped_overlap` | 5 |\n'
    '| `dropped_no_match` | 1 |\n'
    '| **kept events (N)** | **412** |\n'
    '\n'
    'PIT members missing from the cache: ZZZ.\n'
    '\n'
    '## Verdict: SCREEN-FAIL\n'
    '\n'
    '| Clause | Measured | Rule | Holds |\n'
    '|---|---|---|---|\n'
    '| ΔExpR = mean(R_event − mean R_null) | +0.0312R | ≥ +0.10R | **no** |\n'
    '| lower 95% bound, week-clustered bootstrap | -0.0100R (upper +0.0700R) | > 0 | **no** |\n'
    '| years with mean(d) > 0 | 4 of 9 | ≥ 7 | **no** |\n'
    '| kept events N | 412 | ≥ 300 | yes |\n'
    '\n'
    'One-sided bootstrap p (share of resamples ≤ 0): 0.2346. N < 300 is `SCREEN-UNDERPOWERED` whatever the other clauses say.\n'
    '\n'
    '## Both arms\n'
    '\n'
    "Mean R_event +0.1235R; mean R_null (each event's null mean, averaged) +0.0921R. Both after costs.\n"
    '\n'
    '| Exit | event arm | null arm |\n'
    '|---|---|---|\n'
    '| gap_stop | 12 (2.9%) | 200 (2.4%) |\n'
    '| gap_target | 0 (0.0%) | 40 (0.5%) |\n'
    '| stop | 200 (48.5%) | 4000 (48.5%) |\n'
    '| target | 150 (36.4%) | 2900 (35.2%) |\n'
    '| timeout | 50 (12.1%) | 1100 (13.3%) |\n'
    '\n'
    '## Per year\n'
    '\n'
    '| Year | N | mean(d) |\n'
    '|---|---|---|\n'
    '| 2011 | 40 | -0.0400R |\n'
    '| 2012 | 41 | -0.0300R |\n'
    '| 2013 | 42 | -0.0200R |\n'
    '| 2014 | 43 | -0.0100R |\n'
    '| 2015 | 44 | +0.0000R |\n'
    '| 2016 | 45 | +0.0100R |\n'
    '| 2017 | 46 | +0.0200R |\n'
    '| 2018 | 47 | +0.0300R |\n'
    '| 2019 | 48 | +0.0400R |\n'
    '\n'
    '## Forward drift (reported, never gating)\n'
    '\n'
    'Mean excess forward return in ATR14 units from the signal close, event minus its matched null.\n'
    '\n'
    '| h (bars) | events | mean excess (ATR) |\n'
    '|---|---|---|\n'
    '| 5 | 412 | +0.0500 |\n'
    '| 10 | 412 | -0.0200 |\n'
    '| 20 | 410 | n/a |\n'
    '| 60 | 0 | n/a |\n'
    '\n'
    'Spearman rank correlation, raw event indicator vs h-bar forward return, member and warm bars pooled across tickers per year:\n'
    '\n'
    '| Year | h=5 | h=10 |\n'
    '|---|---|---|\n'
    '| 2011 | +0.0100 | n/a |\n'
    '| 2012 | -0.0300 | +0.0200 |\n'
)

FIXED_HYPOTHESIS = (
    'gap_volume: open >= prior close + 1.0 x prior ATR14, volume >= 2 x the 50-bar mean volume ending the prior bar'
    ', close >= open; fixed 1.5/3.0 ATR race vs K=20 matched null, cap 20, PIT S&P 500 2010-2019, after costs (v140 screen)')


@pytest.mark.invariant
def test_a_fixed_idea_renders_its_results_doc_byte_identical_to_v140():
    idea, summary, universe, run = _fixed_doc_inputs()
    assert idea.race_shape == "fixed"
    assert screen_idea.render_results(idea, summary, universe, run) == FIXED_DOC


def test_a_fixed_idea_ledger_row_is_unchanged():
    idea, summary, _, _ = _fixed_doc_inputs()
    row = screen_idea.ledger_row(idea, summary["verdict"], "docs/x.md", "2026-10-09")
    stats.validate_ledger_row(row)
    assert row == {"id": "screen-gap_volume", "date": "2026-10-09",
                   "hypothesis": FIXED_HYPOTHESIS, "instrument": "screen-v1",
                   "n": 412, "exp_r": 0.0312, "p": 0.2346,
                   "verdict": "SCREEN-FAIL", "record": "docs/x.md",
                   "data_source": "yfinance"}


def test_mix_lists_one_cell_per_outcome_of_the_shape():
    fixed = screen_idea._mix(Counter(stop=3, target=1), race.SHAPE_OUTCOMES["fixed"])
    assert fixed == ["0 (0.0%)", "0 (0.0%)", "3 (75.0%)", "1 (25.0%)", "0 (0.0%)"]
    assert screen_idea._mix(Counter(), race.SHAPE_OUTCOMES["trail"]) == ["0"] * 5


def test_render_arms_lists_only_the_shape_outcomes():
    summary = {"mean_r_event": 0.5, "mean_r_null": 0.1,
               "event_outcomes": Counter(trail=2, gap_trail=1, stop=1),
               "null_outcomes": Counter(timeout=4)}
    rows = [line for line in screen_idea._render_arms(summary, race.SHAPE_OUTCOMES["trail"])
            if line.startswith("| ") and not line.startswith("| Exit")]
    assert [row.split(" | ")[0][2:] for row in rows] == [
        "gap_stop", "stop", "gap_trail", "trail", "timeout"]
    fixed = screen_idea._render_arms(summary, race.SHAPE_OUTCOMES["fixed"])
    assert not any("trail" in line for line in fixed)


# --- v163: the idea's shape reaches the race; trail-only timeout and stress data

from swingbot.core.backtesting.screen import race as race_mod  # noqa: E402
from swingbot.core.backtesting.screen.ideas import Idea  # noqa: E402


def _trail_probe(cap=60):
    """turn_of_month's trigger raced under the trail shape; never registered."""
    return Idea(name="trail_probe", events=IDEAS["turn_of_month"].events,
                time_cap_bars=cap, race_shape="trail", summary="probe", source="test")


def test_base_slippage_reads_config_only_when_none(monkeypatch):
    monkeypatch.setattr(screen_idea.config, "SLIPPAGE_BPS", 7.0, raising=False)
    assert screen_idea.base_slippage(None) == 7.0
    assert screen_idea.base_slippage(3.0) == 3.0
    assert screen_idea.base_slippage(0.0) == 0.0
    assert screen_idea.STRESS_SLIPPAGE_FACTOR == 2


def test_screen_ticker_passes_the_idea_shape_to_book_and_null(monkeypatch):
    shapes = {"book": [], "null": []}
    real_book, real_null = race_mod.run_book, null.matched_null

    def book_spy(*args, **kwargs):
        shapes["book"].append(kwargs.get("shape"))
        return real_book(*args, **kwargs)

    def null_spy(*args, **kwargs):
        shapes["null"].append(kwargs.get("shape"))
        return real_null(*args, **kwargs)

    monkeypatch.setattr(race_mod, "run_book", book_spy)
    monkeypatch.setattr(null, "matched_null", null_spy)
    df = random_walk(2600)
    screen_idea.screen_ticker(IDEAS["turn_of_month"], "AAA", df, ALWAYS)
    assert shapes == {"book": ["fixed"], "null": ["fixed"]}
    shapes["book"].clear()
    shapes["null"].clear()
    screen_idea.screen_ticker(_trail_probe(), "AAA", df, ALWAYS)
    # the base book, then the 2 x slippage re-race
    assert shapes == {"book": ["trail", "trail"], "null": ["trail", "trail"]}


def test_a_fixed_idea_carries_no_trail_only_data():
    out = screen_idea.screen_ticker(IDEAS["turn_of_month"], "AAA", random_walk(2600), ALWAYS)
    assert out.null_timeout_r == [] and out.stressed is None


def test_a_trail_idea_races_only_trail_outcomes():
    out = screen_idea.screen_ticker(_trail_probe(), "AAA", random_walk(2600), ALWAYS)
    allowed = set(race_mod.SHAPE_OUTCOMES["trail"])
    assert out.events
    assert {row["outcome"] for row in out.events} <= allowed
    assert set(out.null_outcomes) <= allowed
    assert "target" not in out.null_outcomes and "gap_target" not in out.null_outcomes


def test_trail_null_timeout_r_is_every_null_timeout():
    out = screen_idea.screen_ticker(_trail_probe(), "AAA", random_walk(2600), ALWAYS)
    assert out.null_outcomes["timeout"] > 0
    assert len(out.null_timeout_r) == out.null_outcomes["timeout"]
    assert all(np.isfinite(out.null_timeout_r))


def test_stressed_rows_equal_a_rerun_at_twice_the_slippage():
    df = random_walk(2600)
    idea = _trail_probe()
    base = screen_idea.screen_ticker(idea, "AAA", df, ALWAYS, slippage_bps=5.0, commission=0.0)
    double = screen_idea.screen_ticker(idea, "AAA", df, ALWAYS, slippage_bps=10.0, commission=0.0)
    assert base.stressed == [{"entry_date": r["entry_date"], "r_event": r["r_event"],
                              "r_null": r["r_null"]} for r in double.events]
    assert [r["entry_date"] for r in base.stressed] == [r["entry_date"] for r in base.events]
    assert all(s["r_event"] < r["r_event"] for s, r in zip(base.stressed, base.events))


def _screen(events, null_outcomes, *, null_timeout_r=(), stressed=None):
    empty_rank = pd.DataFrame(columns=["year", "event"]
                              + [f"fwd_{h}" for h in forward.HORIZONS])
    return screen_idea.TickerScreen(
        ticker="AAA", counters=Counter(), events=events,
        null_outcomes=Counter(null_outcomes),
        excess={h: [] for h in forward.HORIZONS}, rank=empty_rank,
        null_timeout_r=list(null_timeout_r), stressed=stressed)


def _row(day, r_event, r_null, outcome):
    return {"ticker": "AAA", "entry_date": day, "exit_date": day,
            "r_event": r_event, "r_null": r_null, "outcome": outcome}


def test_summarise_reports_timeouts_per_book():
    rows = [_row("2012-03-01", 2.0, 0.5, "timeout"), _row("2012-04-02", -1.0, 0.0, "stop"),
            _row("2013-05-01", 4.0, 0.5, "timeout"), _row("2013-06-03", 1.5, 0.5, "trail")]
    screen = _screen(rows, {"timeout": 2, "trail": 5, "stop": 3}, null_timeout_r=[0.5, 1.5])
    out = screen_idea.summarise([screen])
    assert out["timeouts"]["event"] == (2, 0.5, pytest.approx(3.0))
    assert out["timeouts"]["null"] == (2, 0.2, pytest.approx(1.0))


def test_summarise_timeouts_and_stress_are_empty_for_an_empty_book():
    out = screen_idea.summarise([_screen([], {})])
    assert out["timeouts"] == {"event": (0, None, None), "null": (0, None, None)}
    assert out["stress"] is None


def test_summarise_stress_verdict_pools_only_stressed_rows():
    rows = [_row("2012-03-01", 2.0, 0.5, "timeout"), _row("2013-04-02", -1.0, 0.0, "stop")]
    stressed = [{"entry_date": "2012-03-01", "r_event": 1.9, "r_null": 0.45},
                {"entry_date": "2013-04-02", "r_event": -1.1, "r_null": -0.05}]
    trail = _screen(rows, {"timeout": 1}, null_timeout_r=[0.3], stressed=stressed)
    fixed = _screen([_row("2014-01-02", 1.0, 0.0, "target")], {"target": 1})
    out = screen_idea.summarise([trail, fixed])
    assert out["stress"].n == 2
    assert out["stress"].delta_exp_r == pytest.approx(((1.9 - 0.45) + (-1.1 + 0.05)) / 2)
    assert screen_idea.summarise([fixed])["stress"] is None


# --- v163: trail rendering

from swingbot.core.backtesting.screen import trail as trail_mod  # noqa: E402

RUN_INFO = {"ledger_id": "screen-trail_probe", "q": None, "date": "2026-10-15",
            "start": screen_idea.WINDOW_START, "end": screen_idea.WINDOW_END,
            "slippage_bps": 5.0, "commission": 0.02}


def _trail_render_inputs():
    rows = [_row("2012-03-01", 2.0, 0.5, "timeout"), _row("2013-04-02", -1.0, 0.0, "stop"),
            _row("2014-05-01", 1.2, 0.1, "trail"), _row("2015-06-01", 0.4, -0.2, "gap_trail")]
    stressed = [{"entry_date": r["entry_date"], "r_event": r["r_event"] - 0.05,
                 "r_null": r["r_null"] - 0.04} for r in rows]       # every d falls by 0.01
    screen = _screen(rows, {"timeout": 3, "trail": 9, "stop": 6, "gap_stop": 1, "gap_trail": 1},
                     null_timeout_r=[0.2, 0.4, 0.9], stressed=stressed)
    screen.counters.update(skipped_overlap=7)
    universe = screen_idea.Universe(intervals={}, members=["AAA"], cached=["AAA"], missing=[])
    return screen_idea.summarise([screen]), universe


def test_fixed_trade_line_is_unchanged():
    assert screen_idea._render_trade(IDEAS["turn_of_month"], RUN_INFO) == (
        "**Trade:** entry next open; stop 1.5 x ATR14; target 3.0 x ATR14; a gap "
        "through either level fills at the open; stop first on a bar touching both; "
        "costs 5.0 bps a side + 0.0200R commission.")


def test_trail_trade_line_names_the_trail_and_no_target():
    line = screen_idea._render_trade(_trail_probe(), RUN_INFO)
    assert line.startswith("**Trade:** entry next open; initial stop 1.5 x ATR14")
    assert "no target" in line and "chandelier" in line
    assert f"{trail_mod.TRAIL_ATR} x ATR14[t]" in line
    assert "60 bars" in line and "initial 1R" in line
    assert line.endswith("costs 5.0 bps a side + 0.0200R commission.")
    assert "chandelier" in screen_idea.__doc__


def test_trail_doc_has_the_trail_section_and_only_trail_exits():
    summary, universe = _trail_render_inputs()
    doc = screen_idea.render_results(_trail_probe(), summary, universe, RUN_INFO)
    assert (doc.index("## Both arms") < doc.index("## Trail race (reported, never gating)")
            < doc.index("## Per year"))
    for name in race_mod.SHAPE_OUTCOMES["trail"]:
        assert f"| {name} |" in doc, name
    assert "| target |" not in doc and "| gap_target |" not in doc
    assert "(`skipped_overlap`) = 7" in doc
    assert "| races | 4 | 20 |" in doc
    assert "| timeouts (share) | 1 (25.0%) | 3 (15.0%) |" in doc
    assert "| mean timeout R, after costs | +2.0000R | +0.5000R |" in doc
    assert "At 10.0 bps a side (2 x slippage, both fills)" in doc
    assert "change vs the base book -0.0100R" in doc
    assert "no target" in doc


def test_a_fixed_doc_has_no_trail_section_and_no_trail_rows():
    summary, universe = _trail_render_inputs()
    doc = screen_idea.render_results(IDEAS["turn_of_month"], summary, universe, RUN_INFO)
    assert "## Trail race" not in doc
    assert "| gap_trail |" not in doc and "| trail |" not in doc
    assert "| target |" in doc


def test_the_stress_line_says_so_when_there_are_no_stressed_pairs():
    summary, universe = _trail_render_inputs()
    summary["stress"] = None
    lines = screen_idea._render_trail(summary, RUN_INFO)
    assert lines[0] == "## Trail race (reported, never gating)"
    assert lines[-1] == "At 10.0 bps a side (2 x slippage): no stressed pairs."


def test_trail_hypothesis_names_the_shape_and_cap():
    idea = _trail_probe()
    text = screen_idea.hypothesis(idea)
    assert "chandelier 3.0 ATR trail race, initial stop 1.5 ATR, cap 60" in text
    assert "fixed" not in text
    v = verdict.Verdict("SCREEN-FAIL", 412, 0.03, -0.01, 0.07, 0.2, 6, {}, {})
    row = screen_idea.ledger_row(idea, v, "docs/superpowers/results/x.md", "2026-10-15")
    stats.validate_ledger_row(row)
    assert row["hypothesis"] == text


def test_fixed_hypothesis_is_unchanged():
    idea = IDEAS["gap_volume"]
    assert screen_idea.hypothesis(idea) == (
        f"gap_volume: {idea.summary}; fixed 1.5/3.0 ATR race vs K=20 matched null, "
        "cap 20, PIT S&P 500 2010-2019, after costs (v140 screen)")


from swingbot.core.backtesting.screen import sides as sides_mod  # noqa: E402
from swingbot.core.edge import frictions as frictions_mod  # noqa: E402


def _short_probe(cap=20, shape="fixed"):
    """turn_of_month's trigger raced short; never registered."""
    return Idea(name="short_probe", events=IDEAS["turn_of_month"].events,
                time_cap_bars=cap, direction="short", race_shape=shape,
                summary="probe", source="test")


def test_screen_ticker_passes_the_idea_direction_to_book_and_null(monkeypatch):
    seen = {"book": [], "null": []}
    real_book, real_null = race_mod.run_book, null.matched_null

    def book_spy(*args, **kwargs):
        seen["book"].append(kwargs.get("direction"))
        return real_book(*args, **kwargs)

    def null_spy(*args, **kwargs):
        seen["null"].append(kwargs.get("direction"))
        return real_null(*args, **kwargs)

    monkeypatch.setattr(race_mod, "run_book", book_spy)
    monkeypatch.setattr(null, "matched_null", null_spy)
    df = random_walk(2600)
    screen_idea.screen_ticker(IDEAS["turn_of_month"], "AAA", df, ALWAYS)
    assert seen == {"book": ["long"], "null": ["long"]}
    seen["book"].clear()
    seen["null"].clear()
    screen_idea.screen_ticker(_short_probe(), "AAA", df, ALWAYS)
    assert seen == {"book": ["short"], "null": ["short"]}


def test_a_short_screen_reads_the_flipped_forward_return_once(monkeypatch):
    draws = []
    real = null.matched_null

    def spy(*args, **kwargs):
        out = real(*args, **kwargs)
        draws.append(out)
        return out

    monkeypatch.setattr(null, "matched_null", spy)
    df = random_walk(2600)
    out = screen_idea.screen_ticker(_short_probe(), "AAA", df, ALWAYS)
    atr = screen_idea.indicators.atr(df)
    assert draws and draws[0].event_pos.size
    for h in forward.HORIZONS:
        fwd = -forward.forward_atr(df, atr, h)
        assert out.excess[h] == forward.excess_drift(fwd, draws[0].event_pos, draws[0].groups)
    long_rank = screen_idea.screen_ticker(IDEAS["turn_of_month"], "AAA", df, ALWAYS).rank
    for h in forward.HORIZONS:
        assert np.array_equal(out.rank[f"fwd_{h}"].to_numpy(),
                              -long_rank[f"fwd_{h}"].to_numpy(), equal_nan=True)


def _count_borrow(monkeypatch):
    seen = []
    real = frictions_mod.borrow_r

    def spy(entry, risk, days):
        seen.append(int(np.size(days)))
        return real(entry, risk, days)

    monkeypatch.setattr(frictions_mod, "borrow_r", spy)
    monkeypatch.setattr(sides_mod, "borrow_r", spy, raising=False)
    return seen


def test_borrow_is_charged_once_on_the_book_and_once_on_the_null_never_on_a_long(monkeypatch):
    seen = _count_borrow(monkeypatch)
    df = random_walk(2600)
    screen_idea.screen_ticker(IDEAS["turn_of_month"], "AAA", df, ALWAYS)
    assert seen == []
    out = screen_idea.screen_ticker(_short_probe(), "AAA", df, ALWAYS)
    raced = (len(out.events) + out.counters["skipped_overlap"]
             + out.counters["dropped_no_match"])
    assert seen == [raced, sum(out.null_outcomes.values())]


def test_short_fixed_trade_line_names_the_mirror_and_the_borrow():
    assert screen_idea._render_trade(_short_probe(), RUN_INFO) == (
        "**Trade:** short; entry next open (sell); stop 1.5 x ATR14 above; target 3.0 x "
        "ATR14 below; a gap through either level fills at the open; stop first on a bar "
        "touching both; borrow 0.5% a year on calendar days held; "
        "costs 5.0 bps a side + 0.0200R commission.")


def test_short_trail_trade_line_names_the_lowest_low_and_the_borrow():
    line = screen_idea._render_trade(_short_probe(60, "trail"), RUN_INFO)
    assert line.startswith("**Trade:** short; entry next open (sell); initial stop 1.5 x "
                           "ATR14[t] above (1R); no target;")
    assert "the lower of the initial stop and the lowest low of bars t+1..j-1 plus 3.0 x ATR14[t]" in line
    assert "never raised" in line and "60 bars" in line
    assert line.endswith("borrow 0.5% a year on calendar days held; "
                         "costs 5.0 bps a side + 0.0200R commission.")


def test_short_results_header_says_short_only():
    v = verdict.Verdict("SCREEN-FAIL", 412, 0.03, -0.01, 0.07, 0.2, 6, {}, {})
    head = "\n".join(screen_idea._render_head(_short_probe(), v, RUN_INFO))
    assert "time cap 20 bars; short only." in head


def test_short_hypothesis_names_the_direction_and_validates():
    idea = _short_probe()
    text = screen_idea.hypothesis(idea)
    assert text == ("short_probe: probe; SHORT, entry next open, fixed 1.5/3.0 ATR race vs "
                    "K=20 matched null raced short, cap 20, borrow 0.5% a year, PIT S&P 500 "
                    "2010-2019, after costs (v182 short screen)")
    trail_text = screen_idea.hypothesis(_short_probe(60, "trail"))
    assert "SHORT, entry next open, chandelier 3.0 ATR trail race, initial stop 1.5 ATR" in trail_text
    v = verdict.Verdict("SCREEN-FAIL", 412, 0.03, -0.01, 0.07, 0.2, 6, {}, {})
    row = screen_idea.ledger_row(idea, v, "docs/superpowers/results/x.md", "2026-10-21")
    stats.validate_ledger_row(row)
    assert row["hypothesis"] == text


def _level_probe():
    """A short sell-stop half an ATR under the prior close, every 7th bar; never registered."""
    def levels(df):
        atr = screen_idea.indicators.atr(df)
        return df["Close"].shift(1) - 0.5 * atr.shift(1)

    def events(df):
        every = pd.Series(np.arange(len(df)) % 7 == 0, index=df.index)
        return (every & (df["Low"] < levels(df))).fillna(False)

    return Idea(name="level_probe", events=events, time_cap_bars=20, direction="short",
                entry="level", levels=levels, summary="probe", source="test")


def test_raw_levels_only_for_a_level_idea():
    df = random_walk(400)
    assert screen_idea.raw_levels(IDEAS["turn_of_month"], df) is None
    assert screen_idea.raw_levels(_short_probe(), df) is None
    probe = _level_probe()
    assert np.array_equal(screen_idea.raw_levels(probe, df),
                          probe.levels(df).to_numpy(dtype=float), equal_nan=True)


def test_event_rows_enter_on_the_event_bar_in_level_mode():
    index = pd.bdate_range("2015-01-05", periods=8)
    kept = race_mod.RaceResult(np.array([3]), np.array([5]), np.array([99.0]),
                               np.array([3.0]), np.array([0.5]), np.array([0.4]),
                               np.array(["timeout"]))
    level = screen_idea._event_rows("AAA", index, kept, [0.1], entry_offset=0)
    plain = screen_idea._event_rows("AAA", index, kept, [0.1])
    assert level[0]["entry_date"] == "2015-01-08" and plain[0]["entry_date"] == "2015-01-09"
    assert level[0]["exit_date"] == plain[0]["exit_date"] == "2015-01-12"


def test_a_level_screen_enters_on_the_event_bar():
    df = random_walk(2600)
    probe = _level_probe()
    out = screen_idea.screen_ticker(probe, "AAA", df, ALWAYS)
    assert out.events                                                  # non-vacuous
    event_days = set(df.index[probe.events(df).to_numpy()].strftime("%Y-%m-%d"))
    assert {row["entry_date"] for row in out.events} <= event_days


def test_a_level_screen_passes_levels_to_the_book_and_depth_to_the_null(monkeypatch):
    seen = {"book": [], "null": []}
    real_book, real_null = race_mod.run_book, null.matched_null

    def book_spy(*args, **kwargs):
        seen["book"].append(kwargs)
        return real_book(*args, **kwargs)

    def null_spy(*args, **kwargs):
        seen["null"].append((len(args[1]), kwargs))
        return real_null(*args, **kwargs)

    monkeypatch.setattr(race_mod, "run_book", book_spy)
    monkeypatch.setattr(null, "matched_null", null_spy)
    df = random_walk(2600)
    for idea in (IDEAS["turn_of_month"], _short_probe()):
        screen_idea.screen_ticker(idea, "AAA", df, ALWAYS)
    assert all(not ({"levels", "level_factor"} & set(kw)) for kw in seen["book"])
    assert all(not ({"depth", "level_factor"} & set(kw)) for _, kw in seen["null"])
    seen["book"].clear()
    seen["null"].clear()
    screen_idea.screen_ticker(_level_probe(), "AAA", df, ALWAYS)
    assert [kw["level_factor"] for kw in seen["book"]] == [2.0, 3.0]     # book, repriced
    assert seen["book"][0]["levels"] is not None
    for n_events, kw in seen["null"]:
        assert len(kw["depth"]) == n_events and kw["direction"] == "short"
    assert [kw["level_factor"] for _, kw in seen["null"]] == [2.0, 3.0]


def test_level_depths_slots_and_unfilled_are_reported():
    df = random_walk(2600)
    out = screen_idea.screen_ticker(_level_probe(), "AAA", df, ALWAYS)
    assert len(out.depths["event"]) == len(out.events)
    assert min(out.depths["event"]) >= 0.0
    assert len(out.depths["null"]) == sum(out.null_outcomes.values())
    assert out.null_slots > 0 and 0 <= out.null_unfilled <= out.null_slots
    plain = screen_idea.screen_ticker(_short_probe(), "AAA", df, ALWAYS)
    assert plain.depths is None and plain.repriced is None and plain.null_unfilled == 0


def test_the_repriced_book_is_the_same_events_at_three_times_slippage():
    df = random_walk(2600)
    out = screen_idea.screen_ticker(_level_probe(), "AAA", df, ALWAYS)
    assert [r["entry_date"] for r in out.repriced] == [r["entry_date"] for r in out.events]
    for at3, at2 in zip(out.repriced, out.events):
        assert at3["r_event"] < at2["r_event"] and at3["r_null"] < at2["r_null"]


def test_short_level_trade_line():
    assert screen_idea._render_trade(_level_probe(), RUN_INFO) == (
        "**Trade:** short; sell-stop resting at the level (known from bars <= t-1), placed "
        "before bar t opens, valid one bar; fills at the lower of the open and the level, "
        "entry slippage 2.0 x base; stop 1.5 x ATR14[t-1] above; target 3.0 x ATR14[t-1] "
        "below; on the fill bar only the stop counts (a high at or above it exits at the "
        "stop); from bar t+1 a gap through either level fills at the open; stop first on a "
        "bar touching both; borrow 0.5% a year on calendar days held; "
        "costs 5.0 bps a side + 0.0200R commission.")


def test_short_level_hypothesis():
    assert screen_idea.hypothesis(_level_probe()) == (
        "level_probe: probe; SHORT, sell-stop at the level, filled on the event bar, fixed "
        "1.5/3.0 ATR race vs K=20 matched null raced short, cap 20, borrow 0.5% a year, PIT "
        "S&P 500 2010-2019, after costs (v182 short screen)")


# --- v182: --count-only (outcome-blind count before the shot) -------------

CLOSE = IDEAS["range_breakdown_close"]
STOP = IDEAS["range_breakdown_stop"]


def _spy(calls, name, fn):
    def wrapped(*args, **kwargs):
        calls.setdefault(name, []).append((args, kwargs))
        return fn(*args, **kwargs)
    return wrapped


def _boom(*args, **kwargs):
    raise AssertionError("--count-only must never race")


def test_count_ticker_races_nothing_and_shares_the_real_drop_and_overlap_code(monkeypatch):
    calls = {}
    monkeypatch.setattr(race, "candidate_events", _spy(calls, "cand", race.candidate_events))
    monkeypatch.setattr(race, "non_overlapping", _spy(calls, "overlap", race.non_overlapping))
    monkeypatch.setattr(null, "draw_groups", _spy(calls, "draw", null.draw_groups))
    monkeypatch.setattr(screen_idea, "raw_events", _spy(calls, "raw", screen_idea.raw_events))
    for owner, name in ((race, "race"), (race, "run_book"), (trail, "race_trail"),
                        (null, "matched_null"), (screen_idea, "_books")):
        monkeypatch.setattr(owner, name, _boom)
    out = screen_idea.count_ticker(CLOSE, "AAA", random_walk(2700, seed=7), ALWAYS)
    assert out["raw"] > 0 and out["events"] > 0                 # non-vacuous
    assert len(calls["raw"]) == 1
    (_, cand_kwargs), = calls["cand"]
    assert cand_kwargs["entry"] == "next_open"
    (overlap_args, _), = calls["overlap"]
    np.testing.assert_array_equal(overlap_args[1], overlap_args[0] + CLOSE.time_cap_bars)
    (draw_args, draw_kwargs), = calls["draw"]
    assert draw_args[3] == null.K
    assert draw_args[4] == null.null_seed("range_breakdown_close", "AAA")
    assert draw_kwargs["direction"] == "short" and draw_kwargs["depth"] is None


def test_count_ticker_drop_counters_match_the_real_run():
    df = random_walk(2700, seed=3)
    spans = [("2012-01-01", "2016-12-31")]
    idea = IDEAS["turn_of_month"]
    real = screen_idea.screen_ticker(idea, "AAA", df, spans)
    out = screen_idea.count_ticker(idea, "AAA", df, spans)
    for key in ("dropped_nonmember", "dropped_warmup", "dropped_window"):
        assert out["counters"][key] == real.counters[key], key
    assert out["counters"]["dropped_nonmember"] > 0
    assert set(out["counters"]) == set(screen_idea.COUNTER_ORDER)
    # The full-cap bound books no more events than the real exits do.
    assert out["counters"]["skipped_overlap"] >= real.counters["skipped_overlap"]
    assert (out["events"] + out["counters"]["dropped_no_match"]
            <= len(real.events) + real.counters["dropped_no_match"])
    assert out["event_depths"] == [] and out["null_depths"] == []


def test_count_ticker_in_level_mode_reports_the_fill_depths():
    out = screen_idea.count_ticker(STOP, "AAA", random_walk(2700, seed=7), ALWAYS)
    assert out["events"] > 0
    assert len(out["event_depths"]) == out["events"]
    assert all(d >= 0.0 for d in out["event_depths"])
    assert out["null_slots"] > 0
    # V182-10: null_unfilled = slots left unfilled; one depth per filled slot.
    assert out["null_slots"] - out["null_unfilled"] == len(out["null_depths"])


def test_count_ticker_is_deterministic():
    df = random_walk(2700, seed=7)
    assert (screen_idea.count_ticker(STOP, "AAA", df, ALWAYS)
            == screen_idea.count_ticker(STOP, "AAA", df, ALWAYS))


def _counts(n, **extra):
    base = {"tickers": 2, "members": 3, "missing": 1, "skipped": Counter(),
            "counters": Counter({"dropped_warmup": 4}), "raw": n + 4, "events": n,
            "event_depths": [], "null_depths": [], "null_slots": 0, "null_unfilled": 0}
    base.update(extra)
    return base


def _count_args(idea):
    return screen_idea.build_parser().parse_args(["--idea", idea, "--count-only"])


def test_render_counts_gates_on_300_events():
    args = _count_args("range_breakdown_close")
    assert ("**Gate:** N = 300 ≥ 300: the one shot may run."
            in screen_idea.render_counts(CLOSE, _counts(300), args))
    assert ("**Gate:** N = 299 < 300: no run, no ledger row; report to the partner."
            in screen_idea.render_counts(CLOSE, _counts(299), args))


def test_render_counts_prints_check_5_for_a_level_idea_only():
    args = _count_args("range_breakdown_stop")
    assert "Check 5" not in screen_idea.render_counts(CLOSE, _counts(300), args)
    good = _counts(300, event_depths=[0.0, 0.25, 0.5],
                   null_depths=[0.0, 0.25, 0.296875, 0.5], null_slots=100, null_unfilled=20)
    text = screen_idea.render_counts(STOP, good, args)
    assert "## Check 5" in text and "**Check 5:** PASS" in text
    assert "| events | 3 | 0.125 | 0.250 | 0.375 | 33.3% |" in text
    bad = _counts(300, event_depths=[0.25], null_depths=[0.3125],
                  null_slots=100, null_unfilled=21)
    assert "**Check 5:** FAIL" in screen_idea.render_counts(STOP, bad, args)


def test_render_counts_names_no_outcome():
    text = screen_idea.render_counts(
        STOP, _counts(300, event_depths=[0.1], null_depths=[0.1], null_slots=5), _count_args(
            "range_breakdown_stop"))
    assert text.startswith("# v182 count: `range_breakdown_stop` (outcome-blind: no race, no R)")
    for word in ("ExpR", "R_event", "R_null", "SCREEN-PASS", "SCREEN-FAIL", "lower 95"):
        assert word not in text, word


def test_count_only_prints_the_counts_and_writes_nothing(tmp_path, capsys):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--count-only",
                                  idea="range_breakdown_stop")) == 0
    out = capsys.readouterr().out
    assert "# v182 count: `range_breakdown_stop`" in out
    for needle in ("| raw events |", "| dropped_warmup |", "| skipped_overlap (full-cap bound) |",
                   "| dropped_no_match |", "< 300: no run, no ledger row", "## Check 5"):
        assert needle in out, needle
    assert not (tmp_path / "ledger.jsonl").exists()
    assert not (tmp_path / "results").exists()


def test_count_only_runs_for_an_idea_already_in_the_ledger_and_changes_nothing(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    stats.append_ledger_row(
        {"id": "screen-range_breakdown_close", "date": "2026-10-09", "hypothesis": "x",
         "instrument": "screen-v1", "n": 1, "exp_r": 0.0, "p": 0.5,
         "verdict": "SCREEN-FAIL", "record": "docs/x.md"}, path=ledger)
    before = ledger.read_bytes()
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--count-only",
                                  idea="range_breakdown_close")) == 0
    assert ledger.read_bytes() == before
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize("extra, idea, needle", [
    (("--end", "2020-01-02"), "range_breakdown_close", "never reads 2020+"),
    (("--start", "2012-01-01"), "range_breakdown_close", "pre-registered window"),
    (("--tickers", "AAA"), "range_breakdown_close", "--tickers belongs to a --dry-run"),
    ((), "dollar_drop", "without context series"),
])
def test_count_only_refusals(tmp_path, capsys, extra, idea, needle):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--count-only", *extra,
                                  idea=idea)) == 2
    assert needle in capsys.readouterr().err


def test_count_only_beside_dry_run_is_an_argparse_error(tmp_path):
    cache, membership = _universe_fixture(tmp_path)
    with pytest.raises(SystemExit):
        screen_idea.main(_argv(tmp_path, cache, membership, "--count-only", "--dry-run"))


# --- v182 V182-17: short-side blocks in the results doc ---------------------

from swingbot.core.backtesting.screen import descriptive  # noqa: E402

_COSTS = {"slippage_bps": None, "commission": None}


def test_a_long_or_familyless_idea_gets_no_control_and_no_overlap():
    df = random_walk(2600)
    for idea in (IDEAS["turn_of_month"], _short_probe()):
        out = screen_idea.screen_ticker(idea, "AAA", df, ALWAYS)
        assert out.control is None and out.overlap is None, idea.name


def test_with_short_blocks_returns_a_long_summary_itself():
    df = random_walk(2600)
    out = screen_idea.screen_ticker(IDEAS["turn_of_month"], "AAA", df, ALWAYS)
    summary = screen_idea.summarise([out])
    assert screen_idea.with_short_blocks(summary, [out], IDEAS["turn_of_month"], None) is summary


def test_books_runs_once_for_a_long_idea_and_once_more_for_a_control(monkeypatch):
    calls = []
    real = screen_idea._books

    def spy(*args, **kwargs):
        calls.append(args[0].name)
        return real(*args, **kwargs)

    monkeypatch.setattr(screen_idea, "_books", spy)
    df = random_walk(2700, seed=7)
    for idea in (IDEAS["turn_of_month"], CLOSE, STOP):
        screen_idea.screen_ticker(idea, "AAA", df, ALWAYS)
    assert calls.count("turn_of_month") == 1
    assert calls.count("range_breakdown_close") == 2      # the book + the control
    assert calls.count("range_breakdown_stop") == 3       # the book + 3 x repricing + the control


def test_the_control_is_the_same_book_over_the_control_events():
    df = random_walk(2700, seed=7)
    out = screen_idea.screen_ticker(CLOSE, "AAA", df, ALWAYS)
    ctx = screen_idea.ticker_context(CLOSE, df, ALWAYS)
    flags = CLOSE.control(df).reindex(df.index, fill_value=False).to_numpy(dtype=bool)
    kept, _, draw = screen_idea._books(CLOSE, "AAA", df, {**ctx, "raw": flags}, _COSTS)
    assert out.events and out.control                                  # non-vacuous
    assert out.control == screen_idea._event_rows("AAA", df.index, kept, draw.null_mean_r)


def test_a_level_control_enters_on_its_event_bar():
    df = random_walk(2700, seed=7)
    out = screen_idea.screen_ticker(STOP, "AAA", df, ALWAYS)
    days = set(df.index[STOP.control(df).to_numpy(dtype=bool)].strftime("%Y-%m-%d"))
    assert out.control
    assert {row["entry_date"] for row in out.control} <= days


def test_overlap_counts_the_partner_raw_bars_on_member_warm_bars():
    df = random_walk(2700, seed=7)
    out = screen_idea.screen_ticker(CLOSE, "AAA", df, ALWAYS)
    ctx = screen_idea.ticker_context(CLOSE, df, ALWAYS)
    population = np.asarray(ctx["member"], dtype=bool) & np.asarray(ctx["warm"], dtype=bool)
    stop_raw = np.asarray(screen_idea.raw_events(STOP, df, None), dtype=bool)
    assert out.overlap == descriptive.event_overlap(ctx["raw"] & population,
                                                    stop_raw & population)
    # Nested by construction: a close below S is a bar whose low is below S.
    assert out.overlap["both"] == out.overlap["own"] > 0
    assert screen_idea._family_partner(CLOSE) is STOP
    assert screen_idea._family_partner(IDEAS["turn_of_month"]) is None


def test_with_short_blocks_pools_every_block_for_a_level_idea():
    df = random_walk(2700, seed=7)
    screens = [screen_idea.screen_ticker(STOP, t, df, ALWAYS) for t in ("AAA", "BBB")]
    summary = screen_idea.summarise(screens)
    spy = random_walk(2900, seed=9, start="2009-06-01")
    out = screen_idea.with_short_blocks(summary, screens, STOP, spy)
    block = out["short"]
    assert out["verdict"] is summary["verdict"]
    assert block["partner"] == "range_breakdown_close"
    assert block["overlap"] == {k: sum(s.overlap[k] for s in screens)
                                for k in ("own", "other", "both")}
    assert block["control"].n == sum(len(s.control) for s in screens)
    assert block["repriced"].n == len(summary["events"])
    assert block["regime"] == descriptive.regime_split(summary["events"],
                                                       descriptive.spy_above_200(spy))
    assert block["slots"] == (sum(s.null_slots for s in screens),
                              sum(s.null_unfilled for s in screens))
    assert block["depths"] == {
        "event": descriptive.depth_summary([d for s in screens for d in s.depths["event"]]),
        "null": descriptive.depth_summary([d for s in screens for d in s.depths["null"]])}


def test_a_next_open_short_has_no_level_blocks():
    df = random_walk(2700, seed=7)
    screens = [screen_idea.screen_ticker(CLOSE, "AAA", df, ALWAYS)]
    block = screen_idea.with_short_blocks(screen_idea.summarise(screens), screens, CLOSE,
                                          None)["short"]
    assert block["partner"] == "range_breakdown_stop" and block["control"] is not None
    assert block["regime"] is None
    assert (block["depths"], block["slots"], block["repriced"]) == (None, None, None)


def _v(delta, low, high, n=500):
    return verdict.Verdict("SCREEN-FAIL", n, delta, low, high, 0.25, 5, {}, {})


def _short_block(**extra):
    block = {"partner": "range_breakdown_stop",
             "overlap": {"own": 400, "other": 1000, "both": 400},
             "control": _v(0.0125, -0.0375, 0.0625),
             "regime": {"above": (120, 0.25), "below": (280, -0.0625), "unknown": 3},
             "depths": None, "slots": None, "repriced": None}
    block.update(extra)
    return block


SHORT_BLOCK_TEXT = [
    "## Short-side blocks (descriptive, never gating)",
    "",
    "**Event overlap** with `range_breakdown_stop` (raw event bars on member, warm bars): "
    "400 of 400 `range_breakdown_close` bars (100.0%) are also `range_breakdown_stop` bars; "
    "400 of 1000 `range_breakdown_stop` bars (40.0%) are also `range_breakdown_close` bars. "
    "Nested ideas are two looks at one hypothesis: read both results docs together "
    "(family of two, BH q above).",
    "",
    "**Trend-only control** (`control_events`: the idea's trend and first-break clauses, no "
    "range clauses; same race, same matched null): N = 500, ΔExpR +0.0125R, 95% "
    "week-clustered interval -0.0375R to +0.0625R. The idea's ΔExpR minus the control's: "
    "+0.0187R. A pass whose ΔExpR is not clearly above the control is not credited to the "
    "range.",
    "",
    "**SPY regime split** (SPY close vs its 200-day average at the last close before entry):",
    "",
    "| SPY | N | ΔExpR |",
    "|---|---|---|",
    "| above its 200-day average | 120 | +0.2500R |",
    "| below its 200-day average | 280 | -0.0625R |",
    "",
    "Events with no SPY average before entry: 3.",
]


def test_short_blocks_render_overlap_control_and_regime():
    _, summary, _, run = _fixed_doc_inputs()      # the idea's ΔExpR is 0.031234567
    summary = {**summary, "short": _short_block()}
    assert screen_idea._render_short_blocks(CLOSE, summary, run) == SHORT_BLOCK_TEXT


def test_short_blocks_render_the_level_blocks_for_a_level_idea():
    _, summary, _, run = _fixed_doc_inputs()
    block = _short_block(
        partner="range_breakdown_close", overlap=None, control=None, regime=None,
        depths={"event": descriptive.depth_summary([0.0, 0.25, 0.5]),
                "null": descriptive.depth_summary([0.0, 0.25, 0.296875, 0.5])},
        slots=(100, 20), repriced=_v(-0.0125, -0.0625, 0.0375))
    lines = screen_idea._render_short_blocks(STOP, {**summary, "short": block}, run)
    assert lines == [
        "## Short-side blocks (descriptive, never gating)",
        "",
        "**SPY regime split:** not computed (no SPY frame).",
        "",
        "**Fill depth** (ATR14[t−1] below the bar's open; 0 = a gap fill at the open):",
        "",
        "| depth (ATR14[t−1]) | n | q1 | median | q3 | gap fills |",
        "|---|---:|---:|---:|---:|---:|",
        "| events | 3 | 0.125 | 0.250 | 0.375 | 33.3% |",
        "| null fills | 4 | 0.188 | 0.273 | 0.348 | 25.0% |",
        "",
        "**Null slots:** 100; unfilled 20 (20.0%); an event with no filled null is dropped "
        "as `dropped_no_match`.",
        "",
        "**Repriced at 3.0 x base entry slippage** (15.0 bps on the entry fill, events and "
        "null): ΔExpR -0.0125R, 95% week-clustered interval -0.0625R to +0.0375R; change vs "
        "the 2.0 x book -0.0437R. Printed, never gating.",
    ]


def test_an_empty_depth_summary_renders_dashes():
    empty = descriptive.depth_summary([])
    assert screen_idea._depth_row("null fills", empty) == "| null fills | 0 | – | – | – | – |"


def test_render_results_appends_the_short_blocks_after_the_drift():
    _, summary, universe, run = _fixed_doc_inputs()
    text = screen_idea.render_results(CLOSE, {**summary, "short": _short_block()}, universe, run)
    assert "\n\n" + "\n".join(SHORT_BLOCK_TEXT) + "\n" in text
    assert text.index("## Forward drift") < text.index("## Short-side blocks")
    plain = screen_idea.render_results(CLOSE, summary, universe, run)
    assert "Short-side blocks" not in plain


def test_a_short_dry_run_prints_the_short_blocks(tmp_path, capsys):
    cache, membership = _universe_fixture(tmp_path)
    _write_csv(cache / "SPY.csv", random_walk(2900, seed=9, start="2009-06-01"))
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--dry-run",
                                  "--tickers", "AAA,BBB", idea="range_breakdown_stop")) == 0
    out = capsys.readouterr().out
    for needle in ("## Short-side blocks (descriptive, never gating)",
                   "**Event overlap** with `range_breakdown_close`",
                   "**Trend-only control**", "**SPY regime split** (", "**Fill depth**",
                   "**Null slots:**", "**Repriced at 3.0 x base entry slippage**"):
        assert needle in out, needle
    assert not (tmp_path / "results").exists()


def test_a_short_run_without_spy_is_refused_before_screening(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(screen_idea, "screen_universe", lambda *a, **k: pytest.fail("screened"))
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--dry-run", "--tickers", "AAA",
                                  idea="range_breakdown_close")) == 2
    assert "SPY regime split (v182) cannot load SPY" in capsys.readouterr().err


def test_a_long_run_needs_no_spy(tmp_path):
    cache, membership = _universe_fixture(tmp_path)
    assert screen_idea.main(_argv(tmp_path, cache, membership, "--dry-run",
                                  "--tickers", "AAA")) == 0
