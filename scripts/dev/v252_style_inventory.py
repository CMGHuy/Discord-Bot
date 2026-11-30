"""v252 V252-1: measure every style owner before the SCSS move.

    python scripts/dev/v252_style_inventory.py [--out logs/v252/inventory.md]

Walks frontend/src/app/**/*.ts (no specs) and every .css under frontend/src.
Writes owner counts, @media and transition: forms with their files,
non-inset box-shadow sites, interpolating components and the largest inline
style texts. CSS comments are ignored. One-shot: deleted by V252-14.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "frontend" / "src"
_COMPONENT = re.compile(r"@Component\(\s*\{")
_SELECTOR = re.compile(r"selector:\s*'([^']+)'")
_STYLES = re.compile(r"\bstyles:\s*\[?\s*`")
_NEXT_LITERAL = re.compile(r"\s*,\s*`")
_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_MEDIA = re.compile(r"@media\s+([^{]+?)\s*\{")
_TRANSITION = re.compile(r"(?<![\w-])transition:\s*([^;}]+)")
_SHADOW = re.compile(r"(?<![\w-])box-shadow:\s*([^;}]+)")
_UNESCAPE = re.compile(r"\\([\\`$])")


class StyleBlock(NamedTuple):
    selector: str
    start: int
    end: int
    text: str


def _literal_end(text: str, i: int) -> int:
    """Index of the backtick closing the template literal whose body starts at i."""
    depth = 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text.startswith("${", i):
            depth, i = depth + 1, i + 2
            continue
        if text[i] == "}" and depth:
            depth -= 1
        elif text[i] == "`" and not depth:
            return i
        i += 1
    raise ValueError("unterminated template literal")


def _literals(region: str, offset: int) -> tuple[int, int, str] | None:
    found = _STYLES.search(region)
    if not found:
        return None
    start = pos = found.end()
    parts = []
    while True:
        end = _literal_end(region, pos)
        parts.append(region[pos:end])
        nxt = _NEXT_LITERAL.match(region, end + 1)
        if not nxt:
            return offset + start, offset + end, "\n".join(parts)
        pos = nxt.end()


def inline_style_blocks(ts_text: str) -> list[StyleBlock]:
    starts = [m.start() for m in _COMPONENT.finditer(ts_text)] + [len(ts_text)]
    blocks = []
    for a, b in zip(starts, starts[1:]):
        region = ts_text[a:b]
        found, selector = _literals(region, a), _SELECTOR.search(region)
        if found and selector:
            blocks.append(StyleBlock(selector.group(1), *found))
    return blocks


def unescape_template(text: str) -> str:
    return _UNESCAPE.sub(r"\1", text)


def _uncommented(css: str) -> str:
    return _COMMENT.sub(" ", css)


def media_forms(css: str) -> Counter[str]:
    found = _MEDIA.finditer(_uncommented(css))
    return Counter(re.sub(r"\s+", " ", m.group(1)).strip() for m in found)


def transition_forms(css: str) -> Counter[str]:
    return Counter(m.group(1).strip() for m in _TRANSITION.finditer(_uncommented(css)))


def _owners() -> dict[str, str]:
    owners = {}
    for path in sorted((SRC / "app").rglob("*.ts")):
        if path.name.endswith(".spec.ts"):
            continue
        blocks = inline_style_blocks(path.read_text(encoding="utf-8"))
        if blocks:
            owners[path.relative_to(SRC).as_posix()] = "\n".join(unescape_template(b.text) for b in blocks)
    for path in sorted(SRC.rglob("*.css")):
        owners[path.relative_to(SRC).as_posix()] = path.read_text(encoding="utf-8")
    return owners


def _table(title: str, counts: dict[str, Counter]) -> list[str]:
    total: Counter = Counter()
    files: dict[str, list[str]] = defaultdict(list)
    for name, forms in counts.items():
        total.update(forms)
        for form in forms:
            files[form].append(name)
    lines = [f"## {title}", "", "| Form | Uses | Files |", "|---|---|---|"]
    lines += [f"| `{form}` | {n} | {', '.join(files[form][:6])}{' …' if len(files[form]) > 6 else ''} |"
              for form, n in total.most_common()]
    return lines + [""]


def _shadow_sites(owners: dict[str, str]) -> list[str]:
    return [f"- {name}: `{value.strip()}`"
            for name, css in owners.items()
            for value in _SHADOW.findall(_uncommented(css)) if "inset" not in value]


def report(owners: dict[str, str]) -> str:
    inline = [n for n in owners if n.endswith(".ts")]
    interp = [n for n in inline if "${" in owners[n]]
    lines = ["# v252 style inventory", "",
             f"- inline-styled components: {len(inline)}", f"- .css files: {len(owners) - len(inline)}",
             f"- interpolating components: {len(interp)}: {', '.join(interp)}", ""]
    lines += _table("@media forms", {n: media_forms(c) for n, c in owners.items()})
    lines += _table("transition: forms", {n: transition_forms(c) for n, c in owners.items()})
    lines += ["## Non-inset box-shadow", ""] + _shadow_sites(owners) + [""]
    biggest = sorted(inline, key=lambda n: -len(owners[n]))[:10]
    lines += ["## Largest inline style text", ""] + [f"- {n}: {len(owners[n])} chars" for n in biggest]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "logs" / "v252" / "inventory.md")
    args = parser.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report(_owners()), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
