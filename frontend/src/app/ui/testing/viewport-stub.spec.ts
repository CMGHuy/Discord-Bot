import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { Viewport, ViewportService } from '../breakpoints';
import { phoneViewport } from '../data-table/testing/reachability';
import { viewportStub } from './viewport-stub';

describe('viewportStub (v254)', () => {
  afterEach(() => TestBed.resetTestingModule());

  it.each<[Viewport, boolean, boolean]>([
    ['xs', true, true],
    ['sm', false, true],
    ['md', false, false],
    ['lg', false, false],
    ['xl', false, false],
  ])('%s reads isPhone %s and isNarrow %s, as ViewportService derives them', (viewport, phone, narrow) => {
    const stub = viewportStub(viewport);
    expect(stub.viewport!()).toBe(viewport);
    expect(stub.isPhone!()).toBe(phone);
    expect(stub.isNarrow!()).toBe(narrow);
  });

  it('is a coarse pointer unless told otherwise', () => {
    expect(viewportStub('lg').finePointer!()).toBe(false);
    expect(viewportStub('lg', { finePointer: true }).finePointer!()).toBe(true);
    expect(viewportStub('xl', { finePointer: false }).finePointer!()).toBe(false);
  });

  it('is the native select unless told otherwise, independent of finePointer (v277 §2.2)', () => {
    expect(viewportStub('lg').listboxSelect!()).toBe(false);
    expect(viewportStub('lg', { finePointer: true }).listboxSelect!()).toBe(false);
    const listbox = viewportStub('lg', { finePointer: true, listboxSelect: true });
    expect(listbox.listboxSelect!()).toBe(true);
    expect(listbox.finePointer!()).toBe(true);
  });

  it('backs phoneViewport(), which still provides a phone with a coarse pointer', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), phoneViewport()] });
    const viewport = TestBed.inject(ViewportService);
    expect([viewport.viewport(), viewport.isPhone(), viewport.isNarrow(), viewport.finePointer(), viewport.listboxSelect()])
      .toEqual(['xs', true, true, false, false]);
  });
});
