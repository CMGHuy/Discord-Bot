import { describe, expect, it } from 'vitest';

import { ChartPrefs } from './chart-prefs';

describe('ChartPrefs', () => {
  it('shows every layer by default', () => {
    const prefs = new ChartPrefs(new Map());
    expect(prefs.visible()['macd']).toBe(true);
    expect(prefs.visible()['plan']).toBe(true);
  });

  it('remembers a hidden layer', () => {
    const store = new Map<string, string>();
    new ChartPrefs(store).toggle('rsi');
    expect(new ChartPrefs(store).visible()['rsi']).toBe(false);
  });

  it('ignores a corrupt stored value rather than throwing', () => {
    const store = new Map([['sb.chart.layers', '{oops']]);
    expect(new ChartPrefs(store).visible()['macd']).toBe(true);
  });

  it('shows the MFE/MAE layer by default', () => {
    expect(new ChartPrefs(new Map()).visible()['mfeMae']).toBe(true);
  });

  it('gives each chart its own record, seeded from the global one and remembered', () => {
    const store = new Map<string, string>();
    const prefs = new ChartPrefs(store);
    prefs.toggle('rsi');
    expect(prefs.visibleFor('ticker')()['rsi']).toBe(false);
    prefs.toggleFor('trade', 'macd');
    expect(prefs.visibleFor('trade')()).toMatchObject({ macd: false, rsi: false });
    expect(prefs.visibleFor('ticker')()['macd']).toBe(true);
    expect(JSON.parse(store.get('sb.chart.layers.trade')!)['macd']).toBe(false);
    expect(new ChartPrefs(store).visibleFor('trade')()['macd']).toBe(false);
  });

  it('hands out one signal per key and ignores a corrupt per-chart value', () => {
    const prefs = new ChartPrefs(new Map([['sb.chart.layers.gallery', '{oops']]));
    expect(prefs.visibleFor('gallery')).toBe(prefs.visibleFor('gallery'));
    expect(prefs.visibleFor('gallery')()['macd']).toBe(true);
  });
});
