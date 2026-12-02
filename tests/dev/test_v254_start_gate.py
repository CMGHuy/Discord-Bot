# tests/dev/test_v254_start_gate.py
"""v254 V254-1: the start gate reads a repo tree and decides pass / blocked."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "v254_start_gate", Path(__file__).resolve().parents[2] / "scripts/dev/v254_start_gate.py")
gate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gate)

APP = "frontend/src/app"


def _touch(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _merged_tree(root: Path) -> None:
    for rel in gate.PRESENT:
        _touch(root, rel)
    _touch(root, f"{APP}/ui/confirm-dialog.ts", "@Component({ styleUrl: './confirm-dialog.component.scss' })\n")
    _touch(root, f"{APP}/ui/motion/motion.service.ts", "readonly animate = signal(true);\n")
    _touch(root, f"{APP}/ui/data-table/data-table.ts", "rowAttention = input(null);\n")
    _touch(root, f"{APP}/ui/attention/attention.service.ts", "announce(cue: AttentionCue): void {}\n")


def _sites_tree(root: Path) -> None:
    by_file: dict[str, list[str]] = {}
    for file, title, _hold in gate.EXPECTED_SITES:
        by_file.setdefault(file, []).append(title)
    for file, titles in by_file.items():
        tags = "\n".join(f'<sb-confirm-dialog\n  title="{t}"\n  (confirmed)="go()" />' for t in titles)
        _touch(root, f"{APP}/{file}", f"template: `\n{tags}\n`\n")


def test_a_merged_tree_misses_nothing(tmp_path):
    _merged_tree(tmp_path)
    assert gate.missing_dependencies(tmp_path) == []


def test_an_empty_tree_misses_every_file_and_every_required_text(tmp_path):
    expected = [f"missing {p}" for p in gate.PRESENT]
    expected += [label for _rel, _pattern, must, label in gate.TEXT_MARKERS if must]
    assert gate.missing_dependencies(tmp_path) == expected


def test_inline_styles_in_the_confirm_dialog_block(tmp_path):
    _merged_tree(tmp_path)
    _touch(tmp_path, f"{APP}/ui/confirm-dialog.ts", "@Component({ styles: `dialog {}` })\n")
    assert gate.missing_dependencies(tmp_path) == ["v252: inline styles: still in ui/confirm-dialog.ts"]


def test_a_motion_service_still_on_active_blocks(tmp_path):
    _merged_tree(tmp_path)
    _touch(tmp_path, f"{APP}/ui/motion/motion.service.ts", "readonly animate = 1; active() { return true; }\n")
    assert gate.missing_dependencies(tmp_path) == ["V253-4: MotionService.active( still present"]


def test_confirm_sites_read_title_and_line_and_skip_specs(tmp_path):
    _touch(tmp_path, f"{APP}/a/page.ts", (
        "template: `\n"
        "  <sb-confirm-dialog\n"
        '    [open]="x() > 0"\n'
        '    [title]="closeAllTitle()"\n'
        '    [attr.title]="decoy"\n'
        "  />\n"
        '  <sb-confirm-dialog title="Restart the bot" (confirmed)="a > b && go()" />\n'
        "`\n"))
    _touch(tmp_path, f"{APP}/a/page.spec.ts", '<sb-confirm-dialog title="fixture" />')
    _touch(tmp_path, f"{APP}/b/no-title.ts", "<sb-confirm-dialog [open]=\"true\" />")
    assert gate.confirm_sites(tmp_path) == [
        gate.ConfirmSite("a/page.ts", 2, "closeAllTitle()"),
        gate.ConfirmSite("a/page.ts", 7, "Restart the bot"),
        gate.ConfirmSite("b/no-title.ts", 1, ""),
    ]


def test_confirm_sites_of_a_tree_without_frontend_is_empty(tmp_path):
    assert gate.confirm_sites(tmp_path) == []


def test_the_expected_census_has_no_diff(tmp_path):
    _sites_tree(tmp_path)
    assert len(gate.confirm_sites(tmp_path)) == 17
    assert gate.census_diff(gate.confirm_sites(tmp_path)) == []


def test_census_diff_names_an_extra_and_a_missing_site():
    sites = [gate.ConfirmSite(f, 1, t) for f, t, _h in gate.EXPECTED_SITES[1:]]
    sites.append(gate.ConfirmSite("workspaces/new/new.ts", 9, "Delete everything?"))
    first_file, first_title, _ = gate.EXPECTED_SITES[0]
    assert gate.census_diff(sites) == [
        "unexpected site workspaces/new/new.ts :: Delete everything?",
        f"missing site {first_file} :: {first_title}",
    ]


def test_the_handoff_table_holds_17_sites_in_9_files_with_3_plain_clicks():
    assert len(gate.EXPECTED_SITES) == 17
    assert len({f for f, _t, _h in gate.EXPECTED_SITES}) == 9
    assert sorted(t for _f, t, hold in gate.EXPECTED_SITES if not hold) == [
        "Discard unsaved settings?", "Remove from the watchlist", "Stage these parameters?"]


def test_v253_19_merged_reads_the_audit_flag(tmp_path):
    assert gate.v253_19_merged(tmp_path) is False
    _touch(tmp_path, gate.V253_19_FILE, "const FLAGS = ['--widths'];\n")
    assert gate.v253_19_merged(tmp_path) is False
    _touch(tmp_path, gate.V253_19_FILE, "if (args.includes('--mid-transition')) {}\n")
    assert gate.v253_19_merged(tmp_path) is True


def test_main_exits_1_and_still_writes_the_census_when_blocked(tmp_path, capsys):
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert (tmp_path / "logs/v254/confirm-sites.txt").is_file()
    assert capsys.readouterr().out.startswith("BLOCKED")


def test_main_exits_1_on_a_merged_tree_whose_census_differs(tmp_path, capsys):
    _merged_tree(tmp_path)
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert "missing site" in capsys.readouterr().out


def test_main_exits_0_on_a_merged_tree_with_the_expected_census(tmp_path, capsys):
    _merged_tree(tmp_path)
    _sites_tree(tmp_path)
    assert gate.main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("PASS")
    assert "V253-19: not merged" in out
    census = (tmp_path / "logs/v254/confirm-sites.txt").read_text(encoding="utf-8")
    assert "hold=true " in census and "hold=false" in census


def test_the_live_repo_matches_handoff_6():
    """The real tree: the census V254-6/V254-7 rely on."""
    root = Path(__file__).resolve().parents[2]
    assert gate.census_diff(gate.confirm_sites(root)) == []
