import { describe, expect, it, vi } from 'vitest';

import { focusHeading } from './focus-heading';

describe('focusHeading (v269)', () => {
  it('focuses the heading as a programmatic target, never a tab stop', () => {
    document.body.innerHTML = '<h1>Trades</h1>';
    const heading = document.querySelector<HTMLElement>('h1')!;
    focusHeading(heading);
    expect(heading.getAttribute('tabindex')).toBe('-1');
    expect(heading.tabIndex).toBe(-1);
    expect(document.activeElement).toBe(heading);
  });

  it('does not scroll the page to the heading', () => {
    document.body.innerHTML = '<h1>Trades</h1>';
    const heading = document.querySelector<HTMLElement>('h1')!;
    const focus = vi.spyOn(heading, 'focus');
    focusHeading(heading);
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
  });

  it('does nothing, and never throws, without a heading', () => {
    document.body.innerHTML = '<button>Elsewhere</button>';
    const button = document.querySelector<HTMLElement>('button')!;
    button.focus();
    expect(() => focusHeading(null)).not.toThrow();
    expect(() => focusHeading(undefined)).not.toThrow();
    expect(document.activeElement).toBe(button);
  });
});
