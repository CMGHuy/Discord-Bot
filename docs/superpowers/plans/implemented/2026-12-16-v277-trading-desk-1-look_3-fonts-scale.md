# v277 — Trading desk, release 1, part 3: IBM Plex and the type scale

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§1.3 Type, Testing and acceptance)
**Index:** [2026-12-16-v277-trading-desk-1-look_0-index.md](2026-12-16-v277-trading-desk-1-look_0-index.md) — Global Constraints, Parallelisation, task ledger and Handoff bind every task here.

Tasks V277-8, V277-8b, V277-9, V277-9b, V277-10. Line numbers are of `main` at `e5a63efbe`; earlier tasks edit some of the
same files first, so **re-find every line by its quoted text**, never by number alone.

What this part settles that the index did not spell out:

- **Source of the fonts.** IBM's own GitHub releases, `@ibm/plex-sans@1.3.6` (`ibm-plex-sans.zip`) and
  `@ibm/plex-mono@2.5.0` (`ibm-plex-mono.zip`). Each zip is checked against the SHA-256 GitHub publishes for the
  asset before anything is unpacked. The static `fonts/complete/woff2/` files are cut with fontTools into the
  `latin` and `latin-ext` ranges `_fonts.scss` already uses for Jost, one file per weight. No font is fetched at run
  time, and nothing reaches a font CDN.
- **Fallback metrics are computed.** `scripts/dev/font_fallback_metrics.py` uses the capsize/next-font method:
  `size-adjust` is the ratio of letter-frequency-weighted average widths, and each override is the hhea metric
  divided by `size-adjust`. The fallback fonts' widths are constants in the script, measured from Windows 11
  `arial.ttf`, `arialbd.ttf`, `cour.ttf` and the Android Roboto v2.138 files. Run against Jost, the method gives
  95.95% for the Arial face, where doctena's measured value was 95.87%.
- **Fallback faces.** "IBM Plex Sans Fallback" covers Arial at weights `400 500` and Arial Bold at `600`; "… Fallback
  Android" covers Roboto and Roboto Bold the same way; "IBM Plex Mono Fallback" is Courier New at `400 600`.
- **Two tasks are split for the 20 KB cap:** V277-8 (vendored files) and V277-8b (metrics script); V277-9 (the Plex
  faces and `fonts.spec.ts`) and V277-9b (Jost deleted, the Python font tests, the tokens and the specs that read them,
  comments, fixture). Every spec passes after each.
- **Plex has no `tnum`.** Its default digits already share one advance. The `tabular-nums` rule stays on every
  numeric reader so that a later face swap cannot misalign a column.
- **`resolved_tokens.json` is regenerated** by V277-9b and V277-10: it carries `font-*` and every `--text-*` size, and
  `resolve-token.spec.ts` holds it equal to the SCSS.

Phases continue from part 2: Phase 5 (fonts), Phase 6 (type scale).

---

# Phase 5 — IBM Plex

### Task V277-8: Vendor IBM Plex Sans and Mono from IBM's release

**Model:** sonnet — a network fetch behind a checksum gate and a fontTools subset, every command and expected value given here.

**Files:**
- Create: `swingbot/admin/static/vendor/plex-sans/` — `ibm-plex-sans-{latin,latin-ext}-{400,500,600}-normal.woff2` (6 files) and `LICENSE.txt`
- Create: `swingbot/admin/static/vendor/plex-mono/` — `ibm-plex-mono-{latin,latin-ext}-{400,500,600}-normal.woff2` (6 files) and `LICENSE.txt`
- Modify: `tests/dev/test_vendored_fonts.py` (Plex checks appended after the Jost ones, which stay until V277-9)

**Interfaces:**
- Consumes: nothing from earlier tasks. Jost stays vendored and declared, untouched.
- Produces: the 12 woff2 files, named `ibm-plex-{sans|mono}-{latin|latin-ext}-{400|500|600}-normal.woff2`, for V277-8b's
  script tests and for V277-9's `@font-face` rules. In `test_vendored_fonts.py` it adds `PLEX_FAMILIES`, `PLEX_WEIGHTS`,
  `PLEX_SUBSETS`, `_plex(family, subset, weight) -> Path`, `PLEX_FILES`, `PLEX_LATIN`, `PLEX_LATIN_EXT` and `_plex_id`,
  which V277-9 keeps and reuses.

- [ ] **Step 1: Write the failing tests**

Append to `tests/dev/test_vendored_fonts.py`, after `test_jetbrains_mono_is_gone_with_its_last_reader`:

```python
# -- v277 §1.3: IBM Plex Sans and Mono --------------------------------------
# Cut by V277-8 from IBM's release zips (@ibm/plex-sans@1.3.6,
# @ibm/plex-mono@2.5.0, checked against GitHub's published SHA-256) into the
# latin and latin-ext ranges _fonts.scss declares, one static file per weight.

PLEX_FAMILIES = {"sans": "IBM Plex Sans", "mono": "IBM Plex Mono"}
PLEX_WEIGHTS = (400, 500, 600)
PLEX_SUBSETS = ("latin", "latin-ext")


def _plex(family: str, subset: str, weight: int) -> Path:
    return VENDOR / f"plex-{family}" / f"ibm-plex-{family}-{subset}-{weight}-normal.woff2"


PLEX_FILES = [
    (family, subset, weight)
    for family in PLEX_FAMILIES for subset in PLEX_SUBSETS for weight in PLEX_WEIGHTS
]
PLEX_LATIN = [(f, s, w) for f, s, w in PLEX_FILES if s == "latin"]
PLEX_LATIN_EXT = [(f, s, w) for f, s, w in PLEX_FILES if s == "latin-ext"]
_plex_id = "{0[0]}-{0[1]}-{0[2]}".format


@pytest.mark.parametrize("family", sorted(PLEX_FAMILIES))
def test_each_plex_directory_holds_its_six_subsets_and_the_licence(family):
    expected = {_plex(family, s, w).name for s in PLEX_SUBSETS for w in PLEX_WEIGHTS} | {"LICENSE.txt"}
    assert {p.name for p in (VENDOR / f"plex-{family}").iterdir()} == expected


@pytest.mark.parametrize("case", PLEX_FILES, ids=_plex_id)
def test_each_plex_file_is_a_real_static_woff2(case):
    path = _plex(*case)
    assert path.read_bytes()[:4] == b"wOF2", path
    assert path.stat().st_size > 8_000, path
    assert "fvar" not in _font(path), path


@pytest.mark.parametrize("case", PLEX_FILES, ids=_plex_id)
def test_each_plex_file_carries_its_family_and_weight(case):
    family, _, weight = case
    font = _font(_plex(*case))
    name = font["name"]
    assert (name.getDebugName(16) or name.getDebugName(1)) == PLEX_FAMILIES[family]
    assert font["OS/2"].usWeightClass == weight


@pytest.mark.parametrize("family", sorted(PLEX_FAMILIES))
def test_the_plex_licence_is_the_sil_ofl_1_1_reserving_plex(family):
    text = (VENDOR / f"plex-{family}" / "LICENSE.txt").read_text(encoding="utf-8")
    assert 'IBM Corp. with Reserved Font Name "Plex"' in text
    assert "SIL Open Font License, Version 1.1" in text


@pytest.mark.parametrize("case", PLEX_LATIN, ids=_plex_id)
def test_each_plex_latin_subset_maps_every_digit_and_the_true_minus(case):
    cmap = _font(_plex(*case)).getBestCmap()
    for code in [ord(d) for d in "0123456789"] + [TRUE_MINUS]:
        assert code in cmap, hex(code)


@pytest.mark.parametrize("case", PLEX_LATIN, ids=_plex_id)
def test_plex_figures_are_tabular_without_a_feature(case):
    """Plex has no `tnum`: its default digits already share one advance."""
    font = _font(_plex(*case))
    cmap, advances = font.getBestCmap(), font["hmtx"]
    assert len({advances[cmap[ord(d)]][0] for d in "0123456789"}) == 1


@pytest.mark.parametrize("weight", PLEX_WEIGHTS)
def test_plex_mono_sets_every_printable_ascii_character_on_one_advance(weight):
    font = _font(_plex("mono", "latin", weight))
    cmap, advances = font.getBestCmap(), font["hmtx"]
    assert len({advances[cmap[code]][0] for code in range(0x21, 0x7F)}) == 1


@pytest.mark.parametrize("case", PLEX_LATIN_EXT, ids=_plex_id)
def test_each_plex_latin_ext_subset_maps_central_european_letters(case):
    cmap = _font(_plex(*case)).getBestCmap()
    for code in (0x0141, 0x0151, 0x015A):  # Ł ő Ś
        assert code in cmap, hex(code)


@pytest.mark.parametrize("case", PLEX_FILES, ids=_plex_id)
def test_no_plex_subset_carries_cyrillic(case):
    """The release files hold Cyrillic; its absence proves the file was subset."""
    assert 0x0416 not in _font(_plex(*case)).getBestCmap()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_vendored_fonts.py`
Expected: the Jost, Inter and JetBrains tests pass; every new Plex test fails with `FileNotFoundError` for `plex-sans`/`plex-mono`.

- [ ] **Step 3: Fetch IBM's release zips and check them against GitHub's published digests**

The downloaded archives are untrusted input. Unpack them into a fresh empty directory, keep the subset script in a
different directory, and run Python with `-I`. The two digests below are the `digest` fields that
`gh api repos/IBM/plex/releases` returned for these assets on 2026-12-21. If either check fails, **stop and report**:
never vendor an unverified file, and never fall back to a CDN or another mirror.

```bash
DL="$(mktemp -d)"; TOOLS="$(mktemp -d)"
curl -fsSL -o "$DL/sans.zip" "https://github.com/IBM/plex/releases/download/%40ibm%2Fplex-sans%401.3.6/ibm-plex-sans.zip"
curl -fsSL -o "$DL/mono.zip" "https://github.com/IBM/plex/releases/download/%40ibm%2Fplex-mono%402.5.0/ibm-plex-mono.zip"
printf '%s  %s\n' \
  a52bd405930040a6bfdb5c8aff67f1b7205538999986e2186d8f8895ca6a5de1 "$DL/sans.zip" \
  6d23f01257663d8cc49a0d64c22ced630b79e0e2a0ac08a0da86e9a38bbc481c "$DL/mono.zip" | sha256sum -c -
gh api 'repos/IBM/plex/releases?per_page=40' --jq '.[] | select(.tag_name=="@ibm/plex-sans@1.3.6" or .tag_name=="@ibm/plex-mono@2.5.0") | .assets[] | select(.name|test("^ibm-plex")) | .digest'
```

Expected: `sans.zip: OK` and `mono.zip: OK`. The `gh` line prints the same two `sha256:` values, which confirms them a
second time against the live release.

```bash
mkdir "$DL/x"
W=fonts/complete/woff2
unzip -q "$DL/sans.zip" 'ibm-plex-sans/LICENSE.txt' "ibm-plex-sans/$W/IBMPlexSans-Regular.woff2" "ibm-plex-sans/$W/IBMPlexSans-Medium.woff2" "ibm-plex-sans/$W/IBMPlexSans-SemiBold.woff2" -d "$DL/x"
unzip -q "$DL/mono.zip" 'ibm-plex-mono/LICENSE.txt' "ibm-plex-mono/$W/IBMPlexMono-Regular.woff2" "ibm-plex-mono/$W/IBMPlexMono-Medium.woff2" "ibm-plex-mono/$W/IBMPlexMono-SemiBold.woff2" -d "$DL/x"
```

- [ ] **Step 4: Cut the subsets into the vendor folders**

Write the subset script into `$TOOLS`, outside the repo and away from the unpacked files:

```bash
cat > "$TOOLS/plex_subset.py" <<'SUBSET_EOF'
"""Cut IBM's static Plex woff2 files into the latin and latin-ext ranges _fonts.scss declares."""
import sys
from pathlib import Path

from fontTools import subset

LATIN = ("U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,"
         "U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD")
LATIN_EXT = ("U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,"
             "U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF")
STYLES = {"Regular": 400, "Medium": 500, "SemiBold": 600}
FAMILIES = {"sans": "IBMPlexSans", "mono": "IBMPlexMono"}


def main(source: Path, vendor: Path) -> None:
    for family, stem in FAMILIES.items():
        folder = vendor / f"plex-{family}"
        folder.mkdir(exist_ok=True)
        for style, weight in STYLES.items():
            for name, ranges in (("latin", LATIN), ("latin-ext", LATIN_EXT)):
                options = subset.Options()
                options.flavor = "woff2"
                options.layout_features = ["*"]
                options.name_IDs = ["*"]
                options.notdef_outline = True
                font = subset.load_font(str(source / f"ibm-plex-{family}/fonts/complete/woff2/{stem}-{style}.woff2"), options)
                subsetter = subset.Subsetter(options)
                subsetter.populate(unicodes=subset.parse_unicodes(ranges))
                subsetter.subset(font)
                target = folder / f"ibm-plex-{family}-{name}-{weight}-normal.woff2"
                subset.save_font(font, str(target), options)
                print(target.name, target.stat().st_size)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
SUBSET_EOF
REPO="$(git rev-parse --show-toplevel)"
python -I "$TOOLS/plex_subset.py" "$DL/x" "$REPO/swingbot/admin/static/vendor"
cp "$DL/x/ibm-plex-sans/LICENSE.txt" "$REPO/swingbot/admin/static/vendor/plex-sans/LICENSE.txt"
cp "$DL/x/ibm-plex-mono/LICENSE.txt" "$REPO/swingbot/admin/static/vendor/plex-mono/LICENSE.txt"
rm -rf "$DL" "$TOOLS"
```

Expected: twelve lines. With fontTools 4.39 the sizes are about 22 KB for a Sans latin file, 16 KB for Sans
latin-ext, 17 KB for Mono latin and 14 KB for Mono latin-ext. Bytes differ slightly between fontTools versions; the
tests check structure, not bytes. The two `LICENSE.txt` files are identical and begin
`Copyright © 2017 IBM Corp. with Reserved Font Name "Plex"`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_vendored_fonts.py`
Expected: all pass (the existing checks plus 61 Plex cases).

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/static/vendor/plex-sans swingbot/admin/static/vendor/plex-mono tests/dev/test_vendored_fonts.py
git commit -m "feat(fonts): vendor IBM Plex Sans and Mono latin and latin-ext subsets from IBM's release (V277-8)"
```

### Task V277-8b: Fallback-metrics script

**Model:** sonnet — one small script and its tests, every expected number given here and checked against a synthetic font.

**Files:**
- Create: `scripts/dev/font_fallback_metrics.py`
- Create: `tests/dev/test_font_fallback_metrics.py` (in the `dev-setup` suite through `tests/dev/`)

**Interfaces:**
- Consumes: V277-8's `swingbot/admin/static/vendor/plex-mono/ibm-plex-mono-latin-400-normal.woff2`.
- Produces: `font_fallback_metrics.fallback_metrics(font_path: Path, fallback: str) -> dict[str, str]`, which returns
  the keys `size-adjust`, `ascent-override`, `descent-override` and `line-gap-override`, each formatted
  `f"{v * 100:.2f}%"` (for example `"99.98%"` or `"0.00%"`). `fallback` is one of `arial`, `arial-bold`, `roboto`,
  `roboto-bold`, `courier-new`; any other value raises `ValueError`. Also `weighted_width(font) -> float` and
  `FALLBACKS: dict[str, Fallback]`. CLI: `python scripts/dev/font_fallback_metrics.py <font> <fallback>` prints four
  `  name: value;` lines. V277-9's `test_vendored_fonts.py` imports `fallback_metrics`.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_font_fallback_metrics.py`:

```python
"""scripts/dev/font_fallback_metrics.py (spec v277 §1.3): the numbers that
scale a local fallback face to a vendored web font. The formula is checked
on a synthetic font built here, so no system font is needed; the vendored
Plex Mono pins the one real result whose arithmetic is exact (a monospace
font has one advance, so the letter weighting cannot move it)."""
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import font_fallback_metrics as ffm  # noqa: E402

LETTERS = "abcdefghijklmnopqrstuvwxyz"
PLEX_MONO_400 = REPO / "swingbot/admin/static/vendor/plex-mono/ibm-plex-mono-latin-400-normal.woff2"


def _probe_font(path: Path, *, advance: int, space: int, ascent: int = 1025,
                descent: int = -275, line_gap: int = 0, upm: int = 1000) -> Path:
    """A TrueType font whose letters all advance `advance` and whose space advances `space`."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    names = [".notdef", "space", *LETTERS]
    builder = FontBuilder(upm, isTTF=True)
    builder.setupGlyphOrder(names)
    builder.setupCharacterMap({32: "space", **{ord(ch): ch for ch in LETTERS}})
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in names})
    builder.setupHorizontalMetrics({name: (space if name == "space" else advance, 0) for name in names})
    builder.setupHorizontalHeader(ascent=ascent, descent=descent, lineGap=line_gap)
    builder.setupNameTable({"familyName": "Probe", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    builder.save(str(path))
    return path


def test_the_letter_table_is_a_full_alphabet_and_the_space_share_a_fraction():
    assert sorted(ffm.LETTER_FREQ) == list(LETTERS)
    assert 0 < ffm.SPACE_SHARE < 1


def test_weighted_width_of_a_uniform_font_is_its_one_advance(tmp_path):
    from fontTools.ttLib import TTFont

    font = TTFont(str(_probe_font(tmp_path / "p.ttf", advance=600, space=600)))
    assert ffm.weighted_width(font) == pytest.approx(600)


def test_weighted_width_counts_the_space_at_its_share(tmp_path):
    from fontTools.ttLib import TTFont

    font = TTFont(str(_probe_font(tmp_path / "p.ttf", advance=500, space=200)))
    assert ffm.weighted_width(font) == pytest.approx(500 * (1 - ffm.SPACE_SHARE) + 200 * ffm.SPACE_SHARE)


def test_a_font_as_wide_as_courier_new_needs_no_size_adjust(tmp_path):
    # Courier New: 1229 of 2048 units per letter; 600.1 of 1000 is the same em width.
    path = _probe_font(tmp_path / "p.ttf", advance=1229, space=1229, upm=2048,
                       ascent=1705, descent=-615)
    assert ffm.fallback_metrics(path, "courier-new") == {
        "size-adjust": "100.00%",
        "ascent-override": "83.25%",
        "descent-override": "30.03%",
        "line-gap-override": "0.00%",
    }


def test_the_overrides_are_divided_by_size_adjust(tmp_path):
    # Half as wide as Courier New: size-adjust 50%, so every override doubles.
    path = _probe_font(tmp_path / "p.ttf", advance=1229, space=1229, upm=4096,
                       ascent=2048, descent=-1024, line_gap=410)
    assert ffm.fallback_metrics(path, "courier-new") == {
        "size-adjust": "50.00%",
        "ascent-override": "100.00%",
        "descent-override": "50.00%",
        "line-gap-override": "20.02%",
    }


def test_an_unknown_fallback_is_refused_with_the_known_names(tmp_path):
    path = _probe_font(tmp_path / "p.ttf", advance=600, space=600)
    with pytest.raises(ValueError, match="arial"):
        ffm.fallback_metrics(path, "helvetica")


def test_the_five_fallbacks_are_the_ones_fonts_scss_uses():
    assert set(ffm.FALLBACKS) == {"arial", "arial-bold", "roboto", "roboto-bold", "courier-new"}
    for name, fallback in ffm.FALLBACKS.items():
        assert fallback.units_per_em == 2048, name
        assert 800 < fallback.avg_width < 1300, name
        assert fallback.source, name


def test_the_vendored_plex_mono_against_courier_new():
    assert ffm.fallback_metrics(PLEX_MONO_400, "courier-new") == {
        "size-adjust": "99.98%",
        "ascent-override": "102.52%",
        "descent-override": "27.50%",
        "line-gap-override": "0.00%",
    }


def test_the_cli_prints_the_four_declarations(capsys):
    assert ffm.main([str(PLEX_MONO_400), "courier-new"]) == 0
    assert capsys.readouterr().out == (
        "  size-adjust: 99.98%;\n"
        "  ascent-override: 102.52%;\n"
        "  descent-override: 27.50%;\n"
        "  line-gap-override: 0.00%;\n"
    )


def test_the_cli_rejects_an_unknown_fallback(capsys):
    with pytest.raises(SystemExit) as exit_info:
        ffm.main([str(PLEX_MONO_400), "helvetica"])
    assert exit_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_font_fallback_metrics.py`
Expected: collection error, `ModuleNotFoundError: No module named 'font_fallback_metrics'`.

- [ ] **Step 3: Write the script**

Create `scripts/dev/font_fallback_metrics.py`. The `FALLBACKS` widths were measured with `weighted_width()` from the
named files on 2026-12-21. The script cannot re-measure them, because CI has none of those fonts.

```python
"""Metric-matched local fallbacks for a vendored web font (spec v277 §1.3).

While a self-hosted face loads (`font-display: swap`) the browser draws the
text in a local font. A local fallback face scaled with `size-adjust` and the
three `*-override` descriptors takes the same box as the real face, so
nothing shifts when it swaps in. This script computes those four values for
one vendored font against one fallback, so `_fonts.scss` declares numbers a
test can recompute (tests/dev/test_vendored_fonts.py), not numbers copied
from someone else's stylesheet.

Method (the one capsize and next/font use):

- `size-adjust` = the font's average advance width / the fallback's, both
  in em. The average is weighted by English letter frequency, with the
  space counted as SPACE_SHARE of all characters, because running text is
  mostly lower-case letters and spaces.
- `ascent-override`, `descent-override`, `line-gap-override` = the font's
  hhea ascent, |descent| and line gap in em, divided by `size-adjust` (the
  overrides apply to the already scaled fallback).

The fallback fonts are not vendored and CI has none of them, so their
weighted widths are constants here, measured once with `weighted_width()`
from the files named beside each entry (2026-12-21).

Usage: python scripts/dev/font_fallback_metrics.py <font.woff2> <fallback>
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

# English letter frequencies in percent (the long-standing Lewand table).
LETTER_FREQ: dict[str, float] = {
    "a": 8.167, "b": 1.492, "c": 2.782, "d": 4.253, "e": 12.702, "f": 2.228,
    "g": 2.015, "h": 6.094, "i": 6.966, "j": 0.153, "k": 0.772, "l": 4.025,
    "m": 2.406, "n": 6.749, "o": 7.507, "p": 1.929, "q": 0.095, "r": 5.987,
    "s": 6.327, "t": 9.056, "u": 2.758, "v": 0.978, "w": 2.360, "x": 0.150,
    "y": 1.974, "z": 0.074,
}
SPACE_SHARE = 0.18


@dataclass(frozen=True)
class Fallback:
    """A local font: its weighted average advance in font units, and its em."""

    avg_width: float
    units_per_em: int
    source: str

    @property
    def em_width(self) -> float:
        return self.avg_width / self.units_per_em


FALLBACKS: dict[str, Fallback] = {
    "arial": Fallback(904.17, 2048, "Windows 11 arial.ttf"),
    "arial-bold": Fallback(977.62, 2048, "Windows 11 arialbd.ttf"),
    "roboto": Fallback(906.92, 2048, "googlefonts/roboto v2.138 roboto-android Roboto-Regular.ttf"),
    "roboto-bold": Fallback(919.62, 2048, "googlefonts/roboto v2.138 roboto-android Roboto-Bold.ttf"),
    "courier-new": Fallback(1229.0, 2048, "Windows 11 cour.ttf"),
}


def weighted_width(font) -> float:
    """The font's frequency-weighted average advance, in font units."""
    cmap = font.getBestCmap()
    advances = font["hmtx"]
    total = sum(LETTER_FREQ.values())
    letters = sum(advances[cmap[ord(ch)]][0] * share for ch, share in LETTER_FREQ.items()) / total
    return letters * (1 - SPACE_SHARE) + advances[cmap[ord(" ")]][0] * SPACE_SHARE


def _pct(value: float) -> str:
    return f"{value * 100:.2f}%"


def fallback_metrics(font_path: Path, fallback: str) -> dict[str, str]:
    """The four @font-face descriptors that scale `fallback` to the font at `font_path`."""
    if fallback not in FALLBACKS:
        raise ValueError(f"unknown fallback {fallback!r}; one of {sorted(FALLBACKS)}")
    from fontTools.ttLib import TTFont

    font = TTFont(str(font_path))
    em = font["head"].unitsPerEm
    ratio = (weighted_width(font) / em) / FALLBACKS[fallback].em_width
    hhea = font["hhea"]
    return {
        "size-adjust": _pct(ratio),
        "ascent-override": _pct(hhea.ascent / em / ratio),
        "descent-override": _pct(abs(hhea.descent) / em / ratio),
        "line-gap-override": _pct(hhea.lineGap / em / ratio),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("font", type=Path)
    parser.add_argument("fallback", choices=sorted(FALLBACKS))
    args = parser.parse_args(argv)
    for name, value in fallback_metrics(args.font, args.fallback).items():
        print(f"  {name}: {value};")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_font_fallback_metrics.py`
Expected: 10 passed.

Then print the five values that V277-9 declares, and compare them with its Step 3 table:

```bash
V=swingbot/admin/static/vendor
python scripts/dev/font_fallback_metrics.py $V/plex-sans/ibm-plex-sans-latin-400-normal.woff2 arial        # 101.23 / 101.26 / 27.17 / 0.00
python scripts/dev/font_fallback_metrics.py $V/plex-sans/ibm-plex-sans-latin-600-normal.woff2 arial-bold   # 96.91 / 105.77 / 28.38 / 0.00
python scripts/dev/font_fallback_metrics.py $V/plex-sans/ibm-plex-sans-latin-400-normal.woff2 roboto       # 100.92 / 101.57 / 27.25 / 0.00
python scripts/dev/font_fallback_metrics.py $V/plex-sans/ibm-plex-sans-latin-600-normal.woff2 roboto-bold  # 103.02 / 99.49 / 26.69 / 0.00
python scripts/dev/font_fallback_metrics.py $V/plex-mono/ibm-plex-mono-latin-400-normal.woff2 courier-new  # 99.98 / 102.52 / 27.50 / 0.00
```

If a value differs, the vendored files differ from the ones this plan measured. Put the printed values in the task
report: V277-9 must declare those values, not the table's.

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (every function here is well under 15).

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/font_fallback_metrics.py tests/dev/test_font_fallback_metrics.py
git commit -m "feat(fonts): compute metric-matched fallback faces from the vendored files (V277-8b)"
```

### Task V277-9: Plex faces in `_fonts.scss`

**Model:** sonnet — a file replacement with every byte given and its spec rewritten to match; one judgement call (stop if V277-8b printed different numbers).

**Files:**
- Modify: `frontend/src/styles/_fonts.scss` (whole file replaced: the Jost faces go, the Plex faces and fallbacks come in)
- Modify: `frontend/src/app/ui/fonts.spec.ts` (preamble and the first two describes; the `v240 §2: the font tokens` describe stays until V277-9b)

**Interfaces:**
- Consumes: V277-8's 12 files; the five values V277-8b Step 4 printed.
- Produces: `@font-face` families `"IBM Plex Sans"` and `"IBM Plex Mono"` (weights 400, 500 and 600, each with a
  latin-ext face and a latin face), `"IBM Plex Sans Fallback"` and `"IBM Plex Sans Fallback Android"` (weights `400 500`
  and `600`), and `"IBM Plex Mono Fallback"` (`400 600`). V277-9b points the tokens at them, deletes the Jost files and
  checks these numbers against `fallback_metrics`. Until V277-9b lands, `--font-sans` still names `"Jost"`, which no
  face declares any more, so between the two commits the SPA draws in `system-ui`. Both commits ship in the same merge.

- [ ] **Step 1: Write the failing test**

In `frontend/src/app/ui/fonts.spec.ts`, replace everything from the first line down to the end of the
`describe('v240 §2: the metric-matched fallback faces', …)` block with the code below. The last describe,
`describe('v240 §2: the font tokens', …)`, stays exactly as it is.

```ts
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { stripComments } from './testing/all-sources';
import { resolveToken } from './testing/resolve-token';

/**
 * Spec v277 §1.3: IBM Plex Sans sets words and IBM Plex Mono sets figures,
 * self-hosted, with metric-matched local fallback faces. Read as TEXT from
 * process.cwd() (frontend/), like tokens.spec.ts: an Angular `?raw` import
 * of a .css returns a style object, not the source.
 */
const FONTS = stripComments(readFileSync(join(process.cwd(), 'src/styles/_fonts.scss'), 'utf8'));
const TOKENS = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');

/** Every @font-face body, in file order. */
const FACES = [...FONTS.matchAll(/@font-face\s*\{([^}]*)\}/g)].map(([, body]) => body);

/** One declaration's value inside a face body, trimmed; undefined when absent. */
const prop = (body: string, name: string) =>
  body.match(new RegExp(`(?:^|[;\\s])${name}:\\s*([^;]+);`))?.[1].trim();

/** The fontsource latin and latin-ext ranges; V277-8 cut the Plex subsets to exactly these. */
const LATIN =
  'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD';
const LATIN_EXT =
  'U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF';

const FAMILIES = { sans: '"IBM Plex Sans"', mono: '"IBM Plex Mono"' } as const;
const WEIGHTS = ['400', '500', '600'] as const;
const SUBSETS = [['latin-ext', LATIN_EXT], ['latin', LATIN]] as const;
const PLEX_CASES = (Object.keys(FAMILIES) as (keyof typeof FAMILIES)[]).flatMap((family) =>
  WEIGHTS.flatMap((weight) => SUBSETS.map(([subset, range]) => ({
    family, weight, range,
    file: `/static/vendor/plex-${family}/ibm-plex-${family}-${subset}-${weight}-normal.woff2`,
  }))));

describe('v277 §1.3: IBM Plex Sans and Mono are the two faces', () => {
  const families: string[] = Object.values(FAMILIES);
  const plex = FACES.filter((body) => families.includes(prop(body, 'font-family') ?? ''));

  it('declares seventeen faces: twelve Plex subsets and five fallbacks', () => {
    expect(FACES).toHaveLength(17);
    expect(plex).toHaveLength(12);
  });

  it.each(PLEX_CASES)('declares $file at weight $weight, swap, with its unicode-range', ({ family, weight, range, file }) => {
    const face = plex.find((body) => body.includes(`"${file}"`)) ?? '';
    expect(prop(face, 'font-family')).toBe(FAMILIES[family]);
    expect(prop(face, 'src')).toBe(`url("${file}") format("woff2")`);
    expect(prop(face, 'font-style')).toBe('normal');
    expect(prop(face, 'font-weight')).toBe(weight);
    expect(prop(face, 'font-display')).toBe('swap');
    expect(prop(face, 'unicode-range')).toBe(range);
  });

  it('declares latin-ext before latin at each weight, so latin wins the code points both list', () => {
    for (let i = 0; i < PLEX_CASES.length; i += 2) {
      expect(FONTS.indexOf(PLEX_CASES[i].file)).toBeLessThan(FONTS.indexOf(PLEX_CASES[i + 1].file));
    }
  });

  it('declares only the weights 400, 500 and 600', () => {
    for (const body of FACES) {
      for (const weight of (prop(body, 'font-weight') ?? '').split(' ')) {
        expect(WEIGHTS as readonly string[], body).toContain(weight);
      }
    }
  });

  it('declares no Jost, Inter or JetBrains Mono face', () => {
    expect(FONTS).not.toMatch(/Jost|Inter|JetBrains/);
  });

  it('points every url() at a vendored file Flask serves from swingbot/admin/static', () => {
    const urls = [...FONTS.matchAll(/url\("([^"]+)"\)/g)].map(([, url]) => url);
    expect(urls).toHaveLength(12);
    for (const url of urls) {
      expect(/^\/static\/vendor\/plex-(sans|mono)\//.test(url), url).toBe(true);
      expect(existsSync(join(process.cwd(), '..', 'swingbot/admin', url)), url).toBe(true);
    }
  });
});

/** Spec v277 §1.3: from `python scripts/dev/font_fallback_metrics.py <latin file> <fallback>`;
 *  tests/dev/test_vendored_fonts.py recomputes every value from the vendored files. */
describe('v277 §1.3: the metric-matched fallback faces', () => {
  const FALLBACKS: [family: string, weight: string, src: string, size: string, ascent: string, descent: string][] = [
    ['"IBM Plex Sans Fallback"', '400 500', 'local("Arial"), local("ArialMT")', '101.23%', '101.26%', '27.17%'],
    ['"IBM Plex Sans Fallback"', '600', 'local("Arial Bold"), local("Arial-BoldMT")', '96.91%', '105.77%', '28.38%'],
    ['"IBM Plex Sans Fallback Android"', '400 500', 'local("Roboto"), local("Roboto Regular"), local("Roboto-Regular")', '100.92%', '101.57%', '27.25%'],
    ['"IBM Plex Sans Fallback Android"', '600', 'local("Roboto Bold"), local("Roboto-Bold")', '103.02%', '99.49%', '26.69%'],
    ['"IBM Plex Mono Fallback"', '400 600', 'local("Courier New"), local("CourierNewPSMT")', '99.98%', '102.52%', '27.50%'],
  ];

  for (const [family, weight, src, size, ascent, descent] of FALLBACKS) {
    it(`${family} ${weight} matches Plex's metrics`, () => {
      const face = FACES.find((body) => prop(body, 'font-family') === family && prop(body, 'font-weight') === weight) ?? '';
      expect(face, `${family} ${weight}`).not.toBe('');
      expect(prop(face, 'src')).toBe(src);
      expect(prop(face, 'font-style')).toBe('normal');
      expect(prop(face, 'size-adjust')).toBe(size);
      expect(prop(face, 'ascent-override')).toBe(ascent);
      expect(prop(face, 'descent-override')).toBe(descent);
      expect(prop(face, 'line-gap-override')).toBe('0.00%');
    });
  }
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/fonts.spec.ts`
Expected: FAIL — six faces instead of seventeen, no Plex face, no Plex fallback, and `Jost` is still present. The token
describe still passes.

- [ ] **Step 3: Replace `_fonts.scss`**

The fallback numbers below are the ones V277-8b Step 4 printed when this plan was written. If that task reported other
values, use its values here and in `fonts.spec.ts`. V277-9b's Python test recomputes them either way.

Replace the whole of `frontend/src/styles/_fonts.scss` with:

```scss
/* The admin's two families, IBM Plex Sans for words and IBM Plex Mono for
 * figures, declared for the SPA (spec v277 §1.3; they replace v240's face).
 *
 * The woff2 files are served by Flask out of `swingbot/admin/static/vendor/`
 * and are NOT bundled: absolute `/static/...` URLs, which the build leaves
 * alone. Zero CDN (spec v13) -- the admin has to work on a box with no
 * outbound internet, so nothing here may reach a third-party font host.
 *
 * Static files, one per weight (400, 500, 600) and subset, cut by V277-8
 * from IBM's own release zips (@ibm/plex-sans@1.3.6, @ibm/plex-mono@2.5.0),
 * SIL OFL 1.1 (vendor/plex-*/LICENSE.txt), to the latin and latin-ext
 * ranges below. latin-ext is declared first so latin wins the code points
 * both list. The latin files hold the digits and U+2212; Plex's default
 * digits already share one advance. tests/dev/test_vendored_fonts.py pins
 * both. vendor/inter/ stays only because
 * swingbot/core/charts/chart_style.py names it for the Discord PNGs.
 *
 * The "... Fallback" families are local faces (Arial, Roboto on Android,
 * Courier New) scaled to Plex's metrics, so text set in a fallback while
 * Plex loads takes the same box and nothing shifts when Plex swaps in
 * (font-display: swap). The numbers come from
 * `python scripts/dev/font_fallback_metrics.py <latin file> <fallback>`;
 * tests/dev/test_vendored_fonts.py recomputes them, so edit both together.
 *
 * Declared here rather than `<link>`-ed from index.html on purpose: the build
 * tries to resolve a `<link rel=stylesheet>` at build time to inline it,
 * cannot find `/static/...` on disk, and warns on every single build -- which
 * is how a project teaches itself to ignore build warnings.
 */

@font-face {
  font-family: "IBM Plex Sans";
  font-style: normal;
  font-weight: 400;
  font-display: swap;
  src: url("/static/vendor/plex-sans/ibm-plex-sans-latin-ext-400-normal.woff2") format("woff2");
  unicode-range: U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF;
}
@font-face {
  font-family: "IBM Plex Sans";
  font-style: normal;
  font-weight: 400;
  font-display: swap;
  src: url("/static/vendor/plex-sans/ibm-plex-sans-latin-400-normal.woff2") format("woff2");
  unicode-range: U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD;
}
@font-face {
  font-family: "IBM Plex Sans";
  font-style: normal;
  font-weight: 500;
  font-display: swap;
  src: url("/static/vendor/plex-sans/ibm-plex-sans-latin-ext-500-normal.woff2") format("woff2");
  unicode-range: U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF;
}
@font-face {
  font-family: "IBM Plex Sans";
  font-style: normal;
  font-weight: 500;
  font-display: swap;
  src: url("/static/vendor/plex-sans/ibm-plex-sans-latin-500-normal.woff2") format("woff2");
  unicode-range: U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD;
}
@font-face {
  font-family: "IBM Plex Sans";
  font-style: normal;
  font-weight: 600;
  font-display: swap;
  src: url("/static/vendor/plex-sans/ibm-plex-sans-latin-ext-600-normal.woff2") format("woff2");
  unicode-range: U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF;
}
@font-face {
  font-family: "IBM Plex Sans";
  font-style: normal;
  font-weight: 600;
  font-display: swap;
  src: url("/static/vendor/plex-sans/ibm-plex-sans-latin-600-normal.woff2") format("woff2");
  unicode-range: U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD;
}

@font-face {
  font-family: "IBM Plex Mono";
  font-style: normal;
  font-weight: 400;
  font-display: swap;
  src: url("/static/vendor/plex-mono/ibm-plex-mono-latin-ext-400-normal.woff2") format("woff2");
  unicode-range: U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF;
}
@font-face {
  font-family: "IBM Plex Mono";
  font-style: normal;
  font-weight: 400;
  font-display: swap;
  src: url("/static/vendor/plex-mono/ibm-plex-mono-latin-400-normal.woff2") format("woff2");
  unicode-range: U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD;
}
@font-face {
  font-family: "IBM Plex Mono";
  font-style: normal;
  font-weight: 500;
  font-display: swap;
  src: url("/static/vendor/plex-mono/ibm-plex-mono-latin-ext-500-normal.woff2") format("woff2");
  unicode-range: U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF;
}
@font-face {
  font-family: "IBM Plex Mono";
  font-style: normal;
  font-weight: 500;
  font-display: swap;
  src: url("/static/vendor/plex-mono/ibm-plex-mono-latin-500-normal.woff2") format("woff2");
  unicode-range: U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD;
}
@font-face {
  font-family: "IBM Plex Mono";
  font-style: normal;
  font-weight: 600;
  font-display: swap;
  src: url("/static/vendor/plex-mono/ibm-plex-mono-latin-ext-600-normal.woff2") format("woff2");
  unicode-range: U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF;
}
@font-face {
  font-family: "IBM Plex Mono";
  font-style: normal;
  font-weight: 600;
  font-display: swap;
  src: url("/static/vendor/plex-mono/ibm-plex-mono-latin-600-normal.woff2") format("woff2");
  unicode-range: U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD;
}

@font-face {
  font-family: "IBM Plex Sans Fallback";
  font-style: normal;
  font-weight: 400 500;
  src: local("Arial"), local("ArialMT");
  size-adjust: 101.23%;
  ascent-override: 101.26%;
  descent-override: 27.17%;
  line-gap-override: 0.00%;
}
@font-face {
  font-family: "IBM Plex Sans Fallback";
  font-style: normal;
  font-weight: 600;
  src: local("Arial Bold"), local("Arial-BoldMT");
  size-adjust: 96.91%;
  ascent-override: 105.77%;
  descent-override: 28.38%;
  line-gap-override: 0.00%;
}
@font-face {
  font-family: "IBM Plex Sans Fallback Android";
  font-style: normal;
  font-weight: 400 500;
  src: local("Roboto"), local("Roboto Regular"), local("Roboto-Regular");
  size-adjust: 100.92%;
  ascent-override: 101.57%;
  descent-override: 27.25%;
  line-gap-override: 0.00%;
}
@font-face {
  font-family: "IBM Plex Sans Fallback Android";
  font-style: normal;
  font-weight: 600;
  src: local("Roboto Bold"), local("Roboto-Bold");
  size-adjust: 103.02%;
  ascent-override: 99.49%;
  descent-override: 26.69%;
  line-gap-override: 0.00%;
}
@font-face {
  font-family: "IBM Plex Mono Fallback";
  font-style: normal;
  font-weight: 400 600;
  src: local("Courier New"), local("CourierNewPSMT");
  size-adjust: 99.98%;
  ascent-override: 102.52%;
  descent-override: 27.50%;
  line-gap-override: 0.00%;
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/fonts.spec.ts --include src/app/ui/primitives.spec.ts`
Expected: all pass. `primitives.spec.ts` is included because its colour gate reads every `.scss`; the new file holds no
hex value.

Run: `python scripts/dev/testrun.py file tests/dev/test_vendored_fonts.py`
Expected: all pass. Its JetBrains check reads `_fonts.scss`, and the Jost files stay on disk until V277-9b.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/styles/_fonts.scss frontend/src/app/ui/fonts.spec.ts
git commit -m "feat(fonts): declare IBM Plex Sans and Mono with computed fallback faces (V277-9)"
```

### Task V277-9b: Font tokens on Plex; Jost deleted; the readers that named it

**Model:** sonnet — token values, test rewrites and comments, each given as old text and new text; a fixture regenerated by its script.

**Files:**
- Delete: `swingbot/admin/static/vendor/jost/` (two woff2 files and `LICENSE.txt`)
- Modify: `tests/dev/test_vendored_fonts.py` (module head rewritten, Jost tests deleted, fallback-face tests appended; V277-8's Plex block kept)
- Modify: `frontend/src/styles/_tokens.scss` (the `--font-*` block and its comments)
- Modify: `frontend/src/app/ui/fonts.spec.ts` (the token describe)
- Modify: `frontend/src/app/ui/tokens.spec.ts` (`v179: one numeric face`, `v186: the display-figure tokens`)
- Modify: `tests/charts/resolved_tokens.json` (regenerated by `scripts/dev/dump_tokens.py`)
- Modify (comments only): `frontend/src/app/ui/type-gates.spec.ts`, `frontend/src/styles.scss`, `frontend/src/app/ui/layout.panel.component.scss`, `frontend/src/app/ui/metric-card.component.scss`
- Modify: `requirements.txt` (the Brotli comment)

**Interfaces:**
- Consumes: V277-9's faces; V277-8b's `fallback_metrics`; V277-8's `_plex` and `PLEX_*` helpers in `test_vendored_fonts.py`.
- Produces: `--font-sans: "IBM Plex Sans", "IBM Plex Sans Fallback", "IBM Plex Sans Fallback Android", system-ui, sans-serif`;
  `--font-mono: "IBM Plex Mono", "IBM Plex Mono Fallback", ui-monospace, monospace`; `--font-num: var(--font-mono)`;
  `--font-figure: var(--font-mono)`. After this task no source outside `docs/` and `version_history.json` names Jost.

- [ ] **Step 1: Write the failing tests**

In `tests/dev/test_vendored_fonts.py`, replace everything from the first line down to the end of
`test_jetbrains_mono_is_gone_with_its_last_reader` with the block below. This deletes `JOST_*`, `_gsub_features` and
the five Jost tests; V277-8's Plex block covers what they checked. Keep the Plex block after it unchanged.

```python
"""The vendored admin fonts (spec v277 §1.3, after v240 §2).

IBM Plex Sans sets words and IBM Plex Mono sets figures, self-hosted under
swingbot/admin/static/vendor/plex-sans/ and plex-mono/. These tests open
the woff2 files with fontTools, so a future swap of the files cannot
silently lose a weight, the digits, the true minus (U+2212) or the
one-advance figures that keep columns aligned. The latin-ext subsets hold
no digits: figures always come from the latin files.

_fonts.scss's fallback faces must declare exactly what
scripts/dev/font_fallback_metrics.py computes from the vendored files.

`vendor/inter/` stays while swingbot/core/charts/chart_style.py names
`inter-500.woff2` for the Discord chart PNGs.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "swingbot/admin/static/vendor"
FONTS_SCSS = ROOT / "frontend/src/styles/_fonts.scss"
TRUE_MINUS = 0x2212

sys.path.insert(0, str(ROOT / "scripts" / "dev"))

from font_fallback_metrics import fallback_metrics  # noqa: E402


def _font(path: Path):
    from fontTools.ttLib import TTFont
    return TTFont(str(path))


def test_brotli_is_installed_so_woff2_can_be_read():
    import brotli  # noqa: F401  (requirements.txt, test-only)


def test_the_inter_file_the_discord_charts_name_is_still_vendored():
    assert (VENDOR / "inter" / "inter-500.woff2").is_file()


def test_jetbrains_mono_is_gone_with_its_last_reader():
    """Spec v240 §2: _fonts.scss was its only reader; deleted after the tnum check."""
    assert not (VENDOR / "jetbrains-mono").exists()
    assert "jetbrains" not in FONTS_SCSS.read_text(encoding="utf-8").lower()


def test_jost_is_gone_with_its_last_reader():
    """Spec v277 §1.3: the Jost files go when nothing reads them."""
    assert not (VENDOR / "jost").exists()
    assert "jost" not in FONTS_SCSS.read_text(encoding="utf-8").lower()
```

Append at the end of the file:

```python
# -- the fallback faces declare what the script computes ---------------------

FALLBACK_FACES = {
    ('"IBM Plex Sans Fallback"', "400 500"): (("sans", "latin", 400), "arial"),
    ('"IBM Plex Sans Fallback"', "600"): (("sans", "latin", 600), "arial-bold"),
    ('"IBM Plex Sans Fallback Android"', "400 500"): (("sans", "latin", 400), "roboto"),
    ('"IBM Plex Sans Fallback Android"', "600"): (("sans", "latin", 600), "roboto-bold"),
    ('"IBM Plex Mono Fallback"', "400 600"): (("mono", "latin", 400), "courier-new"),
}


def _faces() -> list[dict[str, str]]:
    """Every @font-face in _fonts.scss as {descriptor: value}, comments removed."""
    css = re.sub(r"/\*.*?\*/", "", FONTS_SCSS.read_text(encoding="utf-8"), flags=re.S)
    faces = []
    for body in re.findall(r"@font-face\s*\{([^}]*)\}", css):
        pairs = (decl.split(":", 1) for decl in body.split(";") if ":" in decl)
        faces.append({key.strip(): value.strip() for key, value in pairs})
    return faces


def test_the_fallback_faces_are_exactly_these_five():
    declared = {(f["font-family"], f["font-weight"]) for f in _faces() if "Fallback" in f["font-family"]}
    assert declared == set(FALLBACK_FACES)


@pytest.mark.parametrize("key", sorted(FALLBACK_FACES), ids=lambda k: f"{k[0]} {k[1]}")
def test_each_fallback_face_declares_what_the_script_computes(key):
    (plex, fallback) = FALLBACK_FACES[key]
    face = next(f for f in _faces() if (f["font-family"], f["font-weight"]) == key)
    expected = fallback_metrics(_plex(*plex), fallback)
    assert {name: face.get(name) for name in expected} == expected
```

In `frontend/src/app/ui/fonts.spec.ts`, replace the whole `describe('v240 §2: the font tokens', …)` block with:

```ts
describe('v277 §1.3: the font tokens', () => {
  const SANS = '"IBM Plex Sans", "IBM Plex Sans Fallback", "IBM Plex Sans Fallback Android", system-ui, sans-serif';
  const MONO = '"IBM Plex Mono", "IBM Plex Mono Fallback", ui-monospace, monospace';

  it.each([
    { token: '--font-sans', declaration: /^\s*--font-sans: "IBM Plex Sans", "IBM Plex Sans Fallback", "IBM Plex Sans Fallback Android", system-ui, sans-serif;/m, resolved: SANS },
    { token: '--font-mono', declaration: /^\s*--font-mono: "IBM Plex Mono", "IBM Plex Mono Fallback", ui-monospace, monospace;/m, resolved: MONO },
    { token: '--font-num', declaration: /^\s*--font-num: var\(--font-mono\);/m, resolved: MONO },
    { token: '--font-figure', declaration: /^\s*--font-figure: var\(--font-mono\);/m, resolved: MONO },
  ])('declares $token and resolves it to its Plex family', ({ token, declaration, resolved }) => {
    expect(TOKENS).toMatch(declaration);
    expect(resolveToken(token)).toBe(resolved);
  });

  it('names only families that _fonts.scss declares, and every one of them', () => {
    const declared = new Set(FACES.map((body) => prop(body, 'font-family')));
    const named = `${SANS}, ${MONO}`.split(', ').filter((family) => family.startsWith('"'));
    expect(new Set(named)).toEqual(declared);
  });
});
```

In `frontend/src/app/ui/tokens.spec.ts`, replace the `v179: one numeric face` block, including the two doc comments
above it (`/** v179 §3.3: every numeric value uses one tabular face, named once. */` and the `v240 §2` one), with:

```ts
/** v179 §3.3: every numeric value uses one face, named once. v277 §1.3: that
 *  face is IBM Plex Mono, through --font-mono; words are set in Plex Sans. */
describe('v179: one numeric face', () => {
  it('declares --font-num through --font-mono, which is Plex Mono, not the words face', () => {
    expect(CSS).toMatch(/^\s*--font-num:\s*var\(--font-mono\);/m);
    expect(resolveToken('--font-num')).toBe(resolveToken('--font-mono'));
    expect(resolveToken('--font-mono')).toMatch(/^"IBM Plex Mono", /);
    expect(resolveToken('--font-mono')).not.toBe(resolveToken('--font-sans'));
  });
});
```

In the `v186: the display-figure tokens` describe of the same file:
- in `FIGURE`, `'--font-figure': 'var(--font-sans)',` becomes `'--font-figure': 'var(--font-mono)',`
- in `it('reaches jsdom through the regenerated fixture', …)`, `expect(resolveToken('--font-figure')).toBe(resolveToken('--font-sans'));` becomes `expect(resolveToken('--font-figure')).toBe(resolveToken('--font-mono'));`

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_vendored_fonts.py`
Expected: FAIL in `test_jost_is_gone_with_its_last_reader` only (`vendor/jost` still exists). The fallback-face cases
pass, because V277-9 declared the numbers this function computes.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/fonts.spec.ts --include src/app/ui/tokens.spec.ts`
Expected: FAIL — the four token cases, the family-set test, `v179: one numeric face` and two `v186` tests.

- [ ] **Step 3: Delete Jost and point the tokens at Plex**

```bash
git rm -r -q swingbot/admin/static/vendor/jost
```

In `frontend/src/styles/_tokens.scss`, replace this text (in the first `:root`, after the type banner):

```scss
  /* v240 §2 -- Jost, self-hosted (styles/_fonts.scss), is the one face for
     every piece of text, numbers included. The two fallback families are
     local faces scaled to Jost's metrics, so a slow load does not shift the
     layout. --font-mono stays as a name (labels and code samples read it)
     but is an alias now: there is no mono face. */
  --font-sans: "Jost", "Jost Fallback", "Jost Fallback Android", system-ui, sans-serif;
  --font-mono: var(--font-sans);
  /* v179 §3.3 -- the one face for every numeric value (.num, stat values,
     key/value figures). Named separately from --font-mono so a figure says
     "I am a number", not "I am code". Jost is proportional: digits align
     down a column only through `font-variant-numeric: tabular-nums` (its
     tnum feature, pinned by tests/dev/test_vendored_fonts.py), which every
     rule that reads this token sets (v240 §2 gate). */
  --font-num: var(--font-mono);
  /* v186 D4 -- the face for DISPLAY figures: a tile value, a panel total,
     the portfolio hero. Jost 600 with slight negative tracking; each
```

with:

```scss
  /* v277 §1.3 -- IBM Plex Sans sets words and IBM Plex Mono sets figures,
     both self-hosted (styles/_fonts.scss), weights 400, 500 and 600 only.
     Each family's fallbacks are local faces scaled to Plex's metrics, so a
     slow load does not shift the layout. */
  --font-sans: "IBM Plex Sans", "IBM Plex Sans Fallback", "IBM Plex Sans Fallback Android", system-ui, sans-serif;
  --font-mono: "IBM Plex Mono", "IBM Plex Mono Fallback", ui-monospace, monospace;
  /* v179 §3.3 -- the one face for every numeric value (.num, stat values,
     key/value figures). Named separately from --font-mono so a figure says
     "I am a number", not "I am code"; both are Plex Mono since v277. Its
     digits share one advance, and every rule that reads this token still
     sets `font-variant-numeric: tabular-nums` (type-gates.spec.ts), so a
     later face swap cannot misalign a column. */
  --font-num: var(--font-mono);
  /* v186 D4 -- the face for DISPLAY figures: a tile value, a panel total,
     the portfolio hero. Plex Mono 600 with slight negative tracking; each
```

and, a few lines below, `  --font-figure: var(--font-sans);` with `  --font-figure: var(--font-mono);`. These comments
are inside the bare `:root`, which `dump_tokens.py` and `resolve-token.ts` parse, so they must contain no `{` or `}`.
The text above has none.

- [ ] **Step 4: Reword the comments and requirements that named Jost**

- `frontend/src/app/ui/type-gates.spec.ts`, in the header comment, replace
  ```text
   * - tabular: Jost is proportional, so a rule that reads --font-num or
   *   --font-mono, or styles a .num cell, sets
   *   `font-variant-numeric: tabular-nums` (index Decision 4: everywhere, no
   *   exemptions; it changes only digits).
  ```
  with
  ```text
   * - tabular: a rule that reads --font-num or --font-mono, or styles a .num
   *   cell, sets `font-variant-numeric: tabular-nums` (index Decision 4:
   *   everywhere, no exemptions; it changes only digits). IBM Plex's digits
   *   already share one advance (v277), so today it changes nothing; it
   *   stays so a later face swap cannot misalign a column.
  ```
- `frontend/src/styles.scss`, above `.sb-label`: replace `in --font-mono, which is Jost since v240 (a variable face: every weight` and the next line `exists, nothing is synthesised). */` with
  ```text
   * in --font-mono, which is IBM Plex Mono since v277 (static 400, 500 and
   * 600 files are vendored, so nothing is synthesised). */
  ```
- `frontend/src/app/ui/layout.panel.component.scss`: replace
  ```text
     sb-panel-header's h2: sentence case as given, Jost 600. v195 Phase 2:
     at the 13px table step (spec §1.3), a step under the 14px body so the
  ```
  with
  ```text
     sb-panel-header's h2: sentence case as given, IBM Plex Sans 600. v195
     Phase 2: at the table step (spec §1.3), a step under the body so the
  ```
- `frontend/src/app/ui/metric-card.component.scss`: replace `in the old code face); Jost since v240. */` with `in the old code face); IBM Plex Mono since v277. */`
- `requirements.txt`: replace the two lines `# v240 §2: fontTools (installed with matplotlib) needs Brotli to open the` / `# vendored Jost woff2 files in tests/dev/test_vendored_fonts.py.` with
  ```text
  # v240 §2, v277 §1.3: fontTools (installed with matplotlib) needs Brotli to read
  # woff2: the vendored IBM Plex files in tests/dev/test_vendored_fonts.py and
  # scripts/dev/font_fallback_metrics.py.
  ```

- [ ] **Step 5: Regenerate the token fixture**

```bash
python scripts/dev/dump_tokens.py
python scripts/dev/dump_tokens.py --check
git diff --stat tests/charts/resolved_tokens.json
```

Expected: `--check` exits 0. The diff changes exactly four lines: `font-figure`, `font-mono` and `font-num` read
`"\"IBM Plex Mono\", \"IBM Plex Mono Fallback\", ui-monospace, monospace"`, and `font-sans` reads
`"\"IBM Plex Sans\", \"IBM Plex Sans Fallback\", \"IBM Plex Sans Fallback Android\", system-ui, sans-serif"`. The Discord
`THEME` digest in `test_chart_theme.py` covers colours only, so no `STYLE_PINS` row is needed.

```bash
git grep -n -i "jost" -- . ':!docs' ':!swingbot/admin/version_history.json'
```

Expected: no output.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_vendored_fonts.py`
Expected: all pass.

Run: `python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py`
Expected: all pass.

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/fonts.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/ui/figure.spec.ts --include src/app/ui/metric-card.spec.ts --include src/app/ui/layout.spec.ts`
Expected: all pass. `resolve-token.spec.ts` holds the fixture equal to the SCSS. `type-gates.spec.ts` still finds
`tabular-nums` on every `--font-mono` reader, because its gate already counted `--font-mono` as a numeric face.

- [ ] **Step 7: Commit**

```bash
git status --short swingbot/admin/static/vendor/jost   # three "D " lines, staged by Step 3's git rm
git add tests/dev/test_vendored_fonts.py frontend/src/styles/_tokens.scss frontend/src/app/ui/fonts.spec.ts \
  frontend/src/app/ui/tokens.spec.ts tests/charts/resolved_tokens.json frontend/src/app/ui/type-gates.spec.ts \
  frontend/src/styles.scss frontend/src/app/ui/layout.panel.component.scss frontend/src/app/ui/metric-card.component.scss \
  requirements.txt
git commit -m "feat(fonts): font tokens read IBM Plex Sans and Mono; delete Jost and its last readers (V277-9b)"
```

# Phase 6 — The type scale

### Task V277-10: Type scale and the 12.5px floor gate

**Model:** sonnet — nine token values, one new source gate with its predicates tested, and test titles renamed; every value given here.

**Files:**
- Modify: `frontend/src/styles/_tokens.scss` (the nine `--text-*` sizes, the comfortable `--text-table`, the type comments)
- Modify: `frontend/src/app/ui/tokens.spec.ts` (`v80 D3` metric and hero, the `v195` floor describe replaced, the density expectations)
- Modify: `frontend/src/app/ui/type-gates.spec.ts` (`TEXT_SCALES`, the floor gate)
- Modify: `tests/charts/resolved_tokens.json` (regenerated)
- Modify: `frontend/src/app/ui/chart/chart-theme.ts` (`TICK_FALLBACK_PX` 12 → 12.5) and `frontend/src/app/ui/chart/chart-theme.spec.ts`
- Modify (test titles naming an old size): `frontend/src/app/ui/layout.spec.ts`, `frontend/src/app/ui/panel-header.spec.ts`, `frontend/src/app/ui/text-styles.spec.ts`, `frontend/src/app/ui/register.spec.ts`, `frontend/src/app/shell/phone-tab-bar.spec.ts`

**Interfaces:**
- Consumes: V277-9b's `_tokens.scss`, `tokens.spec.ts` and `resolved_tokens.json` (font lines already Plex).
- Produces: at 100%, micro 12.5, chip 12.5, table 13.5, body 14, control 14 (16 in the touch block), subhead 15, title 20,
  metric 22, hero 38 (px). `--text-micro`/`--text-chip`: `max(12.5px, calc(12.5px * var(--text-scale)))`;
  `--text-table`: `max(12.5px, calc(13.5px * var(--text-scale)))`; comfortable `--text-table`:
  `max(12.5px, calc(14px * var(--text-scale)))`. In `type-gates.spec.ts`: `const TEXT_SCALES = [0.9, 1, 1.1, 1.25] as const`,
  `const TEXT_FLOOR_PX = 12.5`, `textSizeDeclarations(css)`, `textPx(value, scale)`, `belowFloor(css)` and the test
  `'no text token below 12.5px at any text scale'`. V277-11 adds its gates beside these and may reuse them.
  `chart-theme.ts` `TICK_FALLBACK_PX = 12.5`.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/type-gates.spec.ts`, add at the top, above the `vitest` import:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
```

and append at the end of the file:

```ts
/**
 * Spec v277 §1.3: no text token below 12.5px at any text scale. The shell's
 * Text control steps --text-scale through ZOOM_CHOICES (shell.ts), and every
 * --text-* size declared anywhere in _tokens.scss (the bare :root, the touch
 * block, the comfortable density) stays at or above the floor at every step.
 * Micro, chip and table carry the floor inside the token as max(12.5px, ...);
 * the others clear it by size. A size in any other shape fails loudly.
 */
const TEXT_SCALES = [0.9, 1, 1.1, 1.25] as const;
const TEXT_FLOOR_PX = 12.5;

/** Every --text-* declaration whose value holds a px size, in any block, comments removed. */
function textSizeDeclarations(css: string): { name: string; value: string }[] {
  return [...stripComments(css).matchAll(/(--text-[a-z-]+):\s*([^;]+);/g)]
    .map(([, name, value]) => ({ name, value: value.trim() }))
    .filter(({ value }) => /\dpx/.test(value));
}

/** Pixels at `scale` for `calc(Npx * var(--text-scale))` or a bare `Npx`, either optionally inside `max(Fpx, ...)`. */
function textPx(value: string, scale: number): number {
  const floored = value.match(/^max\(\s*(\d+(?:\.\d+)?)px\s*,\s*(.+)\)$/);
  if (floored) return Math.max(Number(floored[1]), textPx(floored[2].trim(), scale));
  const scaled = value.match(/^calc\(\s*(\d+(?:\.\d+)?)px\s*\*\s*var\(--text-scale\)\s*\)$/);
  if (scaled) return Number(scaled[1]) * scale;
  const fixed = value.match(/^(\d+(?:\.\d+)?)px$/);
  if (fixed) return Number(fixed[1]);
  throw new Error(`unreadable text size: ${value}`);
}

/** `name=px at scale` for every declaration under the floor at any step. */
const belowFloor = (css: string) =>
  textSizeDeclarations(css).flatMap(({ name, value }) =>
    TEXT_SCALES.filter((scale) => textPx(value, scale) < TEXT_FLOOR_PX)
      .map((scale) => `${name}=${Number(textPx(value, scale).toFixed(2))}px at ${scale}`));

describe('v277 §1.3: the 12.5px text floor', () => {
  const TOKENS_SCSS = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');
  const SHELL_TS = readFileSync(join(process.cwd(), 'src/app/shell/shell.ts'), 'utf8');

  it('steps through the same scales as the shell Text control', () => {
    const choices = SHELL_TS.match(/const ZOOM_CHOICES = \[([^\]]*)\] as const;/)?.[1] ?? '';
    expect(choices.split(',').map((step) => Number(step) / 100)).toEqual([...TEXT_SCALES]);
  });

  it('reads a floored, a scaled and a fixed size, and refuses any other shape', () => {
    expect(textPx('max(12.5px, calc(13.5px * var(--text-scale)))', 0.9)).toBe(12.5);
    expect(textPx('max(12.5px, calc(13.5px * var(--text-scale)))', 1.25)).toBeCloseTo(16.875);
    expect(textPx('calc(14px * var(--text-scale))', 0.9)).toBeCloseTo(12.6);
    expect(textPx('16px', 0.9)).toBe(16);
    expect(() => textPx('1rem', 1)).toThrow(/unreadable text size/);
  });

  it('flags a token that drops under the floor at any step', () => {
    const css = ':root { --text-x: calc(13px * var(--text-scale)); --text-y: max(12.5px, calc(13px * var(--text-scale))); --text-muted: var(--desk-400); }';
    expect(belowFloor(css)).toEqual(['--text-x=11.7px at 0.9']);
  });

  it('finds every size token, the touch and comfortable overrides included', () => {
    const names = textSizeDeclarations(TOKENS_SCSS).map(({ name }) => name);
    expect([...new Set(names)].sort()).toEqual([
      '--text-body', '--text-chip', '--text-control', '--text-hero', '--text-metric',
      '--text-micro', '--text-subhead', '--text-table', '--text-title',
    ]);
    expect(names.filter((name) => name === '--text-control')).toHaveLength(2);
    expect(names.filter((name) => name === '--text-table')).toHaveLength(2);
  });

  it('no text token below 12.5px at any text scale', () => {
    expect(belowFloor(TOKENS_SCSS)).toEqual([]);
  });
});
```

In `frontend/src/app/ui/tokens.spec.ts`:

1. In `describe('v80 D3: type, shape and touch', …)`, rename `it('sets the headline figure to 28px', …)` to
   `it('sets the headline figure to 22px', …)` and make its regex
   `/^\s*--text-metric:\s*calc\(22px \* var\(--text-scale\)\);/m`. In
   `it('offers a hero size above the primary metric size', …)`, the source regex becomes
   `/^\s*--text-hero:\s*calc\(38px \* var\(--text-scale\)\);/m`.
2. Replace the whole `v195: the 12px micro and chip floor` describe, together with the doc comment above it that begins
   `v179 §3.4 / §6b.6, raised by v195 §1.3`, with:

```ts
/**
 * v277 §1.3 (after v179 §6b.6 and v195 §1.3): the scale at 100% is micro and
 * chip 12.5, table 13.5, body and control 14, subhead 15, title 20, metric 22
 * and hero 38. Micro, chip and table carry a 12.5px floor inside the token,
 * so the 90% step (shell.ts ZOOM_CHOICES) cannot push them below it;
 * type-gates.spec.ts holds every size token, in every block, at every step.
 */
describe('v277 §1.3: the type scale', () => {
  const SCALE: [name: string, value: string, resolved: string][] = [
    ['--text-micro', 'max(12.5px, calc(12.5px * var(--text-scale)))', 'max(12.5px, calc(12.5px * 1))'],
    ['--text-chip', 'max(12.5px, calc(12.5px * var(--text-scale)))', 'max(12.5px, calc(12.5px * 1))'],
    ['--text-table', 'max(12.5px, calc(13.5px * var(--text-scale)))', 'max(12.5px, calc(13.5px * 1))'],
    ['--text-body', 'calc(14px * var(--text-scale))', 'calc(14px * 1)'],
    ['--text-control', 'calc(14px * var(--text-scale))', 'calc(14px * 1)'],
    ['--text-subhead', 'calc(15px * var(--text-scale))', 'calc(15px * 1)'],
    ['--text-title', 'calc(20px * var(--text-scale))', 'calc(20px * 1)'],
    ['--text-metric', 'calc(22px * var(--text-scale))', 'calc(22px * 1)'],
    ['--text-hero', 'calc(38px * var(--text-scale))', 'calc(38px * 1)'],
  ];
  /** The first declaration of `name`: the bare :root comes before every override block. */
  const first = (name: string) => CSS.match(new RegExp(`^\\s*${name}:\\s*([^;]+);`, 'm'))?.[1].trim();

  it.each(SCALE)('declares %s as %s in the bare :root', (name, value) => {
    expect(first(name)).toBe(value);
  });

  it.each(SCALE)('reaches jsdom through the regenerated fixture: %s', (name, _value, resolved) => {
    expect(resolveToken(name)).toBe(resolved);
  });

  it('floors micro, chip and table only, in :root and in the comfortable override', () => {
    const floored = [...CSS.matchAll(/^\s*(--text-[a-z]+):\s*max\(12\.5px,/gm)].map((m) => m[1]);
    expect(floored).toEqual(['--text-micro', '--text-chip', '--text-table', '--text-table']);
  });

  it('keeps 14px table text in the comfortable density, floored like the rest', () => {
    expect(CSS).toMatch(/html\[data-density=comfortable\]\s*\{[^}]*--text-table:\s*max\(12\.5px, calc\(14px \* var\(--text-scale\)\)\);/);
  });
});
```

3. In the density describe (`it('switches to comfortable only on a desktop-width window with a fine pointer', …)`),
   `'--text-table': 'calc(14px * var(--text-scale))',` becomes `'--text-table': 'max(12.5px, calc(14px * var(--text-scale)))',`.
   In `it('never moves the body step, …')`, the last line becomes
   `expect(declared(CSS, '--text-table')).toBe('max(12.5px, calc(13.5px * var(--text-scale)))');`.

In `frontend/src/app/ui/chart/chart-theme.spec.ts`, `it('falls back to the 12px micro floor when the tick size cannot be resolved', …)`
becomes `it('falls back to the 12.5px micro floor when the tick size cannot be resolved', …)`, and
`expect(TICK_FALLBACK_PX).toBe(12);` becomes `expect(TICK_FALLBACK_PX).toBe(12.5);`.

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/type-gates.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/chart/chart-theme.spec.ts`
Expected: FAIL. In `type-gates.spec.ts` the floor test lists `--text-micro=12px at 1`, `--text-chip=12px at 1`,
`--text-table=11.7px at 0.9` and others below 12.5. The new `tokens.spec.ts` scale cases, the metric and hero regexes,
and the density lines fail, and so does `TICK_FALLBACK_PX`. The predicate tests and the `ZOOM_CHOICES` test pass.

- [ ] **Step 3: Set the scale**

In `frontend/src/styles/_tokens.scss`:

- In the type banner comment, `the scale is closed (12/13/14/16/20/28, plus the hero; v195 §1.3)` becomes
  `the scale is closed (12.5/13.5/14/15/20/22, plus the 38px hero; v277 §1.3)`.
- Replace the comment that begins `/* v179 §6b.6, raised by v195 §1.3 -- a 12px floor inside the two` (it ends
  `tokens.spec.ts checks every size token at 90/100/110/125%. */`) and the nine declarations below it, from
  `--text-micro` to `--text-hero`, with:

```scss
  /* v277 §1.3 (after v179 §6b.6 and v195 §1.3) -- a 12.5px floor inside the
     three smallest tokens. Micro and chip are 12.5px and table 13.5px at
     100%, and the floor keeps the 90% zoom step from pushing any of them
     below 12.5px. Zoom still scales every size above the floor: a
     zoomed-out view fits more, but never drops its smallest text below
     12.5px. type-gates.spec.ts checks every size token, in every block,
     at 90/100/110/125%. */
  --text-micro: max(12.5px, calc(12.5px * var(--text-scale)));  /* micro-label */
  --text-chip: max(12.5px, calc(12.5px * var(--text-scale)));   /* chip */
  --text-table: max(12.5px, calc(13.5px * var(--text-scale)));  /* table body */
  --text-body: calc(14px * var(--text-scale));      /* body */
  --text-control: calc(14px * var(--text-scale));   /* form-control text; 16px on touch, below */
  --text-subhead: calc(15px * var(--text-scale));   /* subheading */
  --text-title: calc(20px * var(--text-scale));     /* section title */
  --text-metric: calc(22px * var(--text-scale));    /* primary metric -- v277, was 28px */
  --text-hero: calc(38px * var(--text-scale));      /* v85: portfolio figure; v277, was 44px */
```

- In the comfortable block (`html[data-density=comfortable]`), `--text-table: calc(14px * var(--text-scale));` becomes
  `--text-table: max(12.5px, calc(14px * var(--text-scale)));`.

The touch block's `--text-control: calc(16px * var(--text-scale));` stays as it is: 14.4px at 90% clears the floor.
None of the new comments contains `{` or `}`.

In `frontend/src/app/ui/chart/chart-theme.ts`, replace

```ts
/** Tick-text size when `--text-micro` cannot be resolved (a chart mounted
 *  before the stylesheet, or jsdom): the 12px micro floor _tokens.scss sets
 *  (spec v195 §1.3), so a fallback never paints below the type scale. */
export const TICK_FALLBACK_PX = 12;
```

with

```ts
/** Tick-text size when `--text-micro` cannot be resolved (a chart mounted
 *  before the stylesheet, or jsdom): the 12.5px micro floor _tokens.scss sets
 *  (spec v277 §1.3), so a fallback never paints below the type scale. */
export const TICK_FALLBACK_PX = 12.5;
```

- [ ] **Step 4: Rename the test titles that name an old size**

Only the titles change; each body already reads the token by name, not by size.

- `frontend/src/app/ui/layout.spec.ts`: `'sets the title in the UI face, 600, at the 13px table step, as the text was given'` → `'sets the title in the UI face, 600, at the table step, as the text was given'`
- `frontend/src/app/ui/panel-header.spec.ts`: `'sets the title exactly like sb-panel: UI face, 600, the 13px table step, no transform'` → `'sets the title exactly like sb-panel: UI face, 600, the table step, no transform'`
- `frontend/src/app/ui/text-styles.spec.ts`: `'sets sb-panel and sb-panel-header titles identically, at the 13px table step'` → `'sets sb-panel and sb-panel-header titles identically, at the table step'`
- `frontend/src/app/ui/register.spec.ts`: `'keeps the presentation figure on the 28px metric step'` → `'keeps the presentation figure on the metric step'`
- `frontend/src/app/shell/phone-tab-bar.spec.ts`: `'labels every tab at the 12px micro size, weight 600, truncating rather than widening (Decision 8)'` → `'labels every tab at the micro size, weight 600, truncating rather than widening (Decision 8)'`

`spacing-contexts.spec.ts` (`'leaves a dense 28px row 16px for its 13px table text, …'`) is not renamed here: it computes
from `--row-h`, which V277-13 changes, so V277-13 rewrites it.

- [ ] **Step 5: Regenerate the token fixture**

```bash
python scripts/dev/dump_tokens.py
python scripts/dev/dump_tokens.py --check
git diff tests/charts/resolved_tokens.json
```

Expected: `--check` exits 0, and the diff changes exactly six lines: `text-chip` and `text-micro` become
`"max(12.5px, calc(12.5px * 1))"`, `text-table` becomes `"max(12.5px, calc(13.5px * 1))"`, `text-subhead` becomes
`"calc(15px * 1)"`, `text-metric` becomes `"calc(22px * 1)"` and `text-hero` becomes `"calc(38px * 1)"`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/type-gates.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/resolve-token.spec.ts --include src/app/ui/layout.spec.ts --include src/app/ui/panel-header.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/ui/register.spec.ts --include src/app/shell/phone-tab-bar.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/metric-card.spec.ts`
Expected: all pass. `hit-area.spec.ts` still finds the touch block's 16px control text.

Run: `python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/styles/_tokens.scss frontend/src/app/ui/tokens.spec.ts frontend/src/app/ui/type-gates.spec.ts \
  tests/charts/resolved_tokens.json frontend/src/app/ui/chart/chart-theme.ts frontend/src/app/ui/chart/chart-theme.spec.ts \
  frontend/src/app/ui/layout.spec.ts frontend/src/app/ui/panel-header.spec.ts frontend/src/app/ui/text-styles.spec.ts \
  frontend/src/app/ui/register.spec.ts frontend/src/app/shell/phone-tab-bar.spec.ts
git commit -m "feat(type): v277 type scale with a 12.5px floor at every text scale, and its gate (V277-10)"
```

