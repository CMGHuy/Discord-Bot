"""The vendored admin fonts (spec v277 §1.3, after v240 §2).

SB Desk Sans sets words and SB Desk Mono sets figures, self-hosted under
swingbot/admin/static/vendor/plex-sans/ and plex-mono/ (subsets of IBM
Plex, renamed because the OFL reserves that name). These tests open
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


# -- v277 §1.3: SB Desk Sans and Mono --------------------------------------
# Cut by V277-8 from IBM's release zips (@ibm/plex-sans@1.3.6,
# @ibm/plex-mono@2.5.0, checked against GitHub's published SHA-256) into the
# latin and latin-ext ranges _fonts.scss declares, one static file per weight.

DESK_FAMILIES = {"sans": "SB Desk Sans", "mono": "SB Desk Mono"}
DESK_WEIGHTS = (400, 500, 600)
DESK_SUBSETS = ("latin", "latin-ext")


def _desk(family: str, subset: str, weight: int) -> Path:
    return VENDOR / f"plex-{family}" / f"sb-desk-{family}-{subset}-{weight}-normal.woff2"


DESK_FILES = [
    (family, subset, weight)
    for family in DESK_FAMILIES for subset in DESK_SUBSETS for weight in DESK_WEIGHTS
]
DESK_LATIN = [(f, s, w) for f, s, w in DESK_FILES if s == "latin"]
DESK_LATIN_EXT = [(f, s, w) for f, s, w in DESK_FILES if s == "latin-ext"]
_desk_id = "{0[0]}-{0[1]}-{0[2]}".format


@pytest.mark.parametrize("family", sorted(DESK_FAMILIES))
def test_each_desk_directory_holds_its_six_subsets_and_the_licence(family):
    expected = {_desk(family, s, w).name for s in DESK_SUBSETS for w in DESK_WEIGHTS} | {"LICENSE.txt"}
    assert {p.name for p in (VENDOR / f"plex-{family}").iterdir()} == expected


@pytest.mark.parametrize("case", DESK_FILES, ids=_desk_id)
def test_each_desk_file_is_a_real_static_woff2(case):
    path = _desk(*case)
    assert path.read_bytes()[:4] == b"wOF2", path
    assert path.stat().st_size > 8_000, path
    assert "fvar" not in _font(path), path


@pytest.mark.parametrize("case", DESK_FILES, ids=_desk_id)
def test_each_desk_file_carries_its_family_and_weight(case):
    family, _, weight = case
    font = _font(_desk(*case))
    name = font["name"]
    assert (name.getDebugName(16) or name.getDebugName(1)) == DESK_FAMILIES[family]
    assert font["OS/2"].usWeightClass == weight


@pytest.mark.parametrize("family", sorted(DESK_FAMILIES))
def test_the_plex_licence_is_the_sil_ofl_1_1_reserving_desk(family):
    text = (VENDOR / f"plex-{family}" / "LICENSE.txt").read_text(encoding="utf-8")
    assert 'IBM Corp. with Reserved Font Name "Plex"' in text
    assert "SIL Open Font License, Version 1.1" in text


@pytest.mark.parametrize("case", DESK_LATIN, ids=_desk_id)
def test_each_desk_latin_subset_maps_every_digit_and_the_true_minus(case):
    cmap = _font(_desk(*case)).getBestCmap()
    for code in [ord(d) for d in "0123456789"] + [TRUE_MINUS]:
        assert code in cmap, hex(code)


@pytest.mark.parametrize("case", DESK_LATIN, ids=_desk_id)
def test_desk_figures_are_tabular_without_a_feature(case):
    """IBM Plex has no `tnum`: its default digits already share one advance."""
    font = _font(_desk(*case))
    cmap, advances = font.getBestCmap(), font["hmtx"]
    assert len({advances[cmap[ord(d)]][0] for d in "0123456789"}) == 1


@pytest.mark.parametrize("weight", DESK_WEIGHTS)
def test_desk_mono_sets_every_printable_ascii_character_on_one_advance(weight):
    font = _font(_desk("mono", "latin", weight))
    cmap, advances = font.getBestCmap(), font["hmtx"]
    assert len({advances[cmap[code]][0] for code in range(0x21, 0x7F)}) == 1


@pytest.mark.parametrize("case", DESK_LATIN_EXT, ids=_desk_id)
def test_each_desk_latin_ext_subset_maps_central_european_letters(case):
    cmap = _font(_desk(*case)).getBestCmap()
    for code in (0x0141, 0x0151, 0x015A):  # Ł ő Ś
        assert code in cmap, hex(code)


@pytest.mark.parametrize("case", DESK_FILES, ids=_desk_id)
def test_no_desk_subset_carries_cyrillic(case):
    """The release files hold Cyrillic; its absence proves the file was subset."""
    assert 0x0416 not in _font(_desk(*case)).getBestCmap()


# -- the OFL reserved font name ---------------------------------------------
# IBM reserves "Plex", so our modified copies may name it only where a record
# attributes the original: copyright (0), description (10), licence (13, 14).

ATTRIBUTION_NAME_IDS = {0, 10, 13, 14}
ALL_VENDORED = sorted(VENDOR.rglob("*.woff2"))


@pytest.mark.parametrize("path", ALL_VENDORED, ids=lambda p: p.name)
def test_no_vendored_font_is_named_with_the_reserved_name(path):
    assert "plex" not in path.name.lower()
    offending = {
        record.nameID: record.toUnicode()
        for record in _font(path)["name"].names
        if record.nameID not in ATTRIBUTION_NAME_IDS and "plex" in record.toUnicode().lower()
    }
    assert offending == {}


@pytest.mark.parametrize("case", DESK_FILES, ids=_desk_id)
def test_each_desk_file_states_it_is_modified_from_ibm_plex(case):
    name = _font(_desk(*case))["name"]
    assert "modified from IBM's original release" in name.getDebugName(10)
    assert "IBM Plex" in name.getDebugName(10)
    assert "IBM Corp" in name.getDebugName(0)
    assert "SIL Open Font License" in name.getDebugName(13)


# -- the fallback faces declare what the script computes ---------------------

FALLBACK_FACES = {
    ('"SB Desk Sans Fallback"', "400 500"): (("sans", "latin", 400), "arial"),
    ('"SB Desk Sans Fallback"', "600"): (("sans", "latin", 600), "arial-bold"),
    ('"SB Desk Sans Fallback Android"', "400 500"): (("sans", "latin", 400), "roboto"),
    ('"SB Desk Sans Fallback Android"', "600"): (("sans", "latin", 600), "roboto-bold"),
    ('"SB Desk Mono Fallback"', "400 600"): (("mono", "latin", 400), "courier-new"),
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
    (face_case, fallback) = FALLBACK_FACES[key]
    face = next(f for f in _faces() if (f["font-family"], f["font-weight"]) == key)
    expected = fallback_metrics(_desk(*face_case), fallback)
    assert {name: face.get(name) for name in expected} == expected
