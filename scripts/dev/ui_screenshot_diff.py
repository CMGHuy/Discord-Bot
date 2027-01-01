"""Per-region screenshot proof for UI refactors (spec v252 §1.6; reused by v253-v255).

    python scripts/dev/ui_screenshot_diff.py capture --label before (--record-har | --replay-har)
        [--base http://localhost:1234] [--only ROUTE]
    python scripts/dev/ui_screenshot_diff.py compare|review --before L1 --after L2

Only --record-har logs in, with .env's ADMIN_USERNAME / ADMIN_PASSWORD loaded
in-process and never printed. Non-GET /api/ requests get 503: no run writes.
Exit 0 ok, 1 a region differs > 0.1%, 2 cannot run.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))

SHOTS = ROOT / "logs" / "v252-shots"
PLAN = Path(__file__).with_name("ui_screenshot_plan.json")
SHOT_WIDTHS = (390, 820, 1023, 1024, 1440)
THEMES = ("desk", "navy")   # v277 §1.1: Trading desk (the default) and Dark blue, as ui.theme stores them
VARIANTS = ("base", "coarse", "comfortable")
LIMIT, HEIGHT, SETTLE_MS = 0.001, 900, 600
MATCH_TRIES = 50
GROW_PASSES, MAX_HEIGHT = 4, 16_384   # Chromium paints nothing past 16384 px
TILE_LEAD = 200   # rows scrolled above each tile, so the sticky top bar never covers it
# The scroller is the document on some layouts and the body on others (the ui gallery at 390 px).
_SCROLL_HEIGHT = "Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)"
_SCROLL_TOP = "() => { scrollTo(0, 0); document.body.scrollTop = 0; }"
_SCROLL_TO = "y => { scrollTo(0, y); document.body.scrollTop = y; }"
_CONTENT_HEIGHT = f"""selectors => Math.ceil(Math.max({_SCROLL_HEIGHT},
    ...selectors.flatMap(s => [...document.querySelectorAll(s)])
        .map(e => e.getBoundingClientRect().bottom + scrollY)))"""
NAV_TIMEOUT_MS = 90_000   # recording waits on a cold local API; /api/v1/risk alone takes ~25 s
FROZEN = datetime(2026, 11, 26, 15, 0, tzinfo=timezone.utc)
_YIQ = np.array([[0.29889531, 0.58662247, 0.11448223], [0.59597799, -0.27417610, -0.32180189],
                 [0.21147017, -0.52261711, 0.31114694]])
_WEIGHTS = np.array([0.5053, 0.299, 0.1957])


class Shot(NamedTuple):
    route: str
    width: int
    theme: str
    variant: str
    state: str | None


class CannotShoot(Exception):
    pass


def _yiq(img: np.ndarray) -> np.ndarray:
    rgba = img.astype(np.float64)
    rgb = 255 + (rgba[..., :3] - 255) * (rgba[..., 3:] / 255)   # blend onto white, as pixelmatch does
    return rgb @ _YIQ.T


def diff_ratio(a: np.ndarray, b: np.ndarray, threshold: float = 0.1) -> float:
    """Share of pixels over pixelmatch's YIQ threshold; no anti-alias exemption (stricter)."""
    if a.shape != b.shape:
        return 1.0
    delta = (_yiq(a) - _yiq(b)) ** 2 @ _WEIGHTS
    return float((delta > 35215 * threshold * threshold).mean()) if delta.size else 0.0


def _png(path: Path) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGBA"))


def compare_dirs(before: Path, after: Path) -> list[tuple[str, float]]:
    """Every PNG of either side; one that only one side has counts as wholly changed."""
    rels = sorted({p.relative_to(side).as_posix() for side in (before, after) for p in side.rglob("*.png")})
    return [(rel, _ratio(before / rel, after / rel)) for rel in rels]


def _ratio(a: Path, b: Path) -> float:
    return diff_ratio(_png(a), _png(b)) if a.exists() and b.exists() else 1.0


def _unfinished(label: Path) -> str | None:
    """Why this label cannot be compared, or None: it has no shot, or one without done.json."""
    if not any(label.rglob("*.png")):
        return f"no PNGs under {label}"
    half = sorted(d.name for d in label.iterdir() if d.is_dir() and not (d / "done.json").exists())
    return f"unfinished shot(s) under {label}: {', '.join(half[:5])}" if half else None


def load_plan(path: Path = PLAN) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _state_shots(plan: dict) -> list[Shot]:
    return [Shot(r, w, t, "base", s["name"]) for s in plan["states"]
            for r in s["routes"] for w in s.get("widths", [1440]) for t in THEMES]


def parse_widths(text: str) -> tuple[int, ...]:
    """`--widths 390,768,...`: distinct integer widths of at least 320px."""
    try:
        widths = tuple(int(part) for part in text.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"bad --widths {text!r}") from exc
    if min(widths) < 320 or len(set(widths)) != len(widths):
        raise argparse.ArgumentTypeError(f"bad --widths {text!r}")
    return widths


def shot_matrix(plan: dict, widths: tuple[int, ...] = SHOT_WIDTHS) -> list[Shot]:
    shots = [Shot(r, w, t, "base", None) for r in plan["routes"] for w in widths for t in THEMES]
    shots += [Shot(r, 1440, t, v, None) for r in plan["routes"] for t in THEMES for v in VARIANTS[1:]]
    return shots + _state_shots(plan)


def shot_name(shot: Shot) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", shot.route.lower()).strip("-")
    return f"{slug}@{shot.width}-{shot.theme}-{shot.variant}" + (f"-{shot.state}" if shot.state else "")


def _guard(route) -> None:
    if route.request.method != "GET":
        route.fulfill(status=503, body="v252 screenshot run: writes are blocked")
    else:
        route.fallback()


def _sign_in(ctx, base: str) -> None:
    from admin_browser_probe import LoginFailed, _login, default_env_path, load_credentials
    try:
        _login(ctx, base, load_credentials(default_env_path()))
    except LoginFailed as exc:   # carries a reason, never a credential
        raise CannotShoot(str(exc)) from exc


def _har_path(shot: Shot) -> Path:
    return SHOTS / "har" / f"{shot_name(shot._replace(theme='any'))}.har"   # the API is theme-blind


def prune_har(path: Path) -> None:
    """Drop unanswered entries (a poll in flight at close): a replay can match one and hang."""
    if not path.exists():
        return
    har = json.loads(path.read_text(encoding="utf-8"))
    har["log"]["entries"] = [e for e in har["log"]["entries"] if e["response"]["status"] > 0]
    path.write_text(json.dumps(har), encoding="utf-8")


def _prepare(ctx, shot: Shot, state: dict, base: str, record: bool) -> None:
    har = _har_path(shot)
    ctx.route_from_har(har, url="**/api/**", update=record, update_content="embed", not_found="abort")
    ctx.route("**/api/**", _guard)
    ctx.route("**/api/v1/events**", lambda route: route.abort())
    fulfil = state.get("fulfill")
    if fulfil:
        ctx.route(fulfil["url"], lambda route: route.fulfill(status=fulfil["status"], json=fulfil["json"]))
    density = "comfortable" if shot.variant == "comfortable" else "dense"
    ctx.add_init_script(script=f"localStorage.setItem('ui.theme','{shot.theme}');"
                               f"localStorage.setItem('ui.density','{density}');")
    if record:
        _sign_in(ctx, base)


def _match(page, selector: str):
    """The first match, waiting up to 5 s: a click renders its drawer or table a moment later."""
    target = page.locator(selector)
    for _ in range(MATCH_TRIES):
        if target.count():
            return target.first
        page.wait_for_timeout(100)
    raise CannotShoot(f"selector matched nothing: {selector}")


def _apply(page, steps: list[dict]) -> None:
    for step in steps:
        (action, selector), = step.items()
        getattr(_match(page, selector), action)(timeout=5000)


def _act(page, steps: list[dict]) -> None:
    if steps:
        page.wait_for_timeout(SETTLE_MS)   # settled first: a click that scrolls moves the page the same way
        _apply(page, steps)


def _check(page, shot: Shot) -> None:
    if not page.url.split("?")[0].endswith(shot.route):
        raise CannotShoot(f"route bounced: {shot.route} -> {page.url}")
    if shot.variant == "coarse" and not page.evaluate("matchMedia('(pointer: coarse)').matches"):
        raise CannotShoot("has_touch did not give (pointer: coarse)")


def _grow(page, regions: list[str]) -> None:
    """Size the viewport to the content before any shot: Playwright otherwise resizes it
    during each capture, which races the app's responsive layout and moves pixels."""
    page.evaluate(_SCROLL_TOP)
    for _ in range(GROW_PASSES):
        height = min(max(page.evaluate(_CONTENT_HEIGHT, regions), HEIGHT), MAX_HEIGHT)
        if height == page.viewport_size["height"]:
            return
        page.set_viewport_size({"width": page.viewport_size["width"], "height": height})
        page.wait_for_timeout(SETTLE_MS)


def _options(plan: dict) -> dict:
    """Moving elements are hidden in place: a Playwright mask paints over the overlays above them."""
    rule = ", ".join(f"{selector}, {selector} *" for selector in plan["hidden"])
    return {"animations": "disabled", "caret": "hide", "style": f"{rule} {{ visibility: hidden !important; }}"}


def _regions(page, selectors: list[str]) -> list:
    # Element handles, not nth() locators: a re-render between two shots shifts the indexes.
    return [el for sel in selectors for el in page.locator(sel).element_handles() if el.is_visible()]


def tile_spans(height: int, viewport: int) -> list[tuple[int, int, int]]:
    """(scroll, clip top, rows) for each tile of the page below MAX_HEIGHT, in a `viewport`-tall window."""
    step = viewport - TILE_LEAD
    spans = []
    for top in range(MAX_HEIGHT, height, step):
        scroll = min(top - TILE_LEAD, height - viewport)
        spans.append((scroll, top - scroll, min(step, height - top)))
    return spans


def _save_tiles(page, out: Path, opts: dict) -> None:
    """The rows page.png leaves blank, as scrolled viewport shots."""
    size = page.viewport_size
    for i, (scroll, top, rows) in enumerate(tile_spans(page.evaluate(_SCROLL_HEIGHT), size["height"])):
        page.evaluate(_SCROLL_TO, scroll)
        clip = {"x": 0, "y": top, "width": size["width"], "height": rows}
        page.screenshot(path=out / f"page-tile-{i:02d}.png", clip=clip, **opts)
    page.evaluate(_SCROLL_TOP)


def _save_full(page, plan: dict, out: Path, opts: dict) -> int:
    _grow(page, plan["regions"])
    page.screenshot(path=out / "page.png", full_page=True, **opts)
    _save_tiles(page, out, opts)
    regions = _regions(page, plan["regions"])
    for i, el in enumerate(regions):
        el.screenshot(path=out / f"{i:02d}-region.png", **opts)
    return len(regions)


def clip_to_viewport(box: dict, size: dict) -> dict | None:
    left, top = max(box["x"], 0), max(box["y"], 0)
    width = min(box["x"] + box["width"], size["width"]) - left
    height = min(box["y"] + box["height"], size["height"]) - top
    return {"x": left, "y": top, "width": width, "height": height} if width > 0 and height > 0 else None


def _save_viewport(page, plan: dict, out: Path, opts: dict) -> int:
    """An overlay state, as the user sees it: nothing here scrolls or resizes the viewport."""
    page.screenshot(path=out / "page.png", **opts)
    clips = [clip_to_viewport(el.bounding_box(), page.viewport_size) for el in _regions(page, plan["regions"])]
    visible = [clip for clip in clips if clip]
    for i, clip in enumerate(visible):
        page.screenshot(path=out / f"{i:02d}-region.png", clip=clip, **opts)
    return len(visible)


def _save(page, plan: dict, out: Path, full: bool) -> None:
    out.mkdir(parents=True, exist_ok=True)
    count = (_save_full if full else _save_viewport)(page, plan, out, _options(plan))
    (out / "done.json").write_text(json.dumps({"regions": count}), encoding="utf-8")


def _shoot(browser, plan: dict, shot: Shot, out: Path, base: str, record: bool) -> None:
    state = next((s for s in plan["states"] if s["name"] == shot.state), {})
    ctx = browser.new_context(viewport={"width": shot.width, "height": HEIGHT},
                              has_touch=shot.variant == "coarse", service_workers="block")
    try:
        _prepare(ctx, shot, state, base, record)
        page = ctx.new_page()
        page.clock.set_fixed_time(FROZEN)
        # Workspaces are served at the root (APP_BASE_HREF is "/"); only assets live under /app/.
        page.goto(f"{base}/{shot.route}", wait_until="networkidle", timeout=NAV_TIMEOUT_MS)
        _check(page, shot)
        steps = state.get("steps", [])
        _act(page, steps)
        page.wait_for_timeout(SETTLE_MS)
        _save(page, plan, out, full=not steps)
    finally:
        ctx.close()   # flushes a recorded HAR
        if record:
            prune_har(_har_path(shot))


def capture(label: str, base: str, record: bool, only: str | None,
            widths: tuple[int, ...] = SHOT_WIDTHS) -> int:
    from playwright.sync_api import Error, sync_playwright
    plan = load_plan()
    shots = [s for s in shot_matrix(plan, widths)
             if (only is None or s.route == only) and not (record and s.theme != THEMES[0])]
    (SHOTS / "har").mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for n, shot in enumerate(shots, 1):
            out = SHOTS / label / shot_name(shot)
            try:
                if not (out / "done.json").exists():
                    _shoot(browser, plan, shot, out, base, record)
            except (Error, CannotShoot) as exc:
                print(f"cannot shoot {out.name}: {type(exc).__name__}: {str(exc)[:300]}")
                return 2
            print(f"{100 * n // len(shots)}% {out.name}", flush=True)
    return 0


def compare(before: str, after: str) -> int:
    problem = _unfinished(SHOTS / before) or _unfinished(SHOTS / after)
    if problem:
        print(f"cannot compare: {problem}")
        return 2
    results = compare_dirs(SHOTS / before, SHOTS / after)
    failing = [(rel, r) for rel, r in results if r > LIMIT]
    lines = [f"# {before} vs {after}: {len(results)} regions, {len(failing)} over {LIMIT:.1%}", "",
             "| Region | Differs |", "|---|---|"] + [f"| {rel} | {r:.3%} |" for rel, r in failing]
    (SHOTS / f"compare-{before}-{after}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 1 if failing else 0


def review(before: str, after: str) -> int:
    img = lambda label, rel: f'<td><img src="../{label}/{html.escape(rel)}" loading="lazy"></td>'
    rows = "".join(f"<tr><th>{html.escape(rel)}<br>{r:.2%}</th>{img(before, rel)}{img(after, rel)}</tr>"
                   for rel, r in compare_dirs(SHOTS / before, SHOTS / after)
                   if Path(rel).name.startswith("page"))
    out = SHOTS / "review" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("<!doctype html><meta charset=utf-8><style>img{width:100%}td{width:45%;vertical-align:top}"
                   f"</style><table><tr><th></th><th>{before}</th><th>{after}</th></tr>{rows}</table>",
                   encoding="utf-8")
    print(f"wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    cap = sub.add_parser("capture")
    cap.add_argument("--label", required=True)
    cap.add_argument("--base", default="http://localhost:1234")
    cap.add_argument("--only")
    cap.add_argument("--widths", type=parse_widths, default=SHOT_WIDTHS)
    mode = cap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record-har", action="store_true")
    mode.add_argument("--replay-har", action="store_true")
    for name in ("compare", "review"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--before", required=True)
        cmd.add_argument("--after", required=True)
    args = parser.parse_args(argv)
    if args.cmd == "capture":
        return capture(args.label, args.base.rstrip("/"), args.record_har, args.only, args.widths)
    return (compare if args.cmd == "compare" else review)(args.before, args.after)


if __name__ == "__main__":
    sys.exit(main())
