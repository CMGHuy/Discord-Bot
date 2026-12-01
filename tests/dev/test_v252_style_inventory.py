"""scripts/dev/v252_style_inventory.py: the measured inventory behind v252 §1.3/§1.4."""
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import v252_style_inventory as inv  # noqa: E402

TWO = """
@Component({ selector: 'sb-a', template: `<p>{{ x }}</p>`, styles: [`
  .a { color: red; }
`] })
export class A {}
@Component({
  selector: 'sb-b',
  styles: `.b { transition: color var(--transition); }`,
})
export class B {}
@Component({ selector: 'sb-c', template: '' })
export class C {}
"""


def test_inline_style_blocks_pairs_each_literal_with_its_selector():
    blocks = inv.inline_style_blocks(TWO)
    assert [b.selector for b in blocks] == ["sb-a", "sb-b"]
    assert blocks[0].text.strip() == ".a { color: red; }"
    assert TWO[blocks[1].start:blocks[1].end] == blocks[1].text


def test_an_array_of_literals_joins_and_an_interpolation_is_kept_raw():
    ts = "@Component({ selector: 'sb-x', styles: [`.a{}`, `.b { stroke: var(${T.pos}); }`] })"
    [block] = inv.inline_style_blocks(ts)
    assert ".a{}" in block.text and "${T.pos}" in block.text


def test_media_forms_counts_each_spelling_apart():
    css = "@media (max-width: 639px) {} @media (max-width:639px) {} @media  (max-width: 639px) {}"
    assert inv.media_forms(css) == Counter({"(max-width: 639px)": 2, "(max-width:639px)": 1})


def test_transition_forms_ignores_longhands():
    css = ".a { transition: opacity var(--transition); transition-duration: 1s; } .b{transition:none}"
    assert inv.transition_forms(css) == Counter({"opacity var(--transition)": 1, "none": 1})


def test_forms_ignore_css_comments():
    css = ("/* an @media cannot read var()\n   and transition: all 1s; box-shadow: 0 0 1px red; */\n"
           "@media (max-width: 639px) { .a { transition: none; } }")
    assert inv.media_forms(css) == Counter({"(max-width: 639px)": 1})
    assert inv.transition_forms(css) == Counter({"none": 1})
    assert "0 0 1px red" not in inv.report({"styles.scss": css})


def test_unescape_template_undoes_only_template_escapes():
    assert inv.unescape_template(r"content: '\\2026'; a: \` \${x}") == r"content: '\2026'; a: ` ${x}"
