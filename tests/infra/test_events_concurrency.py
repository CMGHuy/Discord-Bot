"""v261: four processes x 500 appends to one daily file give 2000 whole lines.

Linux only: an O_APPEND write under 4000 bytes to a local filesystem lands whole
there; Windows gives no such guarantee and the dev box would flake (spec § Writer)."""
import collections
import datetime as dt
import json
import multiprocessing
import sys

import pytest

from swingbot.core.infra import events

pytestmark = pytest.mark.skipif(sys.platform != "linux",
                                reason="O_APPEND atomicity is a Linux local-filesystem guarantee")

WED = dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc)

def _writer(args):
    events_dir, worker = args
    for n in range(500):
        events.record("error", {"logger": f"w{worker}", "exc_type": "E",
                                "message": f"{n}:" + "x" * 3000},
                      container="bot", events_dir=events_dir, now=WED, scan_id=None)

def test_four_processes_append_2000_parseable_lines(tmp_path):
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        pool.map(_writer, [(str(tmp_path), w) for w in range(4)])
    raw = (tmp_path / "events-2026-12-02.jsonl").read_bytes().splitlines()
    lines = [json.loads(r) for r in raw]
    assert len(lines) == 2000
    assert collections.Counter(l["logger"] for l in lines) == {f"w{w}": 500 for w in range(4)}
    assert not any(l.get("truncated") for l in lines)
