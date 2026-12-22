"""The vendored admin fonts (spec v240 §2, §11).

Jost is the one face of the SPA. It is proportional, so tables keep their
digits aligned only through its `tnum` (tabular figures) feature, and every
loss prints a true minus (U+2212). These tests open the vendored woff2
files with fontTools, so a future swap of the files cannot silently lose
either. The latin-ext subset holds no digits: figures always come from the
latin file, which is the one checked for `tnum`, digits and U+2212.

`vendor/inter/` stays while swingbot/core/charts/chart_style.py names
`inter-500.woff2` for the Discord chart PNGs.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "swingbot/admin/static/vendor"
JOST_LATIN = VENDOR / "jost" / "jost-latin-wght-normal.woff2"
JOST_LATIN_EXT = VENDOR / "jost" / "jost-latin-ext-wght-normal.woff2"
JOST_LICENSE = VENDOR / "jost" / "LICENSE.txt"
TRUE_MINUS = 0x2212


def _font(path: Path):
    from fontTools.ttLib import TTFont
    return TTFont(str(path))


def _gsub_features(font) -> set[str]:
    if "GSUB" not in font:
        return set()
    return {record.FeatureTag for record in font["GSUB"].table.FeatureList.FeatureRecord}


def test_brotli_is_installed_so_woff2_can_be_read():
    import brotli  # noqa: F401  (requirements.txt, test-only)


@pytest.mark.parametrize("path", [JOST_LATIN, JOST_LATIN_EXT], ids=lambda p: p.name)
def test_each_jost_subset_is_a_real_woff2(path):
    assert path.is_file(), path
    assert path.stat().st_size > 10_000, path
    assert path.read_bytes()[:4] == b"wOF2", path


def test_the_licence_is_the_sil_ofl_1_1_naming_jost():
    text = JOST_LICENSE.read_text(encoding="utf-8")
    assert "The Jost Project Authors" in text
    assert "SIL Open Font License, Version 1.1" in text


def test_the_latin_subset_carries_tabular_figures():
    assert "tnum" in _gsub_features(_font(JOST_LATIN))


@pytest.mark.parametrize("path", [JOST_LATIN, JOST_LATIN_EXT], ids=lambda p: p.name)
def test_each_subset_is_variable_from_100_to_900(path):
    axes = {axis.axisTag: (axis.minValue, axis.maxValue) for axis in _font(path)["fvar"].axes}
    assert axes.get("wght") == (100, 900)


def test_the_latin_subset_maps_every_digit_and_the_true_minus():
    cmap = _font(JOST_LATIN).getBestCmap()
    for code in [ord(d) for d in "0123456789"] + [TRUE_MINUS]:
        assert code in cmap, hex(code)


def test_the_inter_file_the_discord_charts_name_is_still_vendored():
    assert (VENDOR / "inter" / "inter-500.woff2").is_file()


def test_jetbrains_mono_is_gone_with_its_last_reader():
    """Spec v240 §2: _fonts.scss was its only reader; deleted after the tnum check."""
    assert not (VENDOR / "jetbrains-mono").exists()
    fonts_css = (ROOT / "frontend/src/styles/_fonts.scss").read_text(encoding="utf-8")
    assert "jetbrains" not in fonts_css.lower()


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
