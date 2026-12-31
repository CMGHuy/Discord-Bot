import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { componentCss, ruleBody } from '../ui/testing/component-css';
import { Wordmark } from './wordmark';

const CSS = componentCss('app/shell/wordmark.ts');

describe('sb-wordmark (v247 D8, v277 §3.1)', () => {
  it('reads Bomeo Capital in two spans with an ordinary space between them, and is no control', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(Wordmark);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect([...el.children].map((node) => [node.className, node.textContent])).toEqual([['word', 'Bomeo'], ['accent', 'Capital']]);
    expect(el.textContent!.trim()).toBe('Bomeo Capital');   // U+0020, not a no-break space and not nothing
    expect(el.querySelector('a, button, [tabindex]')).toBeNull();
  });

  it('draws the sans face, Bomeo at 600 and Capital in the accent at 500, never a money colour', () => {
    const host = ruleBody(CSS, ':host');
    for (const declaration of ['font-family: var(--font-sans);', 'font-weight: 600;', 'letter-spacing: -0.02em;',
      'white-space: nowrap;', 'color: var(--text);']) {
      expect(host, declaration).toContain(declaration);
    }
    const accent = ruleBody(CSS, '.accent');
    expect(accent).toContain('color: var(--accent);');
    expect(accent).toContain('font-weight: 500;');
    expect(CSS).not.toMatch(/--pos|--neg|--font-mono|tabular-nums|font-size/);
  });
});
