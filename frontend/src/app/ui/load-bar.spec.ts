import { TestBed } from '@angular/core/testing';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { LoadBar } from './load-bar';
import { componentCss, ruleBody } from './testing/component-css';

@Component({ imports: [LoadBar], template: `<sb-load-bar [label]="label" />` })
class Host {
  label = 'Loading';
}

function mount(label?: string): HTMLElement {
  const f = TestBed.createComponent(Host);
  if (label !== undefined) f.componentInstance.label = label;
  f.detectChanges();
  return (f.nativeElement as HTMLElement).querySelector('sb-load-bar')!;
}

describe('LoadBar (v253 §3)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('is an indeterminate progressbar: a role and a label, no value', () => {
    const el = mount();
    expect(el.getAttribute('role')).toBe('progressbar');
    expect(el.getAttribute('aria-label')).toBe('Loading');
    expect(el.hasAttribute('aria-valuenow')).toBe(false);
  });

  it('says what is loading when told', () => {
    expect(mount('Loading trades').getAttribute('aria-label')).toBe('Loading trades');
  });

  it('draws one decorative segment', () => {
    const segs = mount().querySelectorAll('.seg');
    expect(segs).toHaveLength(1);
    expect(segs[0].getAttribute('aria-hidden')).toBe('true');
  });

  it('is 3px tall, clipped, accent, and sweeps on transform only', () => {
    const css = componentCss('app/ui/load-bar.ts');
    expect(ruleBody(css, ':host')).toContain('height: 3px;');
    expect(ruleBody(css, ':host')).toContain('overflow: hidden;');
    const seg = ruleBody(css, '.seg');
    expect(seg).toContain('background: var(--accent);');
    expect(seg).toContain('animation: sb-load-bar 1.2s var(--ease-out) infinite;');
    expect(seg).not.toMatch(/box-shadow|left:\s*\d|margin-left/);
  });
});
