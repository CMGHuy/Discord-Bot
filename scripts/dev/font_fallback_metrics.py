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
