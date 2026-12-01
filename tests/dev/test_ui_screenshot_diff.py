"""scripts/dev/ui_screenshot_diff.py: spec v252 §1.6, the per-region no-pixel proof."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import ui_screenshot_diff as sh  # noqa: E402


def _img(rgb=(0, 0, 0), alpha=255, size=10):
    img = np.zeros((size, size, 4), np.uint8)
    img[..., :3], img[..., 3] = rgb, alpha
    return img


@pytest.mark.parametrize("a, b, ratio", [
    (_img(), _img(), 0.0),
    (_img(), _img(rgb=(3, 3, 3)), 0.0),                # under the YIQ threshold
    (_img(alpha=0), _img(rgb=(255, 255, 255)), 0.0),   # transparent blends onto white
    (_img(size=10), _img(size=11), 1.0),               # a size change is all changed
])
def test_diff_ratio_edges(a, b, ratio):
    assert sh.diff_ratio(a, b) == ratio


def test_one_changed_pixel_in_a_hundred_is_one_percent():
    b = _img()
    b[0, 0, :3] = 255
    assert sh.diff_ratio(_img(), b) == pytest.approx(0.01)


def test_compare_dirs_flags_a_changed_and_a_missing_region(tmp_path):
    before, after = tmp_path / "b" / "s", tmp_path / "a" / "s"
    before.mkdir(parents=True)
    after.mkdir(parents=True)
    for name in ("page.png", "00-region.png", "01-region.png"):
        Image.fromarray(_img()).save(before / name)
    Image.fromarray(_img()).save(after / "page.png")
    half = _img()
    half[:5, :, :3] = 255
    Image.fromarray(half).save(after / "00-region.png")
    results = dict(sh.compare_dirs(tmp_path / "b", tmp_path / "a"))
    assert results == {"s/00-region.png": pytest.approx(0.5), "s/01-region.png": 1.0, "s/page.png": 0.0}


def _assert_states_are_well_formed(states):
    for state in states:
        assert state["routes"] and ("steps" in state or "fulfill" in state), state["name"]
        assert set(state.get("widths", [1440])) <= set(sh.SHOT_WIDTHS), state["name"]


def test_the_plan_covers_every_width_theme_and_variant():
    plan = sh.load_plan()
    shots = sh.shot_matrix(plan)
    base = [s for s in shots if s.state is None and s.variant == "base"]
    assert len(base) == len(plan["routes"]) * len(sh.SHOT_WIDTHS) * len(sh.THEMES)
    assert {s.width for s in base} == set(sh.SHOT_WIDTHS)
    assert {s.variant for s in shots} == set(sh.VARIANTS)
    names = [sh.shot_name(s) for s in shots]
    assert len(names) == len(set(names))
    _assert_states_are_well_formed(plan["states"])


def test_prune_har_drops_the_unanswered_entries(tmp_path):
    har = tmp_path / "shot.har"
    entries = [{"request": {"url": "/api/a"}, "response": {"status": status}} for status in (200, -1, 503)]
    har.write_text(json.dumps({"log": {"version": "1.2", "entries": entries}}), encoding="utf-8")
    sh.prune_har(har)
    log = json.loads(har.read_text(encoding="utf-8"))["log"]
    assert [e["response"]["status"] for e in log["entries"]] == [200, 503]
    assert log["version"] == "1.2"


class _LatePage:
    """A page whose selector matches only after `late` waits, as a drawer opening on a click does."""

    def __init__(self, late):
        self.late, self.waits, self.clicks = late, 0, 0
        self.first = self

    def locator(self, selector):
        return self

    def count(self):
        return int(self.waits >= self.late)

    def wait_for_timeout(self, ms):
        self.waits += 1

    def click(self, timeout):
        self.clicks += 1


def test_a_step_waits_for_a_selector_that_renders_late():
    page = _LatePage(late=3)
    sh._apply(page, [{"click": ".trigger"}])
    assert (page.waits, page.clicks) == (3, 1)


def test_a_step_names_the_selector_that_never_matches():
    page = _LatePage(late=10_000)
    with pytest.raises(sh.CannotShoot, match="selector matched nothing: .gone"):
        sh._apply(page, [{"click": ".gone"}])
    assert page.clicks == 0


class _GrowingPage:
    """A page whose content height is read once per pass; the last height repeats."""

    def __init__(self, *heights):
        self.heights, self.resizes = list(heights), []
        self.viewport_size = {"width": 390, "height": sh.HEIGHT}

    def evaluate(self, script, arg=None):
        if arg is None:   # the scroll reset
            return None
        return self.heights.pop(0) if len(self.heights) > 1 else self.heights[0]

    def set_viewport_size(self, size):
        self.viewport_size = size
        self.resizes.append(size["height"])

    def wait_for_timeout(self, ms):
        pass


@pytest.mark.parametrize("heights, resizes", [
    ((400,), []),                              # short content keeps the base viewport
    ((2000, 2100, 2100), [2000, 2100]),        # a layout that grows with the viewport settles
    ((20_288,), [16_384]),                     # Chromium paints nothing past 16384 px
    ((1000, 1100, 1200, 1300, 1400, 1500), [1000, 1100, 1200, 1300]),   # never settles: stop
])
def test_the_viewport_grows_to_the_content_before_any_shot(heights, resizes):
    page = _GrowingPage(*heights)
    sh._grow(page, [".sb-panel"])
    assert page.resizes == resizes


class _SteppedPage(_GrowingPage):
    """A tall page with one clickable element; records the order of resizes and clicks."""

    def __init__(self):
        super().__init__(2000)
        self.events, self.first = [], self

    def set_viewport_size(self, size):
        super().set_viewport_size(size)
        self.events.append("resize")

    def locator(self, selector):
        return self

    def count(self):
        return 1

    def click(self, timeout):
        self.events.append("click")


@pytest.mark.parametrize("steps, events", [
    ([{"click": ".row"}], ["resize", "click"]),   # all in view first: no click scrolls the page
    ([], []),
])
def test_a_state_grows_the_viewport_before_its_steps(steps, events):
    page = _SteppedPage()
    sh._act(page, [".sb-panel"], steps)
    assert page.events == events


class _Route:
    def __init__(self, method):
        self.request, self.calls = SimpleNamespace(method=method), []

    def fulfill(self, status, body):
        self.calls.append(("fulfill", status))

    def fallback(self):
        self.calls.append(("fallback",))


@pytest.mark.parametrize("method, calls", [
    ("GET", [("fallback",)]),
    ("POST", [("fulfill", 503)]),
    ("PUT", [("fulfill", 503)]),
    ("PATCH", [("fulfill", 503)]),
    ("DELETE", [("fulfill", 503)]),
])
def test_the_guard_blocks_every_write(method, calls):
    route = _Route(method)
    sh._guard(route)
    assert route.calls == calls


def test_a_failed_login_means_cannot_run(monkeypatch):
    import admin_browser_probe as probe

    def refuse(context, base, credentials):
        raise probe.LoginFailed("login answered HTTP 401")

    monkeypatch.setattr(probe, "load_credentials", lambda path: ("user", "pass"))
    monkeypatch.setattr(probe, "_login", refuse)
    with pytest.raises(sh.CannotShoot, match="HTTP 401"):
        sh._sign_in(object(), "http://localhost:1234")


def _label(root, label, rgb=(0, 0, 0), names=("page.png",), done=True):
    shot = root / label / "s"
    shot.mkdir(parents=True)
    for name in names:
        Image.fromarray(_img(rgb=rgb)).save(shot / name)
    if done:
        (shot / "done.json").write_text("{}", encoding="utf-8")


def test_compare_exits_one_on_a_region_over_the_limit(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sh, "SHOTS", tmp_path)
    _label(tmp_path, "x")
    _label(tmp_path, "y", rgb=(255, 255, 255))
    assert sh.main(["compare", "--before", "x", "--after", "x"]) == 0
    assert sh.main(["compare", "--before", "x", "--after", "y"]) == 1
    assert "s/page.png" in capsys.readouterr().out


def test_an_after_only_region_counts_as_changed(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sh, "SHOTS", tmp_path)
    _label(tmp_path, "x")
    _label(tmp_path, "y", names=("page.png", "00-region.png"))
    assert dict(sh.compare_dirs(tmp_path / "x", tmp_path / "y")) == {"s/00-region.png": 1.0, "s/page.png": 0.0}
    assert sh.main(["compare", "--before", "x", "--after", "y"]) == 1
    assert "s/00-region.png" in capsys.readouterr().out


@pytest.mark.parametrize("before, after", [
    ("typo", "good"),          # a mistyped or missing baseline must not pass as 0 regions
    ("empty", "good"),
    ("half", "good"),          # a shot without done.json: the capture was cut off
    ("good", "typo"),
    ("good", "half"),
])
def test_compare_cannot_run_on_a_missing_or_partial_label(tmp_path, monkeypatch, capsys, before, after):
    monkeypatch.setattr(sh, "SHOTS", tmp_path)
    _label(tmp_path, "good")
    _label(tmp_path, "half", done=False)
    (tmp_path / "empty").mkdir()
    assert sh.main(["compare", "--before", before, "--after", after]) == 2
    assert "cannot compare" in capsys.readouterr().out
