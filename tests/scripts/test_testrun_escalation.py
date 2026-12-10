import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))


@pytest.mark.parametrize("edited", [
    pytest.param("frontend/src/styles/_tokens.scss", id="token_edit"),
    pytest.param("frontend/src/styles/_palette.scss", id="palette_edit"),
])
def test_a_style_edit_escalates_fast_to_full(monkeypatch, edited):
    """Merged (v268) from test_a_token_edit_escalates_fast_to_full (tests/charts/test_chart_theme.py
    reads frontend/src/styles/_tokens.scss and runs only in the slow tier, so a token edit must not
    let `fast` skip it) and test_a_palette_edit_escalates_fast_to_full (spec v167 par.1: tier 1
    lives in _palette.scss, and test_chart_theme.py resolves THEME through it)."""
    import testrun

    monkeypatch.setattr(testrun, "changed_paths", lambda: [edited])
    escalate, reason = testrun.should_escalate()
    assert escalate
    assert edited in reason


def test_the_deleted_admin_palette_is_no_longer_a_trigger():
    import testrun

    assert not any(prefix.startswith("swingbot/admin/static") for prefix in testrun.ESCALATE_PREFIXES)


def test_an_unrelated_frontend_edit_does_not_escalate(monkeypatch):
    import testrun

    monkeypatch.setattr(testrun, "changed_paths", lambda: ["frontend/src/app/ui/chip.ts"])
    assert testrun.should_escalate() == (False, "")