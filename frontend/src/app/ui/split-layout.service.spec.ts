import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { SplitLayoutService } from './split-layout.service';

describe('SplitLayoutService (spec v254 §1.2)', () => {
  it('folds while any owner claims, and only then', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const layout = TestBed.inject(SplitLayoutService);
    const a = {};
    const b = {};
    expect(layout.foldLive()).toBe(false);
    layout.claim(a);
    layout.claim(a);
    layout.claim(b);
    expect(layout.foldLive()).toBe(true);
    layout.release(a);
    expect(layout.foldLive()).toBe(true);
    layout.release(b);
    layout.release({});
    expect(layout.foldLive()).toBe(false);
  });
});
