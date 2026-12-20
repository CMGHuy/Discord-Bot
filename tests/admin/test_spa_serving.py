"""NG33 — Flask serving the built SPA.

NG19 TRIAGE: KEEP unchanged. This tests `swingbot/admin/spa.py`, which
exists only for the Angular UI and outlives the cutover.

The bundle is absent in a source checkout (`static/app/` is gitignored and
produced by the Dockerfile's frontend stage), so these tests build a fake one
**in a tmp_path** and point `spa.APP_DIR` at it.

An earlier version wrote into the real `static/app/` instead, arguing that a
tmp_path "would test a path the deployment never takes". That argument was
wrong twice over. `send_from_directory` behaves identically whichever
directory it is given, so nothing about the serving logic was being proved by
using the real one -- and the real one is *shared mutable state*: under
`-n 4` two workers create and delete it underneath each other, and a
developer who had actually built the SPA had their bundle deleted by running
the suite.

What the real path genuinely needs is one assertion that it points where the
Dockerfile puts the bundle, which is
`test_app_dir_points_where_the_dockerfile_copies_the_bundle` below. That is
the part a tmp_path cannot cover, and it is one test rather than a
filesystem-wide side effect.
"""
import json
import os
from pathlib import Path

import pytest

from swingbot.admin import spa

# The four whose URL the Jinja UI does not already own. `/risk` and
# `/trades/<trade_id>` are still Jinja routes until NG57 -- see
# test_a_workspace_the_jinja_ui_still_owns_stays_jinja.
SPA_WORKSPACES = ("cockpit", "trades", "analytics", "universe", "system", "plans", "cancels",
                  "insights", "guide", "credit")


@pytest.fixture
def built(tmp_path, monkeypatch):
    """A fake bundle, in a directory belonging to this test alone."""
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "index.html").write_text(
        "<!doctype html><sb-root></sb-root>", encoding="utf-8")
    (app_dir / "main-ABCD1234.js").write_text("console.log(1)", encoding="utf-8")
    # A real `ng build` with the service worker enabled emits these two
    # alongside index.html -- present here so the fixture matches what
    # actually ships, the same reasoning as the two files above.
    (app_dir / "ngsw-worker.js").write_text("// service worker", encoding="utf-8")
    (app_dir / "ngsw.json").write_text('{"configVersion": 1}', encoding="utf-8")
    monkeypatch.setattr(spa, "APP_DIR", str(app_dir))
    return app_dir


def test_app_dir_points_where_the_dockerfile_copies_the_bundle():
    """The one thing a tmp_path cannot check.

    `COPY --from=frontend /build/dist/frontend/browser
    /app/swingbot/admin/static/app` in the Dockerfile, and docker-compose
    keeps that path alive past its bind mount with an anonymous volume at the
    same string. Three places have to agree; this asserts the one in Python.
    """
    expected = os.path.join(
        os.path.dirname(os.path.abspath(spa.__file__)), "static", "app")
    assert spa.APP_DIR == expected
    assert spa.APP_DIR.replace("\\", "/").endswith("swingbot/admin/static/app")


# --------------------------------------------------------------------------
# The allow-list
# --------------------------------------------------------------------------

@pytest.mark.parametrize("workspace", SPA_WORKSPACES)
def test_each_workspace_serves_the_spa(client, workspace, built):
    response = client.get(f"/{workspace}")

    assert response.status_code == 200
    assert b"sb-root" in response.data


@pytest.mark.parametrize("path", [
    "/universe/AAPL",
    "/plans/44444444-4444-4444-8444-444444444444",
    "/trades/calendar/2026-10-01",
    "/insights/analytics",
    "/system/versions",
    "/calendar/2026-11-23",
    "/guide/glossary",
])
def test_a_detail_url_reloads_into_the_spa(client, path, built):
    """Refreshing on /trades/:id must not 404 -- the route only exists in
    the browser, so the server has to hand back the shell and let the
    router take it from there."""
    assert client.get(path).status_code == 200


def test_the_old_names_stay_served_until_phase_4():
    """v202 moved five pages under new destinations. Their old names keep
    serving index.html, so a bookmark still reaches Angular's redirect instead
    of a server 404. Phase 4's close-out removes them with cockpit/universe."""
    for name in ("cancels", "analytics", "research", "reports", "versions",
                 "cockpit", "universe"):
        assert name in spa.WORKSPACES, name


def test_calendar_is_a_served_destination_not_an_old_name(client, built):
    """v247 (spec v240 s6): Calendar is a destination at /calendar again. It sits
    in the destinations row, ahead of the old names Phase 4's close-out deletes,
    and the removal note does not name it, so that close-out cannot drop the
    prefix of a live page."""
    import inspect

    destinations = spa.WORKSPACES[: spa.WORKSPACES.index("analytics")]
    assert "calendar" in destinations
    assert spa.WORKSPACES.count("calendar") == 1

    source = inspect.getsource(spa)
    removal_note = source[source.index("pre-v202 names --"): source.index("WORKSPACES = (")]
    assert "calendar" not in removal_note

    assert client.get("/calendar").status_code == 200
    assert client.get("/calendar/2026-11-23?strategy=EMA20").status_code == 200


def test_guide_is_a_served_destination_not_an_old_name(client, built):
    """v274 A2: the Guide left Insights for a rail entry of its own at /guide.
    It sits in the destinations row, ahead of the old names Phase 4's close-out
    deletes, so that close-out cannot drop a live page's prefix; a chapter URL
    reloads into the SPA, whose router then shows the chapter."""
    destinations = spa.WORKSPACES[: spa.WORKSPACES.index("analytics")]
    assert "guide" in destinations
    assert spa.WORKSPACES.count("guide") == 1

    assert client.get("/guide").status_code == 200
    response = client.get("/guide/glossary")
    assert response.status_code == 200
    assert b"sb-root" in response.data


def test_credit_is_a_served_destination_not_an_old_name(client, built):
    """v275 (spec v274 B1): /credit is the public Credit page, opened cold from
    a pasted link far more often than by a click. It sits in the destinations
    row, ahead of the old names Phase 4's close-out deletes, the removal note
    does not name it, and the deploy smoke test checks it."""
    import inspect

    from scripts.dev import smoke_spa

    destinations = spa.WORKSPACES[: spa.WORKSPACES.index("analytics")]
    assert "credit" in destinations
    assert spa.WORKSPACES.count("credit") == 1

    source = inspect.getsource(spa)
    removal_note = source[source.index("pre-v202 names --"): source.index("WORKSPACES = (")]
    assert "credit" not in removal_note

    assert "credit" in smoke_spa.WORKSPACES
    assert "credit" not in smoke_spa.LEGACY_WORKSPACES

    response = client.get("/credit")
    assert response.status_code == 200 and b"sb-root" in response.data
    assert client.get("/credit?from=login").status_code == 200
    # A pasted link may end in a slash; the client's isCreditPath accepts it.
    slashed = client.get("/credit/")
    assert slashed.status_code == 200 and b"sb-root" in slashed.data


def test_an_unknown_path_is_still_a_404(client, built):
    """The reason this is an allow-list and not a catch-all.

    A catch-all would swallow every Jinja URL, every typo and every future
    route into a 200 rendering the SPA's own "not found" -- and both UIs are
    live until cutover.
    """
    assert client.get("/definitely-not-a-workspace").status_code == 404


def test_an_api_typo_does_not_return_html(client, built):
    """The worst version of the catch-all failure: a JSON caller handed a
    200 with an HTML body."""
    response = client.get("/api/v1/tradez")

    assert response.status_code == 404
    assert response.mimetype == "application/json"


# --------------------------------------------------------------------------
# Caching
# --------------------------------------------------------------------------

def test_a_hashed_asset_is_cached_forever(client, built):
    """`main-ABCD1234.js` is immutable by construction: a changed file gets
    a different name, so it can never need revalidating."""
    response = client.get("/app/main-ABCD1234.js")

    assert response.status_code == 200
    assert "max-age=31536000" in response.headers["Cache-Control"]
    assert "immutable" in response.headers["Cache-Control"]


def test_index_is_never_cached(client, built):
    """It is the one file whose name never changes and the one that names
    all the others -- caching it is how a browser ends up asking for a
    bundle that no longer exists, after a deploy that otherwise worked."""
    for path in ("/cockpit", "/app/index.html"):
        cache = client.get(path).headers["Cache-Control"]
        assert "no-cache" in cache, path
        assert "immutable" not in cache, path


# --------------------------------------------------------------------------
# The service worker: must be reachable at the ORIGIN ROOT, not just /app/
# --------------------------------------------------------------------------
#
# The app's real navigable URLs are root-level (/dashboard, /trades, ... --
# APP_BASE_HREF overrides the router back to '/', see
# test_the_build_base_href_matches_where_flask_serves_the_bundle above). A
# service worker registered at the default /app/ scope (where the rest of
# the bundle lives) cannot control those, so Chrome would never consider the
# app installable: manifest.webmanifest's start_url ("/dashboard") would sit
# outside the worker's scope. These two files are therefore ALSO served at
# the root, in addition to (not instead of) /app/ngsw-worker.js and
# /app/ngsw.json, which the existing asset() route already covers for free.

@pytest.mark.parametrize("name", [
    pytest.param("ngsw-worker.js", id="ngsw_worker"),
    pytest.param("ngsw.json", id="ngsw_json"),
])
def test_ngsw_file_served_at_root(client, built, name):
    """Merged (v268) from test_ngsw_worker_served_at_root and test_ngsw_json_served_at_root."""
    response = client.get(f"/{name}")

    assert response.status_code == 200
    assert response.data == (built / name).read_bytes()


@pytest.mark.parametrize("path", ["/ngsw-worker.js", "/ngsw.json"])
def test_ngsw_files_are_never_cached(client, path, built):
    """The one thing a service worker must never receive stale: this is how
    the browser notices a new deploy at all. Same reasoning as index.html."""
    cache = client.get(path).headers["Cache-Control"]
    assert "no-cache" in cache
    assert "immutable" not in cache


@pytest.mark.parametrize("path", ["/ngsw-worker.js", "/ngsw.json"])
def test_ngsw_files_404_when_unbuilt(client, path, tmp_path, monkeypatch):
    monkeypatch.setattr(spa, "APP_DIR", str(tmp_path / "never-built"))
    assert client.get(path).status_code == 404


# --------------------------------------------------------------------------
# Before the bundle exists
# --------------------------------------------------------------------------

def test_an_unbuilt_spa_404s_rather_than_pretending(client, tmp_path, monkeypatch):
    """A source checkout has no bundle. A friendly placeholder here would be
    indistinguishable from a broken deployment.

    Points APP_DIR at a directory that does not exist, rather than skipping
    when the real one happens to be populated. The skip meant this ran on a
    clean checkout and silently did not run on any machine where someone had
    built the SPA -- so the assertion was weakest exactly where a person was
    most likely to be changing this code.
    """
    monkeypatch.setattr(spa, "APP_DIR", str(tmp_path / "never-built"))
    assert not spa.is_built()

    assert client.get("/cockpit").status_code == 404
    assert client.get("/app/main-ABCD1234.js").status_code == 404


# --------------------------------------------------------------------------
# The build's base href, which is not a unit-testable thing but breaks
# everything when it is wrong
# --------------------------------------------------------------------------

def test_the_build_base_href_matches_where_flask_serves_the_bundle():
    """NG54. The one failure that no other test in this repo could see.

    `asset()` above serves the bundle from `/app/`, deliberately, so it
    cannot collide with the Jinja UI's `/static/`. But index.html's asset
    URLs are relative and resolve against whatever `<base href>` the build
    stamped in. Angular's default is `/`, so the default build produces a
    page that asks for `/main-<hash>.js` while Flask only answers at
    `/app/main-<hash>.js`: every asset 404s and the SPA is a black screen.

    Nothing caught it. The Python tests write a FAKE index.html, so they
    never see the real one; the Angular tests never load index.html at all;
    and both suites passed on a bundle that could not boot. It took opening
    the page in a browser, which is exactly the argument for spec v15's
    Decision 2b existing.

    So this test reads the two values that must agree and compares them --
    the closest a test can get to the browser check without a browser.
    `APP_BASE_HREF` in app.config.ts then puts the ROUTER back at `/`; that
    half is covered by app.routes.spec.ts, which routes to /cockpit.
    """
    import json

    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    angular_json = os.path.join(here, "frontend", "angular.json")
    if not os.path.isfile(angular_json):
        pytest.skip("no frontend/ in this checkout")

    with open(angular_json, encoding="utf-8") as fh:
        config = json.load(fh)
    project = next(iter(config["projects"].values()))
    base_href = project["architect"]["build"]["options"].get("baseHref")

    assert base_href == "/app/", (
        f"angular.json baseHref is {base_href!r}, but spa.py serves the bundle "
        f"from /app/. A mismatch means every asset 404s and the SPA renders a "
        f"black screen -- with both test suites still green."
    )


def test_logged_out_front_door_does_not_500(client):
    """Release B shipped a 500 here, and every test in this suite missed it.

    `require_auth` redirected an unauthenticated browser to
    `url_for("login_page")` — a Jinja endpoint the cutover deleted — so `/`
    raised `BuildError` for anyone not already logged in. The deploy's
    healthcheck caught it; the test suite did not, because every other test
    authenticates first and `test_login.py` (which was the only thing
    exercising the logged-out path) was deleted in the same commit.

    The SPA renders its own login form, so the logged-out front door is
    supposed to hand over to the SPA and let it ask `/api/v1/session`.
    """
    response = client.get("/")

    assert response.status_code < 500, (
        f"logged-out GET / returned {response.status_code}; it must reach the "
        f"SPA, which renders the login form itself"
    )
    assert response.status_code in (302, 200)
    if response.status_code == 302:
        assert "/dashboard" in response.headers["Location"]


def test_logged_out_api_is_still_guarded(client):
    """The counterpart, so the fix above cannot become "nothing is guarded".

    Serving the SPA shell to anyone is fine — it is static assets. What must
    stay closed is the data.
    """
    assert client.get("/api/v1/dashboard").status_code == 401


def test_every_angular_route_is_served_on_reload():
    """`app.routes.ts` and `spa.WORKSPACES` must name the same top-level paths.

    A route added to the SPA and not to `WORKSPACES` works when reached by
    clicking — Angular handles it client-side and Flask never sees it — and
    404s when reached by reload, bookmark or a pasted link. The symptom looks
    like an SPA routing bug and is a server one, which is why this is checked
    mechanically rather than remembered.

    Parsed from the TypeScript rather than duplicated: a hand-copied list here
    would be a third place to forget.
    """
    import re

    routes_ts = os.path.join(
        os.path.dirname(spa.__file__), "..", "..", "frontend", "src", "app", "app.routes.ts",
    )
    source = open(os.path.abspath(routes_ts), encoding="utf-8").read()

    declared = set()
    for raw in re.findall(r"path:\s*'([^']*)'", source):
        if not raw or raw == "**":       # the empty and catch-all routes
            continue
        declared.add(raw.split("/", 1)[0])   # 'trades/:id' is served by 'trades'

    missing = sorted(declared - set(spa.WORKSPACES))
    assert not missing, (
        f"routes in app.routes.ts that Flask will 404 on reload: {missing}. "
        f"Add them to spa.WORKSPACES."
    )


def test_the_service_worker_leaves_api_navigations_to_the_server():
    """The CV preview iframe and "Open in new tab" navigate to
    /api/v1/credit/cv, which has no extension: under Angular's default
    navigationUrls the worker answers with index.html, so the Dashboard
    shows inside the CV card. Setting the key replaces the defaults, so
    they are restated here."""
    config = json.loads((Path(__file__).parents[2] / "frontend" / "ngsw-config.json").read_text(encoding="utf-8"))

    assert config.get("navigationUrls") == [
        "/**", "!/**/*.*", "!/**/*__*", "!/**/*__*/**", "!/api/**",
    ]
