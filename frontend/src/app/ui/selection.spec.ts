import { signal } from '@angular/core';
import { describe, expect, it } from 'vitest';

import { SelectionModel } from './selection';

function model(ids: string[] = ['a', 'b', 'c', 'd']) {
  const list = signal<readonly string[]>(ids);
  return { list, sel: new SelectionModel(list) };
}

describe('SelectionModel (spec v254 §1.1, §1.4)', () => {
  it('starts empty with nothing to step to', () => {
    const { sel } = model();
    expect(sel.selected()).toBeNull();
    expect([sel.vanished(), sel.hasPrev(), sel.hasNext()]).toEqual([false, false, false]);
    expect(sel.stepper()).toEqual({ hasPrev: false, hasNext: false });
    sel.next();
    sel.prev();
    expect(sel.selected()).toBeNull();
  });

  it('steps forward and back and stops at the ends', () => {
    const { sel } = model();
    sel.select('a');
    expect(sel.stepper()).toEqual({ hasPrev: false, hasNext: true });
    sel.prev();
    expect(sel.selected()).toBe('a');
    sel.next();
    sel.next();
    sel.next();
    expect(sel.selected()).toBe('d');
    expect(sel.stepper()).toEqual({ hasPrev: true, hasNext: false });
    sel.next();
    expect(sel.selected()).toBe('d');
    sel.prev();
    expect(sel.selected()).toBe('c');
  });

  it('clears', () => {
    const { sel } = model();
    sel.select('b');
    sel.clear();
    expect(sel.selected()).toBeNull();
    expect(sel.hasNext()).toBe(false);
  });

  it('reports a vanished selection and steps on to the row that took its place', () => {
    const { list, sel } = model();
    sel.select('b');
    list.set(['a', 'c', 'd']);
    expect(sel.vanished()).toBe(true);
    expect(sel.stepper()).toEqual({ hasPrev: true, hasNext: true });
    sel.next();
    expect(sel.selected()).toBe('c');
    expect(sel.vanished()).toBe(false);
  });

  it('steps back from a vanished selection to the row before it', () => {
    const { list, sel } = model();
    sel.select('c');
    list.set(['a', 'b', 'd']);
    sel.prev();
    expect(sel.selected()).toBe('b');
  });

  it('has nowhere forward when the vanished row was the last and the list shrank', () => {
    const { list, sel } = model();
    sel.select('d');
    list.set(['a']);
    expect(sel.hasNext()).toBe(false);
    expect(sel.hasPrev()).toBe(true);
    sel.prev();
    expect(sel.selected()).toBe('a');
  });

  it('has nothing to step to when the list empties under a selection', () => {
    const { list, sel } = model();
    sel.select('a');
    list.set([]);
    expect([sel.vanished(), sel.hasPrev(), sel.hasNext()]).toEqual([true, false, false]);
  });

  it('remembers the latest index when only vanished is read between refreshes', () => {
    const { list, sel } = model();
    list.set(['a', 'b', 'c', 'd']);
    sel.select('b');
    list.set(['c', 'd', 'a', 'b']);
    expect(sel.vanished()).toBe(false);
    list.set(['c', 'd', 'a']);
    expect(sel.vanished()).toBe(true);
    expect(sel.hasNext()).toBe(false);
    sel.prev();
    expect(sel.selected()).toBe('a');
  });

  it('recovers when the vanished id returns', () => {
    const { list, sel } = model();
    sel.select('b');
    list.set(['a', 'c']);
    expect(sel.vanished()).toBe(true);
    list.set(['c', 'a', 'b']);
    expect(sel.vanished()).toBe(false);
    expect(sel.selected()).toBe('b');
    expect(sel.stepper()).toEqual({ hasPrev: true, hasNext: false });
  });

  it('treats an id that was never in the list as vanished with no steps', () => {
    const { sel } = model();
    sel.select('zz');
    expect([sel.vanished(), sel.hasPrev(), sel.hasNext()]).toEqual([true, false, false]);
  });
});
