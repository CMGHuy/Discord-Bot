import { Component, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';

import { AttentionCount } from './attention-count';
import { ATTENTION_STORAGE, AttentionService } from './attention.service';

@Component({
  imports: [AttentionCount],
  template: `<section #scope><sb-attention-count [scope]="scope" /><p class="row">a</p><p class="row">b</p></section><p class="away">c</p>`,
})
class Host {}

describe('sb-attention-count (spec v253 §2.2)', () => {
  it('shows N new ↓ for rows waiting off screen in its scope, jumps on tap, and hides at 0', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ATTENTION_STORAGE, useValue: null }] });
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const svc = TestBed.inject(AttentionService);
    const [a, b] = [...el.querySelectorAll<HTMLElement>('.row')];
    a.scrollIntoView = vi.fn();
    expect(el.querySelector('.att-count')).toBeNull();
    svc.setOffscreen('stop:a', a);
    svc.setOffscreen('new:b', b);
    svc.setOffscreen('new:c', el.querySelector('.away')!);
    fixture.detectChanges();
    const button = el.querySelector<HTMLButtonElement>('button.att-count')!;
    expect(button.textContent!.replace(/\s+/g, ' ').trim()).toBe('2 new ↓');
    expect(button.classList.contains('sb-hit')).toBe(true);
    // v277 §2.1: a jump link in a panel header, not a toggle -- the ghost variant, never the deleted chip.
    expect(button.classList.contains('ghost')).toBe(true);
    expect(button.classList.contains('chip')).toBe(false);
    expect(button.hasAttribute('aria-pressed')).toBe(false);
    expect(button.getAttribute('aria-label')).toBe('2 new events off screen, jump to the first');
    button.click();
    expect(a.scrollIntoView).toHaveBeenCalled();
    svc.setOffscreen('stop:a', null);
    svc.setOffscreen('new:b', null);
    fixture.detectChanges();
    expect(el.querySelector('.att-count')).toBeNull();
  });
});
