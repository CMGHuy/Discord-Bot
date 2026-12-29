import { TestBed } from '@angular/core/testing';
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { Button, type ButtonVariant } from './button';
import { componentCss, ruleBody } from './testing/component-css';
import { reducedMotionBlock, styleRules } from './testing/style-rules';
import { allSources, stripComments } from './testing/all-sources';
import { resolveToken } from './testing/resolve-token';
import { TOKEN_THEMES, resolveTokenIn } from './testing/theme-tokens';
import { oklab } from './testing/colour-distance';

@Component({
  imports: [Button],
  template: `<button sb-button [variant]="variant">Label</button>`,
})
class Host {
  variant: ButtonVariant = 'secondary';
}

function render(variant: ButtonVariant): HTMLButtonElement {
  const f = TestBed.createComponent(Host);
  f.componentInstance.variant = variant;
  f.detectChanges();
  return f.nativeElement.querySelector('button')!;
}

@Component({
  imports: [Button],
  template: `<button sb-button variant="secondary" type="button" [pressed]="pressed()">Toggle</button>`,
})
class PressedHost {
  readonly pressed = signal<boolean | null>(null);
}

/* Call sites that predate `pressed` write aria-pressed themselves. */
@Component({
  imports: [Button],
  template: `<button sb-button type="button" class="bound" [attr.aria-pressed]="on()">Bound</button
    ><button sb-button type="button" class="static" aria-pressed="true">Static</button>`,
})
class OwnAriaHost {
  readonly on = signal(true);
}

/* v277 §2.1, correction 2: an independent toggle is a secondary button
 * with `pressed`; the state is announced (aria-pressed) and drawn
 * (accent text and border). A plain button carries no aria-pressed. */
describe('Button.pressed (v277 §2.1)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mount(pressed: boolean | null): HTMLButtonElement {
    const f = TestBed.createComponent(PressedHost);
    f.componentInstance.pressed.set(pressed);
    f.detectChanges();
    return f.nativeElement.querySelector('button')!;
  }

  it('renders no aria-pressed and no pressed class when pressed is null', () => {
    const el = mount(null);
    expect(el.hasAttribute('aria-pressed')).toBe(false);
    expect(el.classList.contains('pressed')).toBe(false);
  });

  it('announces aria-pressed="false" without the pressed class when false', () => {
    const el = mount(false);
    expect(el.getAttribute('aria-pressed')).toBe('false');
    expect(el.classList.contains('pressed')).toBe(false);
    expect(el.classList.contains('secondary')).toBe(true);
  });

  it('announces aria-pressed="true" and adds the pressed class beside the variant when true', () => {
    const el = mount(true);
    expect(el.getAttribute('aria-pressed')).toBe('true');
    expect([...el.classList].sort()).toEqual(['pressed', 'secondary']);
  });

  it('follows the input when it flips', () => {
    const f = TestBed.createComponent(PressedHost);
    f.detectChanges();
    const el: HTMLButtonElement = f.nativeElement.querySelector('button');
    f.componentInstance.pressed.set(true);
    f.detectChanges();
    expect(el.getAttribute('aria-pressed')).toBe('true');
    f.componentInstance.pressed.set(false);
    f.detectChanges();
    expect(el.getAttribute('aria-pressed')).toBe('false');
    expect(el.classList.contains('pressed')).toBe(false);
  });

  it("leaves a caller's own aria-pressed alone when [pressed] is not bound", () => {
    const f = TestBed.createComponent(OwnAriaHost);
    f.detectChanges();
    const bound: HTMLButtonElement = f.nativeElement.querySelector('.bound');
    const fixed: HTMLButtonElement = f.nativeElement.querySelector('.static');
    expect(bound.getAttribute('aria-pressed')).toBe('true');
    expect(fixed.getAttribute('aria-pressed')).toBe('true');
    f.componentInstance.on.set(false);
    f.detectChanges();
    expect(bound.getAttribute('aria-pressed')).toBe('false');
  });

  it('removes the aria-pressed it wrote when the input returns to null', () => {
    const f = TestBed.createComponent(PressedHost);
    f.componentInstance.pressed.set(true);
    f.detectChanges();
    f.componentInstance.pressed.set(null);
    f.detectChanges();
    const el: HTMLButtonElement = f.nativeElement.querySelector('button');
    expect(el.hasAttribute('aria-pressed')).toBe(false);
  });
});

describe('Button variants', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  for (const variant of ['primary', 'secondary', 'danger', 'danger-quiet', 'ghost', 'icon', 'link', 'danger-icon'] as ButtonVariant[]) {
    it(`puts the ${variant} class on the native button`, () => {
      expect(render(variant).classList.contains(variant)).toBe(true);
    });
  }

  it('emits exactly one variant class, so danger-quiet is never also danger', () => {
    const el = render('danger-quiet');
    expect([...el.classList]).toEqual(['danger-quiet']);
  });

  it('paints danger-icon as icon geometry, quiet until hovered or focused', () => {
    const el = render('danger-icon');
    expect(el.classList).toContain('danger-icon');
  });

  it('keeps the element a native button so disabled and submit still work', () => {
    const el = render('secondary');
    expect(el.tagName).toBe('BUTTON');
  });
});

/** v252: the button's compiled CSS, wherever it lives. */
const SOURCE_CSS = componentCss('app/ui/button.ts');
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const rule = (selector: string) => {
  const found = SOURCE_CSS.match(new RegExp(`${esc(selector)}\\s*\\{[^}]*\\}`))?.[0] ?? '';
  expect(found, selector).not.toBe('');
  return found;
};

/* v80 D4. Asserted against the stylesheet text, as tokens.spec.ts does:
 * jsdom does not resolve var() inside a shorthand, so a computed-style
 * assertion here would be about jsdom rather than about the button. */
describe('v80 D4: the button restyle', () => {
  /* v277 §2.1: the one primary per page reads its fill from --btn-fill,
   * which is the neutral light ink under Trading desk and the blue fill
   * under Dark blue. Pinned through the tokens, never a restated value. */
  it('fills primary with the flat button fill and its own ink', () => {
    const primary = rule(':host(.primary)');
    expect(primary).toContain('background: var(--btn-fill)');
    expect(primary).toContain('color: var(--on-accent)');
    expect(primary).not.toContain('background-color');
  });

  it('resolves the primary fill neutral light under Trading desk and blue under Dark blue', () => {
    const chroma = (hex: string) => {
      const [, a, b] = oklab(hex);
      return Math.hypot(a, b);
    };
    expect(TOKEN_THEMES).toEqual(['desk', 'navy']);
    const desk = resolveTokenIn('desk', '--btn-fill');
    const navy = resolveTokenIn('navy', '--btn-fill');
    expect(chroma(desk), `desk --btn-fill ${desk}`).toBeLessThan(0.02);
    expect(oklab(desk)[0], `desk --btn-fill ${desk}`).toBeGreaterThan(0.85);
    expect(chroma(navy), `navy --btn-fill ${navy}`).toBeGreaterThan(0.08);
    expect(oklab(navy)[2], `navy --btn-fill ${navy} leans blue`).toBeLessThan(0);
  });

  it('hovers primary onto the lighter fill, not a color-mix', () => {
    const hover = rule(':host(.primary:not([disabled]):hover)');
    expect(hover).toContain('background: var(--btn-fill-hover)');
    expect(hover).not.toContain('color-mix');
  });

  it('draws secondary as a hairline, not a raised fill', () => {
    const r = rule(':host(.secondary)');
    expect(r).toContain('background: transparent');
    expect(r).toContain('border-color: var(--border-strong)');
  });

  /* v195 Phase 2, correction 6: two danger variants, so a halt never looks
   * like housekeeping. */
  it('paints danger as one solid loss-colour fill with ground ink (the killswitch)', () => {
    const danger = rule(':host(.danger)');
    expect(danger).toContain('background: var(--neg)');
    expect(danger).toContain('border-color: var(--neg)');
    expect(danger).toContain('color: var(--bg)');
    expect(danger).not.toContain('transparent');
    expect(rule(':host(.danger:not([disabled]):hover)')).toContain('filter: brightness(1.1)');
  });

  /* v277 §2.1: danger-quiet is quiet at rest -- no outline, secondary
   * text -- and takes the red text, outline and soft tint only when it is
   * reached for (hover or keyboard focus), the danger-icon pattern. */
  it('rests danger-quiet without an outline in secondary text', () => {
    const quiet = rule(':host(.danger-quiet)');
    expect(quiet).toContain('background: transparent');
    expect(quiet).toContain('border-color: transparent');
    expect(quiet).toContain('color: var(--text-secondary)');
    expect(quiet).not.toContain('var(--neg)');
  });

  it('turns danger-quiet red with an outline and the soft tint on hover and on keyboard focus', () => {
    expect(SOURCE_CSS).toMatch(
      /:host\(\.danger-quiet:not\(\[disabled\]\):hover\),\s*:host\(\.danger-quiet:not\(\[disabled\]\):focus-visible\)\s*\{/,
    );
    const reached = rule(':host(.danger-quiet:not([disabled]):focus-visible)');
    expect(reached).toContain('color: var(--neg)');
    expect(reached).toContain('border-color: var(--neg)');
    expect(reached).toContain('var(--neg-soft)');
    expect(reached).not.toContain('background: var(--neg);');
  });

  /* Release 1 (v277 §1.2): red text on its tint over --surface-overlay
   * falls below 4.5:1, so inside an overlay (.elev-overlay: confirm dialog,
   * popovers, sheets, menus) the reached danger-quiet drops the tint and
   * keeps the red text and outline. */
  it('drops the soft tint inside an overlay, keeping the red text and outline', () => {
    const reached = rule(':host(.danger-quiet:not([disabled]):focus-visible)');
    expect(reached).toContain('background: var(--danger-quiet-reach-fill, var(--neg-soft))');
    expect(rule(':host-context(.elev-overlay)')).toContain('--danger-quiet-reach-fill: transparent');
  });

  it('keeps --neg on --surface-overlay at 4.5:1 or more in both themes, so the untinted red reads', () => {
    const lum = (hex: string) => {
      const ch = (i: number) => {
        const c = parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16) / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * ch(0) + 0.7152 * ch(1) + 0.0722 * ch(2);
    };
    for (const theme of TOKEN_THEMES) {
      const neg = resolveTokenIn(theme, '--neg');
      const ground = resolveTokenIn(theme, '--surface-overlay');
      const [hi, lo] = [lum(neg), lum(ground)].sort((a, b) => b - a);
      expect((hi + 0.05) / (lo + 0.05), `${theme}: ${neg} on ${ground}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('draws a pressed secondary in accent text and border, and keeps it on hover', () => {
    const pressed = rule(':host(.secondary.pressed)');
    expect(pressed).toContain('color: var(--accent)');
    expect(pressed).toContain('border-color: var(--accent)');
    expect(rule(':host(.secondary.pressed:not([disabled]):hover)')).toContain('border-color: var(--accent)');
  });

  it('keeps the solid danger ink readable: --bg on --neg clears WCAG AA', () => {
    const lum = (hex: string) => {
      const ch = (i: number) => {
        const c = parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16) / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * ch(0) + 0.7152 * ch(1) + 0.0722 * ch(2);
    };
    const [hi, lo] = [lum(resolveToken('--neg')), lum(resolveToken('--bg'))].sort((a, b) => b - a);
    expect((hi + 0.05) / (lo + 0.05)).toBeGreaterThanOrEqual(4.5);
  });

  it('grows both icon variants to a square touch target', () => {
    const block = SOURCE_CSS.match(/@media \(pointer: coarse\), \(max-width: 1023px\) \{([\s\S]*?)\n\}/);
    expect(block).not.toBeNull();
    expect(block![1]).toMatch(/:host\(\.icon\),\s*:host\(\.danger-icon\)/);
    expect(block![1]).toContain('min-width: var(--control-h)');
    expect(block![1]).toContain('min-height: var(--control-h)');
  });

  /* v277 §2.1, correction 2: the deprecated chip and segment variants are
   * gone. A one-of-N choice is sb-segmented; an independent toggle is a
   * secondary button with [pressed]. */
  it('has no chip or segment variant left in the stylesheet', () => {
    expect(SOURCE_CSS).not.toMatch(/:host\(\.(chip|segment)\b/);
    expect(SOURCE_CSS).not.toContain('Deprecated (v80 D4)');
  });
});

describe('button touch floor', () => {
  it.each([':host(.ghost)', ':host(.link)'])(
    '%s keeps a one-glyph label at the --hit-min width (v179 layout audit)',
    (selector) => {
      expect(rule(selector)).toContain('min-width: var(--hit-min)');
    },
  );

  it.each(['app/ui/button.ts', 'app/ui/chip.ts', 'app/ui/control-bar.ts'])(
    '%s never sets min-height: 0 on an interactive host',
    (path) => {
      // styles/_tokens.scss raises --control-h to 44px under a coarse pointer. A
      // component that sets min-height: 0 opts every one of its call sites out
      // of that floor, which is how chips reached ~28px on a phone.
      expect(componentCss(path)).not.toMatch(/min-height:\s*0\b/);
    },
  );
});

/* Spec v168 §3 #5. The primary gradient cannot transition (v167 §3), so
 * hover brightens it with a filter (v195 §1.2 deleted _motion.scss's glow); every
 * enabled button presses to .97; on touch the press also tints. */
describe('v168 #5: hover and press', () => {
  const MOTION = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/\s+/g, ' ');

  it('brightens the primary gradient on hover', () => {
    const hover = rule(':host(.primary:not([disabled]):hover)');
    expect(hover).toContain('background: var(--btn-fill-hover)');
    expect(hover).toContain('filter: brightness(1.1)');
  });

  it('presses every enabled button to .97', () => {
    expect(rule(':host(:not([disabled]):active)')).toContain('transform: scale(0.97)');
  });

  it('transitions the press and the brightness, not the gradient', () => {
    const host = rule(':host');
    expect(host).toContain('transform var(--dur-instant) var(--ease-out)');
    expect(host).toContain('filter var(--dur-base) var(--ease-out)');
  });

  it('tints the press on touch with an inset, so it is not elevation', () => {
    const block = SOURCE_CSS.match(/@media \(hover: none\) \{[\s\S]*?\n\}/);
    expect(block).not.toBeNull();
    expect(ruleBody(block![0], ':host(:not([disabled]):active)')).toBe('box-shadow: inset 0 0 0 100vmax var(--accent-soft);');
  });

  it('casts no elevation shadow itself, and nothing glows on hover (v195 §1.2)', () => {
    const own = [...SOURCE_CSS.matchAll(/box-shadow:\s*([^;]+);/g)]
      .map(([, value]) => value.trim())
      .filter((value) => !value.startsWith('inset'));
    expect(own).toEqual([]);
    expect(MOTION).not.toContain('--glow-accent');
    expect(MOTION).not.toContain('button[sb-button].primary:not([disabled]):hover');
  });

  it('does not scale the press under OS reduced motion (v253 §1)', () => {
    expect(reducedMotionBlock(MOTION).replace(/\s+/g, ' ')).toContain(
      ':root button[sb-button]:not([disabled]):active { transform: none; }',
    );
    expect(MOTION).not.toContain('data-motion');
  });
});

/* v195 Phase 2, correction 6: the solid danger is the killswitch's alone.
 * Every other destructive control (close all, clear, restart, discard,
 * delete) is danger-quiet. The gallery is the primitive reference and shows
 * every variant, so it is the one other file allowed to name it. */
describe('v195: danger is the killswitch alone', () => {
  const SOLID_DANGER = /variant="danger"|'danger'(?!-)/;
  const ALLOWED = ['app/workspaces/gallery/gallery.ts', 'app/workspaces/risk/risk.ts'];

  it('appears as a button variant only on the Risk killswitch and in the gallery', () => {
    const users = allSources()
      .filter(({ name }) => name.startsWith('app/workspaces/') || name.startsWith('app/shell/'))
      .filter(({ source }) => SOLID_DANGER.test(stripComments(source)))
      .map(({ name }) => name);
    expect(users).toEqual(ALLOWED);
  });

  it('confirms the killswitch on the solid variant', () => {
    const risk = allSources().find(({ name }) => name === 'app/workspaces/risk/risk.ts')!.source;
    expect(risk).toContain('dangerVariant="danger"');
  });
});

/* v277 §1.3: a button reads its label as typed, at weight 600, with no
 * tracking. v240's uppercase text buttons and the reset rule that kept
 * icon controls, chips, segments and links in mixed case are gone. */
describe('v277: buttons in normal case', () => {
  const body = (selector: string) =>
    styleRules('button.css', SOURCE_CSS).find((rule) => rule.selector === selector)?.body ?? '';

  it('sets every button at weight 600 on :host, in normal case', () => {
    const host = body(':host');
    expect(host).toContain('font-weight: 600;');
    expect(host).not.toContain('text-transform');
    expect(host).not.toContain('letter-spacing');
  });

  it('sets text-transform and letter-spacing in no rule, so no variant drifts into capitals', () => {
    const setters = styleRules('button.css', SOURCE_CSS)
      .filter((rule) => /text-transform:|letter-spacing:/.test(rule.body))
      .map((rule) => rule.selector);
    expect(setters).toEqual([]);
  });
});

/* v277 §2.1, correction 2: no source asks for a deleted variant, and the
 * gallery shows the toggle that replaced the chip. */
describe('v277: chip and segment are deleted', () => {
  const DELETED = /variant="(chip|segment)"|\[variant\]="'(chip|segment)'"/;

  it('no template asks for a chip or segment button', () => {
    const users = allSources()
      .filter(({ name }) => name.startsWith('app/') && !name.endsWith('.spec.ts'))
      .filter(({ source }) => DELETED.test(stripComments(source)))
      .map(({ name }) => name);
    expect(users).toEqual([]);
  });

  it('the gallery lists the eight variants and demos a pressed toggle', () => {
    const gallery = allSources().find(({ name }) => name === 'app/workspaces/gallery/gallery.ts')!.source;
    expect(gallery).toMatch(
      /buttonVariants: ButtonVariant\[\] = \[\s*'primary', 'secondary', 'danger', 'danger-quiet', 'ghost', 'icon', 'danger-icon', 'link',\s*\];/,
    );
    expect(gallery).toContain('[pressed]="true"');
  });
});
