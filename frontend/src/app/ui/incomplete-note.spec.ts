import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { IncompleteNote } from './incomplete-note';

function text(missing: number): string {
  const f = TestBed.createComponent(IncompleteNote);
  f.componentRef.setInput('missing', missing);
  f.detectChanges();
  return ((f.nativeElement as HTMLElement).textContent ?? '').trim();
}

describe('sb-incomplete-note (v201)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  // Merged (v268) from "renders nothing at 0", "is singular at 1" and "is plural past 1".
  it.each([
    { case: 'nothing at 0', missing: 0, expected: '' },
    { case: 'singular at 1', missing: 1, expected: 'incomplete: 1 position unpriced' },
    { case: 'plural past 1', missing: 3, expected: 'incomplete: 3 positions unpriced' },
  ])('reads $case', ({ missing, expected }) => expect(text(missing)).toBe(expected));
});
