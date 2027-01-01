"""v276: the alert-event.v1 envelope, its wire bytes, the parity digest and the
shadow log (spec § The envelope; index Global Constraints)."""
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

from swingbot.commands.scanning import kafka_envelope as env
from swingbot.commands.scanning.prepared_posts import PreparedPost, nonce_for
from swingbot.core.infra import alert_contracts

AT = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
CHANNEL = 123456789012345678          # past 2**53: must travel as a string
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


def _view(components=None):
    rows = components or [{"type": 1, "components": [
        {"type": 2, "style": 1, "label": "Took it", "custom_id": "plan:took:p-1"}]}]
    return SimpleNamespace(to_components=lambda: rows)


def _post(role="single", channel_id=CHANNEL, **kwargs):
    kwargs.setdefault("embed", discord.Embed(title="AAPL"))
    attachment_path = kwargs.pop("attachment_path", None)
    return PreparedPost(role=role, channel=SimpleNamespace(), channel_id=channel_id,
                        kwargs=kwargs, attachment_path=attachment_path)


def _event(kind="alert", **payload):
    base = {"plan_id": "p-1", "analysed_at": AT.timestamp() - 30} if kind == "alert" else {}
    return {"event_id": "e-1", "kind": kind, "queued_at": (AT - timedelta(seconds=5)).isoformat(),
            "payload": {**base, **payload}, "lease_token": "tok"}


def _envelope(event=None, phase="single", posts=None, **kw):
    return env.build_envelope(event or _event(), phase,
                              posts or [_post("mirror"), _post("full")],
                              lease_token="tok", deadline=AT + timedelta(seconds=20),
                              handed_off_at=AT, **kw)


def test_the_topic_and_size_constants():
    assert (env.TOPIC_ALERTS, env.TOPIC_RESULTS, env.TOPIC_PLAN_EVENTS) == (
        "alerts.v1", "delivery-results.v1", "plan-events.v1")
    assert env.OVERSIZE_BYTES == 1_992_294
    assert env.SHADOW_LOG == "logs/alert_dispatcher_shadow.jsonl"


def test_a_plain_post_on_the_wire():
    embed = discord.Embed(title="AAPL", description="long 101.5")
    wire = env.post_to_wire(_post(embed=embed, content="AAPL long"), event_id="e-1")
    assert wire == {
        "role": "single", "channel_id": "123456789012345678", "content": "AAPL long",
        "embeds": [embed.to_dict()], "components": None, "flags": 0, "attachment": None,
        "nonce": hashlib.sha1(b"e-1:single").hexdigest()[:25],
        "already_posted_message_id": None}
    assert wire["nonce"] == nonce_for("e-1", "single")


def test_silent_view_and_chart_become_flags_components_and_attachment(tmp_path):
    chart = tmp_path / "AAPL_chart.png"
    chart.write_bytes(PNG)
    post = _post("full", silent=True, view=_view(), attachment_path=str(chart),
                 file=discord.File(str(chart), filename="AAPL_chart.png"))
    wire = env.post_to_wire(post, event_id="e-1")
    assert wire["flags"] == 4096
    assert wire["components"] == _view().to_components()
    assert wire["attachment"] == {"filename": "AAPL_chart.png",
                                  "png_base64": base64.b64encode(PNG).decode("ascii")}
    assert wire["nonce"] != nonce_for("e-1", "mirror")


def test_an_audible_post_and_a_list_of_embeds():
    embeds = [discord.Embed(title="A"), discord.Embed(title="B")]
    wire = env.post_to_wire(_post(embed=None, embeds=embeds, silent=False), event_id="e-2")
    assert wire["flags"] == 0
    assert wire["embeds"] == [e.to_dict() for e in embeds]


def test_a_prepared_chart_with_only_a_path_is_attached(tmp_path):
    """The real prepared shape: `attachment_path` set, no `file` kwarg."""
    chart = tmp_path / "AAPL_chart.png"
    chart.write_bytes(PNG)
    wire = env.post_to_wire(_post("full", attachment_path=str(chart)), event_id="e-1")
    assert wire["attachment"] == {"filename": "AAPL_chart.png",
                                  "png_base64": base64.b64encode(PNG).decode("ascii")}


@pytest.mark.parametrize("kwargs, error", [
    ({"allowed_mentions": object()}, "unsupported_send_kwarg:allowed_mentions"),
    ({"nonce": "x"}, "unsupported_send_kwarg:nonce"),
    ({"file": SimpleNamespace(filename="c.png")}, "attachment_path_missing"),
])
def test_a_send_the_wire_cannot_carry_fails_loudly(kwargs, error):
    with pytest.raises(ValueError, match=error):
        env.post_to_wire(_post(**kwargs), event_id="e-1")


def test_an_alert_envelope_matches_the_schema_and_carries_every_field():
    doc = _envelope()
    alert_contracts.validate("alert-event.v1", doc)
    assert doc["schema_version"] == 1 and doc["kind"] == "alert" and doc["plan_id"] == "p-1"
    assert doc["lease_token"] == "tok" and doc["shadow"] is False and doc["phase"] == "single"
    assert doc["handed_off_at"] == "2026-12-16T10:00:00+00:00"
    assert doc["deadline"] == "2026-12-16T10:00:20+00:00"
    assert doc["queued_at"] == "2026-12-16T09:59:55+00:00"
    assert doc["analysed_at"] == "2026-12-16T09:59:30+00:00"
    assert [p["role"] for p in doc["posts"]] == ["mirror", "full"]
    assert len({p["nonce"] for p in doc["posts"]}) == 2


def test_a_status_notice_has_no_plan_and_is_keyed_by_kind():
    doc = _envelope(_event("market_shock"), posts=[_post()])
    assert doc["plan_id"] is None and doc["analysed_at"] is None
    assert env.record_key(doc) == "market_shock"
    assert env.record_key(_envelope()) == "p-1"


def test_an_already_posted_mirror_is_echoed_as_a_string():
    mirror = PreparedPost(role="mirror", channel=SimpleNamespace(), channel_id=CHANNEL,
                          kwargs={"embed": discord.Embed(title="AAPL")},
                          already_posted_message_id="998877665544332211")
    doc = _envelope(posts=[mirror, _post("full")])
    assert doc["posts"][0]["already_posted_message_id"] == "998877665544332211"


@pytest.mark.parametrize("phase, posts, error", [
    ("two_phase", 1, "invalid_phase"),
    ("single", 0, "invalid_post_count"),
    ("single", 4, "invalid_post_count"),
])
def test_a_bad_phase_or_post_count_is_refused(phase, posts, error):
    with pytest.raises(ValueError, match=error):
        env.build_envelope(_event(), phase, [_post()] * posts, lease_token="tok",
                           deadline=AT + timedelta(seconds=20), handed_off_at=AT)


def test_a_naive_timestamp_is_refused():
    with pytest.raises(ValueError, match="naive_timestamp"):
        env.build_envelope(_event(), "single", [_post()], lease_token="tok",
                           deadline=datetime(2026, 12, 16, 10, 0, 20), handed_off_at=AT)


def test_encode_is_canonical_utf8():
    value = env.encode({"b": 1, "a": "⚠ Delayed"})
    assert value == '{"a":"⚠ Delayed","b":1}'.encode("utf-8")
    assert env.encode(_envelope()) == env.encode(json.loads(env.encode(_envelope())))


def test_the_oversize_boundary():
    assert not env.is_oversize(b"x" * 1_992_293)
    assert env.is_oversize(b"x" * 1_992_294)


def test_the_digest_covers_what_discord_receives_and_nothing_else(tmp_path):
    chart = tmp_path / "c.png"
    chart.write_bytes(PNG)
    wire = env.post_to_wire(_post("full", silent=True, attachment_path=str(chart),
                                  file=discord.File(str(chart), filename="c.png")),
                            event_id="e-1")
    expected = hashlib.sha256(env.encode({
        "attachment": {"filename": "c.png", "sha256": hashlib.sha256(PNG).hexdigest()},
        "components": None, "content": None, "embeds": wire["embeds"], "flags": 4096,
    })).hexdigest()
    assert env.post_digest(wire) == expected
    moved = {**wire, "channel_id": "1", "nonce": "f" * 25, "role": "single"}
    assert env.post_digest(moved) == expected
    assert env.post_digest({**wire, "flags": 0}) != expected


def test_shadow_copy_rewrites_every_channel_and_leaves_the_original():
    live = _envelope()
    shadow = env.shadow_copy(live, "555000111")
    assert shadow["shadow"] is True
    assert {p["channel_id"] for p in shadow["posts"]} == {"555000111"}
    assert live["shadow"] is False
    assert {p["channel_id"] for p in live["posts"]} == {"123456789012345678"}
    alert_contracts.validate("alert-event.v1", shadow)


@pytest.mark.parametrize("channel", ["", "  ", "abc"])
def test_shadow_copy_refuses_a_missing_or_bad_channel(channel):
    with pytest.raises(ValueError, match="invalid_shadow_channel"):
        env.shadow_copy(_envelope(), channel)


def test_the_shadow_log_appends_one_line_per_call(tmp_path):
    path = tmp_path / "logs" / "shadow.jsonl"
    env.append_shadow_log({"type": "shadow_sent", "event_id": "e-1"}, str(path))
    env.append_shadow_log({"type": "shadow_result", "event_id": "e-1"}, str(path))
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [line["type"] for line in lines] == ["shadow_sent", "shadow_result"]


def test_an_unwritable_shadow_log_never_raises(tmp_path, caplog):
    env.append_shadow_log({"type": "shadow_sent"}, str(tmp_path))   # a directory
    assert "not written" in caplog.text


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_a_number_json_does_not_have_is_refused(value):
    with pytest.raises(ValueError):
        env.encode({"price": value})
