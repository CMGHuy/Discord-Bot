"""scripts/dev/font_fallback_metrics.py (spec v277 §1.3): the numbers that
scale a local fallback face to a vendored web font. The formula is checked
on a synthetic font built here, so no system font is needed; the vendored
SB Desk Mono pins the one real result whose arithmetic is exact (a monospace
font has one advance, so the letter weighting cannot move it)."""
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import font_fallback_metrics as ffm  # noqa: E402

LETTERS = "abcdefghijklmnopqrstuvwxyz"
DESK_MONO_400 = REPO / "swingbot/admin/static/vendor/plex-mono/sb-desk-mono-latin-400-normal.woff2"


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


def test_the_vendored_desk_mono_against_courier_new():
    assert ffm.fallback_metrics(DESK_MONO_400, "courier-new") == {
        "size-adjust": "99.98%",
        "ascent-override": "102.52%",
        "descent-override": "27.50%",
        "line-gap-override": "0.00%",
    }


def test_the_cli_prints_the_four_declarations(capsys):
    assert ffm.main([str(DESK_MONO_400), "courier-new"]) == 0
    assert capsys.readouterr().out == (
        "  size-adjust: 99.98%;\n"
        "  ascent-override: 102.52%;\n"
        "  descent-override: 27.50%;\n"
        "  line-gap-override: 0.00%;\n"
    )


def test_the_cli_rejects_an_unknown_fallback(capsys):
    with pytest.raises(SystemExit) as exit_info:
        ffm.main([str(DESK_MONO_400), "helvetica"])
    assert exit_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
