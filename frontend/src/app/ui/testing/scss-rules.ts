/**
 * v252 §1.5 source rules 1-5. They read the SCSS text (D7: a rule about what
 * is written, not what compiles), comments blanked first, and return their
 * offenders as "<name>:<line>" in line order. A rule's home files are the
 * ones it allows. Rule 4 reads .ts files; the others read .scss.
 */
export type RuleName = 'rawMediaPx' | 'rawTransitions' | 'rawShadows' | 'cssOnly';

export const RULE_HOMES: Readonly<Record<RuleName, readonly string[]>> = {
  // The CSS-only partials keep raw @media because Python reads them (index
  // Handoff 14); _motion.scss is only renamed in v252 (v253 rewrites it).
  rawMediaPx: ['styles/_breakpoints.scss', 'styles/_palette.scss', 'styles/_tokens.scss', 'styles/_motion.scss'],
  rawTransitions: ['styles/_mixins.scss', 'styles/_motion.scss'],
  // _motion.scss: the attention halo keyframes (v253 §1).
  rawShadows: ['styles/_mixins.scss', 'styles/_tokens.scss', 'styles/_motion.scss'],
  cssOnly: ['styles/_palette.scss', 'styles/_tokens.scss'],
};

const BLOCK_COMMENT_RE = /\/\*[\s\S]*?\*\//g;
/** A `//` opens a line comment unless it follows a colon, as in `https://`. */
const LINE_OPEN_RE = /(?<!:)\/\//g;
/** Both kinds in one alternation, so whichever opens first wins. */
const COMMENT_RE = /\/\*[\s\S]*?\*\/|(?<!:)\/\/[^\n]*/g;
/** A string literal opens before any `/*` inside it can: `'image/*'` is code. */
const STRING_RE = /'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`/;
const STRINGS_AND_COMMENTS_RE = new RegExp(`${STRING_RE.source}|${COMMENT_RE.source}`, 'g');
const STRINGS_AND_BLOCKS_RE = new RegExp(`${STRING_RE.source}|${BLOCK_COMMENT_RE.source}`, 'g');
const blank = (text: string) => text.replace(/[^\n]/g, ' ');
const blankComment = (match: string) => (match.startsWith('/') ? blank(match) : match);

/** Comments blanked to spaces, newlines kept, so an index still maps to its line. */
function code(text: string, lineComments = true): string {
  return text.replace(lineComments ? STRINGS_AND_COMMENTS_RE : STRINGS_AND_BLOCKS_RE, blankComment);
}

function at(name: string, text: string, indexes: number[]): string[] {
  const lines = [...indexes].sort((a, b) => a - b).map((i) => text.slice(0, i).split('\n').length);
  return [...new Set(lines)].map((line) => `${name}:${line}`);
}

const homed = (rule: RuleName, name: string) => RULE_HOMES[rule].includes(name);
const starts = (text: string, re: RegExp) => [...text.matchAll(re)].map((match) => match.index!);

/** Rule 1: a px value in an @media query. */
export function rawMediaPx(name: string, scss: string): string[] {
  if (homed('rawMediaPx', name)) return [];
  const text = code(scss);
  const hits = [...text.matchAll(/@media\b([^{;]*)/g)].filter(([, query]) => /\d(?:\.\d+)?px\b/.test(query));
  return at(name, text, hits.map((match) => match.index!));
}

/** Rule 2: a hand-written transition: declaration. */
export function rawTransitions(name: string, scss: string): string[] {
  if (homed('rawTransitions', name)) return [];
  const text = code(scss);
  return at(name, text, starts(text, /(?<![\w.#-])transition\s*:/g));
}

/** A value split on top-level commas, so rgba(0, 0, 0, .2) stays one layer. */
function layers(value: string): string[] {
  const out = [''];
  let depth = 0;
  for (const ch of value) {
    depth += ch === '(' ? 1 : ch === ')' ? -1 : 0;
    if (ch === ',' && depth === 0) out.push('');
    else out[out.length - 1] += ch;
  }
  return out;
}

/** Rule 3: a box-shadow that casts elevation: neither `none` nor all-inset. */
export function rawShadows(name: string, scss: string): string[] {
  if (homed('rawShadows', name)) return [];
  const text = code(scss);
  const casts = [...text.matchAll(/(?<![\w.#-])box-shadow\s*:\s*([^;}]+)/g)].filter(
    ([, value]) => value.trim() !== 'none' && !layers(value).every((layer) => /\binset\b/.test(layer)),
  );
  return at(name, text, casts.map((match) => match.index!));
}

/** Rule 4: a component still declaring inline styles:. */
export function inlineStyles(name: string, ts: string): string[] {
  if (!name.endsWith('.ts')) return [];
  const text = code(ts);
  return at(name, text, starts(text, /\bstyles\s*:\s*\[?\s*[`'"]/g));
}

/** Indexes of every `{` that opens a block inside a style rule (an at-rule parent is plain CSS). */
function nestedRules(text: string): number[] {
  const out: number[] = [];
  const styleRule: boolean[] = [];
  let from = 0;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '{') {
      if (styleRule.at(-1)) out.push(i);
      styleRule.push(!text.slice(from, i).trim().startsWith('@'));
    } else if (text[i] === '}') {
      styleRule.pop();
    } else if (text[i] !== ';') {
      continue;
    }
    from = i + 1;
  }
  return out;
}

/** Rule 5: SCSS syntax in a CSS-only partial: //, $, @include/@use/…, & or nesting. */
export function cssOnlyViolations(name: string, scss: string): string[] {
  const text = code(scss, false);
  return at(name, text, [
    ...starts(text, LINE_OPEN_RE),
    ...starts(text, /[$&]|@(?:include|use|forward|mixin|extend|import|if|each|function)\b/g),
    ...nestedRules(text),
  ]);
}
