"""v267 V267-26: the one-shot verdict script -- pending writes nothing, a decided
verdict appends one ledger row, and a second append is refused."""
import json

import pytest

from scripts.reports import rth_cf_verdict as script
from swingbot.core.db.repositories import plan_rth_cf
from swingbot.core.planning import plan_store
from tests.analytics.test_rth_pairs import _closed, _pair, _row


def _decided(verdict, ci_low, ci_high):
    return {"verdict": verdict, "n": 100, "mean_diff": -0.46, "ci_low": ci_low, "ci_high": ci_high,
            "seed": 42, "resamples": 10_000, "weeks": 9, "plan_ids": ["p007", "p003"],
            "window": {"first": "2026-12-09T21:30:00+00:00", "last": "2026-12-13T21:30:00+00:00"}}


@pytest.mark.parametrize("verdict,lo,hi,expected", [("off", -0.7, -0.2, "FAIL"),
                                                    ("stay", 0.1, 0.6, "PASS"),
                                                    ("stay", -0.3, 0.4, "INCONCLUSIVE")])
def test_the_ledger_verdict_mapping(verdict, lo, hi, expected):
    row = script.ledger_row(_decided(verdict, lo, hi), today="2027-03-01")
    assert (row["id"], row["verdict"], row["instrument"], row["n"], row["p"]) == \
        ("v267-23h-vs-rth-verdict", expected, "v2", 100, None)
    assert "seed 42" in row["hypothesis"] and "2026-12-09" in row["hypothesis"]
    assert ", 9 weeks, " in row["hypothesis"]


def test_the_ledger_row_names_the_judged_plans_in_decision_order():
    row = script.ledger_row(_decided("off", -0.7, -0.2), today="2027-03-01")
    assert row["hypothesis"].endswith("plans p007,p003")


def test_a_pending_result_has_no_ledger_row():
    assert script.ledger_row({"verdict": "pending", "eligible": 40}, today="2027-03-01") is None


def test_load_pairs_joins_the_plan_store_to_the_counterfactual_rows(monkeypatch):
    class Store:
        def all(self):
            return [_closed("A", -1.6)]

    class Repo:
        def rows(self):
            return [_row("A", -1.07)]

    monkeypatch.setattr(plan_store, "PlanStore", Store)
    monkeypatch.setattr(plan_rth_cf, "plan_rth_cf_repo", Repo)
    [pair] = script.load_pairs()
    assert (pair.plan_id, pair.live_r, pair.cf_r) == ("A", -1.6, -1.07)


def test_pending_append_writes_nothing(monkeypatch, tmp_path, capsys):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(script, "load_pairs", lambda: [_pair(i, -0.5) for i in range(10)])
    assert script.main(["--append", "--ledger", str(ledger)]) == 1
    assert not ledger.exists()
    assert "pending: 10 of 100 eligible pairs; nothing written" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["--append"]])
def test_it_prints_how_many_pairs_were_left_out_as_unpriced(monkeypatch, tmp_path, capsys, argv):
    unpriced = [_pair(i, 0.0, live_r=None) for i in range(3)]
    monkeypatch.setattr(script, "load_pairs", lambda: unpriced + [_pair(9, -0.5)])
    script.main([*argv, "--ledger", str(tmp_path / "ledger.jsonl")])
    assert "unpriced: 3 pairs left out (closed with no exit price)" in capsys.readouterr().err


def test_a_decided_verdict_is_appended_once_and_a_rerun_is_refused(monkeypatch, tmp_path, capsys):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(script, "load_pairs",
                        lambda: [_pair(i, -0.5 + 0.02 * (i % 5)) for i in range(100)])
    assert script.main(["--append", "--ledger", str(ledger)]) == 0
    [row] = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert row["verdict"] == "FAIL" and row["n"] == 100
    assert ", 25 weeks, " in row["hypothesis"]
    assert row["hypothesis"].endswith("plans " + ",".join(f"p{i:03d}" for i in range(100)))
    assert script.main(["--append", "--ledger", str(ledger)]) == 2
    assert len(ledger.read_text().splitlines()) == 1
    assert "refused:" in capsys.readouterr().err


def test_without_append_it_prints_the_report(monkeypatch, capsys):
    monkeypatch.setattr(script, "load_pairs", lambda: [])
    assert script.main([]) == 0
    body = json.loads(capsys.readouterr().out)
    assert set(body) == {"summary", "decisive"} and body["decisive"]["verdict"] == "pending"
