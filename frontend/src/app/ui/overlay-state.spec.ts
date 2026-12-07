import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { OverlayStateService } from './overlay-state';

describe('OverlayStateService (spec v254 §4)', () => {
  it('starts with no sheet dragging and is one root instance', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const state = TestBed.inject(OverlayStateService);
    expect(state.sheetDragging()).toBe(false);
    state.sheetDragging.set(true);
    expect(TestBed.inject(OverlayStateService).sheetDragging()).toBe(true);
  });
});
