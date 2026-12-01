"""v252 V252-7: move each component's styles into <base>.component.scss.

    python scripts/dev/v252_move_styles.py <path-or-glob>... [--dry-run]

Per styled @Component: the inline styles: text (or a styleUrl .css file) goes
to its own .component.scss, raw @media / transition: / token box-shadow
become the _breakpoints/_mixins mixins, and the component points styleUrl at
the new file. Refuses (exit 2, file untouched) what it cannot move without
changing a pixel. One-shot: deleted by V252-14.
"""
from __future__ import annotations

import argparse
import glob
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import NamedTuple

from v252_style_inventory import inline_style_blocks, unescape_template

ROOT = Path(__file__).resolve().parents[2]
PRETTIER = ROOT / "frontend" / "node_modules" / "prettier" / "bin" / "prettier.cjs"

MEDIA_TO_MIXIN: dict[str, str] = {
    "(max-width: 639px)": "phone",
    "(min-width: 640px)": "tablet-up",
    "(max-width: 1023px)": "tablet-down",
    "(min-width: 1024px)": "desktop-up",
    "(pointer: coarse), (max-width: 1023px)": "touch",
    "(min-width: 1024px) and (pointer: fine)": "fine-desktop",
    "(max-width: 1439px)": "below-wide",
    "(min-width: 1440px)": "wide",
    "(max-width: 1919px)": "below-xl",
    "(min-width: 1920px)": "xl",
    "(hover: none)": "no-hover",
    "(min-width: 640px) and (max-width: 1023px)": "tablet-only",
    "(min-width: 640px) and (orientation: landscape)": "tablet-landscape",
    "(max-width: 720px)": "earnings-narrow",
    "(max-width: 640px)": "tape-narrow",
}
SHADOW_LEVELS = {"var(--shadow-overlay)": "overlay", "var(--panel-shadow)": "panel"}

_COMMENT = re.compile(r"(/\*.*?\*/)", re.S)
_MEDIA = re.compile(r"@media\s+([^{]+?)\s*\{")
_FEATURE = re.compile(r"\(\s*([\w-]+)\s*:\s*([^)]*?)\s*\)")
_END = r"\s*(?:;|(?=\}))"
_TRANSITION = re.compile(r"(?<![\w.#-])transition\s*:\s*([^;}]+?)" + _END)
_SHADOW = re.compile(r"(?<![\w.#-])box-shadow\s*:\s*([^;}]+?)" + _END)
_PLAIN = re.compile(r"^([\w-]+) var\(--transition\)$")
_COMPONENT = re.compile(r"@Component\(\s*\{")
_SELECTOR = re.compile(r"selector:\s*'([^']+)'")
_STYLE_URL = re.compile(r"styleUrl:\s*'(\./[^']+)'")


class Refused(ValueError):
    """A file the script will not move; the reason says what to do instead."""


class Move(NamedTuple):
    selector: str
    start: int
    end: int
    css: str
    old_css: Path | None


def normalise_media(query: str) -> str:
    query = _FEATURE.sub(lambda m: f"({m.group(1)}: {m.group(2)})", query)
    return re.sub(r"\s*,\s*", ", ", re.sub(r"\s+", " ", query)).strip()


def _media(match: re.Match) -> str:
    form = normalise_media(match.group(1))
    if form not in MEDIA_TO_MIXIN:
        raise Refused(f"no mixin for @media {form}: add one to _breakpoints.scss first")
    return f"@include {MEDIA_TO_MIXIN[form]} {{"


def _layers(value: str) -> list[str]:
    parts, depth, current = [], 0, ""
    for ch in value:
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            parts, current = parts + [current.strip()], ""
        else:
            current += ch
    return parts + [current.strip()]


def _transition(match: re.Match) -> str:
    value = match.group(1).strip()
    if "!important" in value:
        raise Refused(f"transition: {value} is !important; only _motion.scss may write that")
    if value == "none":
        return "@include no-transition;"
    parts = _layers(value)
    plain = [_PLAIN.match(part) for part in parts]
    if all(plain):
        return f"@include transition({', '.join(m.group(1) for m in plain)});"
    return f"@include transition-list({', '.join(parts)});"


def _shadow(match: re.Match) -> str:
    value = match.group(1).strip()
    if value == "none" or all(re.search(r"\binset\b", layer) for layer in _layers(value)):
        return match.group(0)
    if value in SHADOW_LEVELS:
        return f"@include elevation({SHADOW_LEVELS[value]});"
    raise Refused(f"box-shadow: {value} casts elevation without a level; use a shadow token")


def convert_css(css: str) -> tuple[str, bool]:
    pieces = _COMMENT.split(css)
    for i in range(0, len(pieces), 2):
        pieces[i] = _SHADOW.sub(_shadow, _TRANSITION.sub(_transition, _MEDIA.sub(_media, pieces[i])))
    return "".join(pieces), any("@include" in piece for piece in pieces[::2])


def scss_name(ts_path: Path, selector: str, styled_count: int) -> Path:
    if styled_count == 1:
        return ts_path.with_name(f"{ts_path.stem}.component.scss")
    first = selector.split(",")[0].strip()
    short = re.sub(r"[^\w-]+", "-", first.removeprefix("sb-")).strip("-")
    if not short:
        raise Refused(f"cannot name a stylesheet for selector {selector!r}")
    return ts_path.with_name(f"{ts_path.stem}.{short}.component.scss")


def _regions(text: str) -> list[tuple[int, int]]:
    starts = [m.start() for m in _COMPONENT.finditer(text)] + [len(text)]
    return list(zip(starts, starts[1:]))


def _inline_move(region: str, offset: int, selector: str) -> Move | None:
    blocks = inline_style_blocks(region)
    if not blocks:
        return None
    block = blocks[0]
    if "${" in block.text:
        raise Refused("its styles interpolate TS (`${`); move it by hand (V252-8)")
    key = region.rfind("styles", 0, block.start)
    end = block.end + 1
    if "[" in region[key:block.start]:
        closing = re.match(r"[\s,]*\]", region[end:])
        if not closing:
            raise Refused("its styles array holds more than template literals; move it by hand")
        end += closing.end()
    return Move(selector, offset + key, offset + end, unescape_template(block.text), None)


def _url_move(ts_path: Path, region: str, offset: int, selector: str) -> Move | None:
    url = _STYLE_URL.search(region)
    if not url or not url.group(1).endswith(".css"):
        return None
    old = ts_path.parent / url.group(1)
    return Move(selector, offset + url.start(), offset + url.end(), old.read_text(encoding="utf-8"), old)


def _moves(ts_path: Path, text: str) -> tuple[list[Move], int]:
    if "styleUrls" in text:
        raise Refused("styleUrls (plural) is not used in this codebase; move it by hand")
    moves, styled = [], 0
    for a, b in _regions(text):
        region = text[a:b]
        found = _SELECTOR.search(region)
        selector = found.group(1) if found else ""
        move = _inline_move(region, a, selector) or _url_move(ts_path, region, a, selector)
        styled += bool(move or _STYLE_URL.search(region))
        if move:
            moves.append(move)
    return moves, styled


def _rename(old: Path, new: Path) -> None:
    done = subprocess.run(["git", "mv", str(old), str(new)], cwd=ROOT, capture_output=True)
    if done.returncode:
        old.rename(new)


def move_file(ts_path: Path, dry_run: bool = False) -> list[Path]:
    text = ts_path.read_text(encoding="utf-8")
    moves, styled = _moves(ts_path, text)
    planned = []
    for move in sorted(moves, key=lambda m: -m.start):
        target = scss_name(ts_path, move.selector, styled)
        body, used = convert_css(textwrap.dedent(move.css).strip("\n"))
        content = ("@use 'sb' as *;\n\n" if used else "") + body.strip() + "\n"
        text = text[:move.start] + f"styleUrl: './{target.name}'" + text[move.end:]
        planned.append((target, content, move.old_css))
    if not dry_run:
        for target, content, old in planned:
            if old:
                _rename(old, target)
            target.write_text(content, encoding="utf-8", newline="\n")
        if planned:
            ts_path.write_text(text, encoding="utf-8", newline="\n")
    return sorted(target for target, _, _ in planned)


def _format(paths: list[Path]) -> None:
    subprocess.run(["node", str(PRETTIER), "--write", *map(str, paths)], cwd=ROOT / "frontend", check=True)


def _expand(args: list[str]) -> list[Path]:
    paths = []
    for arg in args:
        paths += [Path(p) for p in sorted(glob.glob(arg, recursive=True))] if glob.has_magic(arg) else [Path(arg)]
    return [p.resolve() for p in paths if p.suffix == ".ts" and not p.name.endswith(".spec.ts")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    written, refused = [], 0
    for ts_path in _expand(args.paths):
        try:
            out = move_file(ts_path, args.dry_run)
        except Refused as error:
            print(f"REFUSED {ts_path}: {error}")
            refused += 1
            continue
        for path in out:
            print(f"{'would write' if args.dry_run else 'wrote'} {path}")
        written += out
    if written and not args.dry_run:
        _format(written)
    return 2 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
