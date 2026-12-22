"""v276: today's Discord sends and hooks, frozen before the prepare/send split."""
import os

import pytest

from swingbot.commands.scanning import alerts, prepared_posts
from swingbot.core.infra.lifecycle_events import KINDS
from tests.commands import delivery_capture as cap


def test_the_golden_covers_every_case():
    if os.environ.get(cap.WRITE_ENV) == "1":
        cap.write_golden()
    assert sorted(cap.golden()) == sorted(cap.CASES)


def test_every_lifecycle_kind_has_a_case():
    assert set(cap.LIFECYCLE_CASES) == set(KINDS) - {"alert"}


@pytest.mark.parametrize("case", cap.CASES)
def test_sends_and_hooks_match_the_golden(case, monkeypatch):
    assert cap.run_case(case, monkeypatch) == cap.golden()[case]


@pytest.mark.parametrize("case", ["two_phase", "market_shock"])
def test_the_capture_is_deterministic(case, monkeypatch):
    assert cap.run_case(case, monkeypatch) == cap.run_case(case, monkeypatch)


def test_two_phase_posts_the_mirror_first_and_the_full_alert_silent(monkeypatch):
    cap.run_case("two_phase", monkeypatch)
    roles = [role for role, _ in cap.LAST_SENDS]
    assert roles == ["simple", "main"]
    full = cap.LAST_SENDS[1][1]
    assert full["silent"] is True
    assert full["file"]["filename"] == "AAPL_2w.png"
    assert full["view"]                                      # the plan buttons ride along
    assert all("nonce" not in sent for _, sent in cap.LAST_SENDS)


def test_no_simple_channel_on_the_trades_channel_is_still_silent(monkeypatch):
    cap.run_case("two_phase_no_simple_channel", monkeypatch)
    assert [(role, sent["silent"]) for role, sent in cap.LAST_SENDS] == [("main", True)]


def test_a_full_alert_that_loses_its_silence_fails_the_golden(monkeypatch):
    original = alerts.prepare_alert_post

    def loud(send_to, embed, chart_path, plan, mirrored, *rest, **kwargs):
        return original(send_to, embed, chart_path, plan, False, *rest, **kwargs)

    monkeypatch.setattr(alerts, "prepare_alert_post", loud)
    trace = cap.run_case("two_phase", monkeypatch)
    expected = cap.golden()["two_phase"]
    assert trace != expected
    assert [e for e in trace if e[:2] == ["send", "main"]] != [
        e for e in expected if e[:2] == ["send", "main"]]


def test_posting_the_full_alert_before_the_mirror_fails_the_golden(monkeypatch):
    original_post, pending = alerts._post_alert, []

    async def late_mirror(simple_channel, simple_embed, plan):
        pending.append(alerts.prepare_mirror(simple_channel, simple_embed, plan))
        return True

    async def post_then_mirror(*args, **kwargs):
        ref = await original_post(*args, **kwargs)
        for post in pending:
            sent = await prepared_posts.send_post(post)
            await post.after(sent.ref, sent.acked_at)
        return ref

    monkeypatch.setattr(alerts, "_mirror", late_mirror)
    monkeypatch.setattr(alerts, "_post_alert", post_then_mirror)
    trace = cap.run_case("two_phase", monkeypatch)
    assert [e[1] for e in trace if e[0] == "send"] == ["main", "simple"]
    assert trace != cap.golden()["two_phase"]
