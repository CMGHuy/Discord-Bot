import { readFileSync } from 'node:fs';
import { join, posix } from 'node:path';
import { describe, expect, it } from 'vitest';

import { allSources } from './testing/all-sources';
import { compileScssFile } from './testing/compile-scss';
import { globalCss } from './testing/component-css';
import { StyleRule, styleRules } from './testing/style-rules';

/**
 * v277: `sb-icon.glyph` carries its own end margin for running text. Inside a
 * parent that already spaces its children with `gap`, that margin doubles the
 * space, so the parent sets `--glyph-gap: 0` beside its gap. This reads every
 * template for the glyph's parent element and checks that parent's rules.
 */
const SRC = join(process.cwd(), 'src');
const TAG = /<(\/?)([a-zA-Z][\w-]*)((?:\s+[^\s"'=<>/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'))?)*)\s*(\/?)>/g;
const VOID = new Set(['input', 'br', 'img', 'hr', 'meta', 'link']);
const GAP = /(?:^|[\s;{])(?:column-)?gap\s*:\s*(?!0\s*(?:;|$))[^;]+/;
const ZEROED = /--glyph-gap\s*:\s*0\s*(?:;|$)/;

type Parent = { tag: string; classes: string[] };

/** The parent element of every `<sb-icon class="glyph">` in a template. */
function glyphParents(template: string): Parent[] {
  const stack: Parent[] = [];
  const found: Parent[] = [];
  for (const [, closing, tag, attrs, selfClosing] of template.matchAll(TAG)) {
    if (closing) {
      const at = stack.map((open) => open.tag).lastIndexOf(tag);
      if (at >= 0) stack.length = at;
      continue;
    }
    const classes = /(?:^|\s)class="([^"]*)"/.exec(attrs)?.[1].split(/\s+/).filter(Boolean) ?? [];
    if (tag === 'sb-icon' && classes.includes('glyph') && stack.length > 0) found.push(stack[stack.length - 1]);
    if (!selfClosing && !VOID.has(tag)) stack.push({ tag, classes });
  }
  return found;
}

/** Does a rule's subject (its last compound) name this element? */
function matches(rule: StyleRule, { tag, classes }: Parent): boolean {
  return rule.selector.split(',').some((part) => {
    const subject = part.trim().split(/[\s>+~]+/).pop() ?? '';
    const names = subject.replace(/:[\w-]+(\([^)]*\))?/g, '').match(/\.[\w-]+|^[a-z][\w-]*/g) ?? [];
    return names.length > 0 && names.every((name) => (name.startsWith('.') ? classes.includes(name.slice(1)) : name === tag));
  });
}

/** `file parent` for every glyph parent that has a gap and keeps the margin. */
function doubled(file: string, template: string, rules: StyleRule[]): string[] {
  return glyphParents(template)
    .filter((parent) => {
      const own = rules.filter((rule) => matches(rule, parent));
      return own.some((rule) => GAP.test(rule.body)) && !own.some((rule) => ZEROED.test(rule.body));
    })
    .map((parent) => `${file} ${parent.tag}.${parent.classes.join('.')}`);
}

const GLOBAL = styleRules('global.css', globalCss());

/** The global rules plus every stylesheet the file's components name. */
function rulesFor(tsName: string): StyleRule[] {
  const urls = [...readFileSync(join(SRC, tsName), 'utf8').matchAll(/styleUrl:\s*'([^']+)'/g)];
  const own = urls.flatMap(([, url]) => styleRules('c.css', compileScssFile(posix.join(posix.dirname(tsName), url))));
  return [...GLOBAL, ...own];
}

describe('v277: a glyph in a gapped parent adds no margin of its own', () => {
  const holders = allSources().filter(({ source }) => /<sb-icon class="glyph"/.test(source));

  it('finds the templates that draw a glyph', () => {
    expect(holders.length).toBeGreaterThan(20);
  });

  it('tells a gapped parent from a zeroed one and from running text', () => {
    const template = '<div class="a"><sb-icon class="glyph" name="risk" /></div><p class="b"><sb-icon class="glyph" name="risk" /></p>';
    const rules = (css: string) => styleRules('a.css', css);
    expect(doubled('x', template, rules('.a { display: flex; gap: 4px; }'))).toEqual(['x div.a']);
    expect(doubled('x', template, rules('.a { display: flex; gap: 4px; --glyph-gap: 0; }'))).toEqual([]);
  });

  it('zeroes the margin wherever the parent sets a gap', () => {
    const offenders = holders.flatMap(({ name, source }) => {
      const ts = name.replace(/\.html$/, '.ts');
      return doubled(name, source, rulesFor(ts));
    });
    expect(offenders).toEqual([]);
  });
});
