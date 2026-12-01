"""scripts/dev/v252_move_styles.py: the one-shot inline-styles -> .component.scss move (v252 §1.4)."""
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import v252_move_styles as mv  # noqa: E402

INTERPOLATING = {f"frontend/src/app/ui/{n}.ts" for n in (
    "bar-list", "chart-tooltip", "dot-plot", "gauge", "histogram", "line-chart", "market-value",
    "position-price", "share-bar", "sparkline", "strip-plot", "waterfall")}


def test_every_breakpoint_mixin_has_exactly_one_query():
    names = re.findall(r"^@mixin ([\w-]+)", (REPO / "frontend/src/styles/_breakpoints.scss").read_text(encoding="utf-8"), re.M)
    assert sorted(mv.MEDIA_TO_MIXIN.values()) == sorted(names)


@pytest.mark.parametrize("query,mixin", [
    ("(max-width: 639px)", "phone"), ("(max-width:639px)", "phone"), ("(max-width:1023px)", "tablet-down"),
    ("(pointer: coarse),(max-width: 1023px)", "touch"), ("(min-width: 1024px) and (pointer: fine)", "fine-desktop"),
    ("(hover: none)", "no-hover"), ("(max-width: 720px)", "earnings-narrow"), ("(max-width: 640px)", "tape-narrow"),
])
def test_media_queries_become_their_mixin(query, mixin):
    css, used = mv.convert_css(f".a {{ x: 1; }}\n@media {query} {{\n  .a {{ x: 2; }}\n}}")
    assert css == f".a {{ x: 1; }}\n@include {mixin} {{\n  .a {{ x: 2; }}\n}}"
    assert used


def test_an_unmapped_query_is_refused():
    with pytest.raises(mv.Refused, match="min-width: 900px"):
        mv.convert_css("@media (min-width: 900px) { .a { x: 1; } }")


@pytest.mark.parametrize("decl,include", [
    ("transition: opacity var(--transition);", "@include transition(opacity);"),
    ("transition: color var(--transition), background var(--transition);", "@include transition(color, background);"),
    ("transition: width var(--dur-base) var(--ease-out);", "@include transition-list(width var(--dur-base) var(--ease-out));"),
    ("transition: width var(--transition) linear;", "@include transition-list(width var(--transition) linear);"),
    ("transition: none;", "@include no-transition;"),
    ("transition:opacity var(--transition)}", "@include transition(opacity);}"),
])
def test_transitions_become_mixins(decl, include):
    assert mv.convert_css(f".a {{ {decl}")[0] == f".a {{ {include}"


def test_an_important_transition_is_refused():
    with pytest.raises(mv.Refused, match="important"):
        mv.convert_css(".a { transition: none !important; }")


def test_token_shadows_become_elevation_and_the_rest_stay():
    css, used = mv.convert_css(".a { box-shadow: var(--shadow-overlay); }\n.b { box-shadow:var(--panel-shadow) }\n"
                               ".c { box-shadow: inset 0 0 0 1px var(--accent); }\n.d { box-shadow: none; }")
    assert css == (".a { @include elevation(overlay); }\n.b { @include elevation(panel);}\n"
                   ".c { box-shadow: inset 0 0 0 1px var(--accent); }\n.d { box-shadow: none; }")
    assert used
    with pytest.raises(mv.Refused, match="box-shadow"):
        mv.convert_css(".a { box-shadow: 0 1px 2px rgba(0, 0, 0, 0.2); }")


def test_comments_and_plain_css_pass_through():
    css = "/* @media (max-width: 639px) squeeze { transition: x; */\n.a { color: red; }\n@container c (min-width: 640px) { .b { x: 1; } }"
    assert mv.convert_css(css) == (css, False)


def test_scss_name_follows_the_naming_rule():
    ts = Path("frontend/src/app/ui/layout.ts")
    assert mv.scss_name(ts, "sb-button", 1) == Path("frontend/src/app/ui/layout.component.scss")
    assert mv.scss_name(ts, "sb-panel", 4) == Path("frontend/src/app/ui/layout.panel.component.scss")
    assert mv.scss_name(ts, "button[sb-button]", 2) == Path("frontend/src/app/ui/layout.button-sb-button.component.scss")


def test_a_selector_that_names_nothing_is_refused():
    with pytest.raises(mv.Refused, match="cannot name a stylesheet"):
        mv.scss_name(Path("frontend/src/app/ui/layout.ts"), "*", 2)


def _ts(tmp_path, text, name="widget.ts"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_move_file_writes_the_scss_and_points_styleurl_at_it(tmp_path, monkeypatch):
    path = _ts(tmp_path, "@Component({\n  selector: 'sb-widget',\n  template: `<p>{{ v }}</p>`,\n  styles: `\n"
                         "    :host { display: block; }\n    /* the \\`icon\\` note */\n"
                         "    @media (max-width: 639px) { :host { display: none; } }\n  `,\n})\nexport class Widget {}\n")
    assert mv.move_file(path) == [tmp_path / "widget.component.scss"]
    assert (tmp_path / "widget.component.scss").read_text(encoding="utf-8") == (
        "@use 'sb' as *;\n\n:host { display: block; }\n/* the `icon` note */\n"
        "@include phone { :host { display: none; } }\n")
    assert path.read_text(encoding="utf-8") == ("@Component({\n  selector: 'sb-widget',\n  template: `<p>{{ v }}</p>`,\n"
                                                "  styleUrl: './widget.component.scss',\n})\nexport class Widget {}\n")


def test_move_file_joins_an_array_and_names_each_component(tmp_path):
    path = _ts(tmp_path, "@Component({ selector: 'sb-a', styles: [`.a { x: 1; }`, `.b { y: 2; }`,] }) class A {}\n"
                         "@Component({ selector: 'sb-b', styles: `.c { z: 3; }` }) class B {}\n")
    assert mv.move_file(path) == [tmp_path / "widget.a.component.scss", tmp_path / "widget.b.component.scss"]
    assert (tmp_path / "widget.a.component.scss").read_text(encoding="utf-8") == ".a { x: 1; }\n.b { y: 2; }\n"
    assert path.read_text(encoding="utf-8") == (
        "@Component({ selector: 'sb-a', styleUrl: './widget.a.component.scss' }) class A {}\n"
        "@Component({ selector: 'sb-b', styleUrl: './widget.b.component.scss' }) class B {}\n")


def test_move_file_renames_a_css_styleurl(tmp_path):
    (tmp_path / "shell.css").write_text(".x { transition: opacity var(--transition); }\n", encoding="utf-8")
    path = _ts(tmp_path, "@Component({ selector: 'sb-shell', styleUrl: './shell.css' }) export class Shell {}\n", "shell.ts")
    assert mv.move_file(path) == [tmp_path / "shell.component.scss"]
    assert not (tmp_path / "shell.css").exists()
    assert (tmp_path / "shell.component.scss").read_text(encoding="utf-8") == (
        "@use 'sb' as *;\n\n.x { @include transition(opacity); }\n")
    assert "styleUrl: './shell.component.scss'" in path.read_text(encoding="utf-8")


def test_refused_and_dry_run_files_stay_untouched(tmp_path):
    text = "@Component({ selector: 'sb-a', styles: `.a { color: var(${T.x}); }` }) class A {}\n"
    path = _ts(tmp_path, text)
    with pytest.raises(mv.Refused, match="interpolate TS"):
        mv.move_file(path)
    assert path.read_text(encoding="utf-8") == text
    plain = _ts(tmp_path, "@Component({ selector: 'sb-b', styles: `.b { x: 1; }` }) class B {}\n", "plain.ts")
    assert mv.move_file(plain, dry_run=True) == [tmp_path / "plain.component.scss"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["plain.ts", "widget.ts"]


@pytest.mark.parametrize("styles,reason", [
    ("styles: [`.a { x: 1; }`, SHARED]", "styles array"),
    ("styles: [`.a { x: 1; }`, ...SHARED,]", "styles array"),
    ("styleUrls: ['./a.css', './b.css']", "styleUrls"),
])
def test_a_style_form_it_cannot_move_is_refused_and_left_alone(tmp_path, styles, reason):
    text = f"@Component({{ selector: 'sb-a', {styles} }}) class A {{}}\n"
    path = _ts(tmp_path, text, "mixed.ts")
    with pytest.raises(mv.Refused, match=reason):
        mv.move_file(path)
    assert path.read_text(encoding="utf-8") == text
    assert [p.name for p in tmp_path.iterdir()] == ["mixed.ts"]


def test_cli_exits_2_on_a_refusal_and_formats_what_it_wrote(tmp_path, monkeypatch, capsys):
    formatted = []
    monkeypatch.setattr(mv, "_format", formatted.extend)
    good = _ts(tmp_path, "@Component({ selector: 'sb-g', styles: `.g { x: 1; }` }) class G {}\n", "good.ts")
    _ts(tmp_path, "@Component({ selector: 'sb-b', styles: `@media (min-width: 900px) { .b { x: 1; } }` }) class B {}\n", "bad.ts")
    assert mv.main([str(tmp_path / "*.ts")]) == 2
    assert "REFUSED" in capsys.readouterr().out
    assert formatted == [good.with_name("good.component.scss")]


def test_the_real_tree_refuses_only_the_interpolating_components():
    refused = set()
    for path in sorted((REPO / "frontend/src/app").rglob("*.ts")):
        if path.name.endswith(".spec.ts"):
            continue
        try:
            mv.move_file(path, dry_run=True)
        except mv.Refused:
            refused.add(path.relative_to(REPO).as_posix())
    assert refused <= INTERPOLATING
