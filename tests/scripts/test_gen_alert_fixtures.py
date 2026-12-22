"""v276: the cross-language fixtures (spec § Kafka topology, Fixtures): rendered
from the real renderers under a frozen clock, schema-valid, committed, drift-checked."""
import base64
import json
import subprocess

import discord
import pytest

from scripts.dev import gen_alert_fixtures as gen
from swingbot import config
from swingbot.commands.scanning import kafka_envelope
from swingbot.core.infra import alert_contracts, envelope_signing, plan_events

ENVELOPES = ("alert-full", "alert-simple", "alert-single", "bear_regime-single",
             "intraday_trend-single", "market_shock-single", "plan_transition-single",
             "trade_closed-single")
RESULTS = ("delivered", "expired", "partial", "rejected", "retryable")


@pytest.fixture(scope="module")
def files():
    return gen.render()


def _doc(files, path):
    return json.loads(files[path].decode("utf-8"))


def test_the_file_set_is_pinned(files):
    expected = ({f"alert-event/{name}.json" for name in ENVELOPES}
                | {f"plan-event/{t}.json" for t in plan_events.EVENT_TYPES}
                | {f"delivery-result/{kind}.json" for kind in RESULTS}
                | {"signed/alert-event.signed.json", "digest/posts.json"})
    assert set(files) == expected


def test_rendering_is_deterministic_and_restores_every_patch(files):
    utcnow, mode = discord.utils.utcnow, config.ALERT_DELIVERY
    assert gen.render() == files
    assert (discord.utils.utcnow, config.ALERT_DELIVERY) == (utcnow, mode)


def test_files_are_lf_utf8_json_ending_in_a_newline(files):
    for path, data in files.items():
        assert b"\r" not in data and data.endswith(b"\n"), path
        json.loads(data.decode("utf-8"))


@pytest.mark.parametrize("name", ENVELOPES)
def test_each_envelope_validates_with_its_roles(name, files):
    doc = _doc(files, f"alert-event/{name}.json")
    alert_contracts.validate("alert-event.v1", doc)
    roles = {"alert-single": ["mirror", "full"], "alert-simple": ["mirror"],
             "alert-full": ["full"]}.get(name, ["single"])
    assert [post["role"] for post in doc["posts"]] == roles
    assert doc["phase"] == name.rsplit("-", 1)[1]
    assert (doc["handed_off_at"], doc["lease_token"]) == (gen.HANDED_OFF.isoformat(),
                                                         gen.LEASE_TOKEN)
    assert len({post["nonce"] for post in doc["posts"]}) == len(doc["posts"])
    assert all(isinstance(post["channel_id"], str) and post["channel_id"].isdigit()
               for post in doc["posts"])


def test_the_full_alert_carries_the_fixed_png(files):
    full = _doc(files, "alert-event/alert-single.json")["posts"][1]
    assert full["attachment"] == {"filename": "AAPL_2w.png",
                                  "png_base64": base64.b64encode(gen.PNG_1X1).decode("ascii")}
    assert full["components"]                                  # the plan buttons travel


@pytest.mark.parametrize("type_", plan_events.EVENT_TYPES)
def test_each_plan_event_validates_and_is_named_by_its_type(type_, files):
    doc = _doc(files, f"plan-event/{type_}.json")
    alert_contracts.validate("plan-event.v1", doc)
    assert doc["type"] == type_


def test_plan_created_comes_from_the_fixture_plan(files):
    data = _doc(files, "plan-event/PlanCreated.json")["data"]
    assert (data["entry"], data["stop"], data["targets"], data["risk_r"]) == (
        187.5, 182.0, [196.0, 204.0], 5.5)


@pytest.mark.parametrize("kind", RESULTS)
def test_each_result_validates_against_the_single_envelope(kind, files):
    doc = _doc(files, f"delivery-result/{kind}.json")
    alert_contracts.validate("delivery-result.v1", doc)
    envelope = _doc(files, "alert-event/alert-single.json")
    assert (doc["kind"], doc["event_id"], doc["lease_token"]) == (
        kind, envelope["event_id"], envelope["lease_token"])
    landed = {"delivered": 2, "partial": 1}.get(kind, 0)
    assert [post["digest"] for post in doc["posts"]] == [
        kafka_envelope.post_digest(post) for post in envelope["posts"][:landed]]


def test_the_signed_fixture_verifies_with_its_secret(files):
    signed = _doc(files, "signed/alert-event.signed.json")
    value = base64.b64decode(signed["value_b64"])
    assert envelope_signing.verify(value, signed["x-sig"], [signed["secret"]])
    assert not envelope_signing.verify(value + b" ", signed["x-sig"], [signed["secret"]])
    assert signed["key_hex"] == envelope_signing.topic_key(signed["secret"]).hex()
    assert json.loads(value) == _doc(files, "alert-event/alert-single.json")
    assert value == kafka_envelope.encode(json.loads(value))


def test_every_post_digest_is_listed(files):
    pairs = _doc(files, "digest/posts.json")
    count = sum(len(_doc(files, f"alert-event/{name}.json")["posts"]) for name in ENVELOPES)
    assert len(pairs) == count
    assert all(kafka_envelope.post_digest(p["post"]) == p["digest"] for p in pairs)


def test_check_reports_a_changed_a_missing_and_a_stale_file(files, tmp_path):
    gen.write(files, root=tmp_path)
    assert gen.drift(files, root=tmp_path) == []
    (tmp_path / "plan-event" / "PlanEnded.json").write_bytes(b"{}\n")
    (tmp_path / "digest" / "posts.json").unlink()
    (tmp_path / "plan-event" / "PlanFilled.json").write_bytes(b"{}\n")
    assert gen.drift(files, root=tmp_path) == [
        "digest/posts.json", "plan-event/PlanEnded.json", "plan-event/PlanFilled.json"]
    assert gen.main(["--check", "--out", str(tmp_path)]) == 1
    assert gen.main(["--out", str(tmp_path)]) == 0
    assert not (tmp_path / "plan-event" / "PlanFilled.json").exists()
    assert gen.main(["--check", "--out", str(tmp_path)]) == 0


def test_the_committed_fixtures_are_current():
    assert gen.main(["--check"]) == 0


def test_git_never_converts_fixture_line_endings():
    out = subprocess.run(["git", "check-attr", "text", "contracts/fixtures/digest/posts.json"],
                         capture_output=True, text=True, check=True, cwd=gen.REPO).stdout
    assert out.strip().endswith("text: unset")
