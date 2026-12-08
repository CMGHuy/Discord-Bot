import { computed, Inject, Injectable, InjectionToken, signal, Signal } from '@angular/core';

export type ChartLayer = 'macd' | 'rsi' | 'keltner' | 'volumeProfile' | 'plan' | 'mfeMae';

/** v255 -- which chart a layer record belongs to; V255-11 stores one per key. */
export type ChartKey = 'trade' | 'ticker' | 'gallery' | 'compact' | 'fullscreen';

/**
 * A key-value store interface for chart preferences.
 *
 * Implemented by Map (for tests) and localStorage via adapter (for production).
 * localStorage has getItem/setItem; this interface uses get/set.
 */
interface ChartPrefsStore {
  get(key: string): string | undefined;
  set(key: string, value: string): void;
}

/**
 * Adapter to wrap localStorage into a ChartPrefsStore interface.
 */
function localStorageAdapter(): ChartPrefsStore {
  return {
    get(key: string): string | undefined {
      const value = localStorage.getItem(key);
      return value ?? undefined;
    },
    set(key: string, value: string): void {
      localStorage.setItem(key, value);
    },
  };
}

/**
 * Injection token for the chart preferences store.
 * Provides localStorageAdapter by default, overridable for tests.
 */
export const CHART_PREFS_STORE = new InjectionToken<ChartPrefsStore>(
  'CHART_PREFS_STORE',
  { providedIn: 'root', factory: localStorageAdapter },
);

const DEFAULT_LAYERS: Record<ChartLayer, boolean> = {
  macd: true,
  rsi: true,
  keltner: true,
  volumeProfile: true,
  plan: true,
  mfeMae: true,
};

const STORAGE_KEY = 'sb.chart.layers';

/** v255 Handoff 7: one record per chart, `sb.chart.layers.<key>`. */
const CHART_KEYS: readonly ChartKey[] = ['trade', 'ticker', 'gallery', 'compact', 'fullscreen'];
const keyStorage = (key: ChartKey) => `${STORAGE_KEY}.${key}`;

/**
 * Persists user-toggled chart indicator visibility across page reloads.
 *
 * A stored value is a *hint*, validated against the baseline: for each known
 * layer, only accept true or false; anything else (wrong type, missing key,
 * unknown key) falls back to that layer's default (visible). Unknown keys are
 * dropped entirely rather than carried forward.
 */
@Injectable({ providedIn: 'root' })
export class ChartPrefs {
  readonly visible: Signal<Record<ChartLayer, boolean>>;
  private readonly visibilitySignal;
  private readonly store: ChartPrefsStore;
  private readonly perKey = signal<Partial<Record<ChartKey, Record<ChartLayer, boolean>>>>({});
  private readonly keyed = new Map<ChartKey, Signal<Record<ChartLayer, boolean>>>();

  constructor(@Inject(CHART_PREFS_STORE) store: ChartPrefsStore = localStorageAdapter()) {
    this.store = store;
    const loaded = this.parse(this.store.get(STORAGE_KEY)) ?? { ...DEFAULT_LAYERS };
    this.visibilitySignal = signal(loaded);
    this.visible = this.visibilitySignal.asReadonly();

    const seeded: Partial<Record<ChartKey, Record<ChartLayer, boolean>>> = {};
    for (const key of CHART_KEYS) {
      const record = this.parse(this.store.get(keyStorage(key)));
      if (record) seeded[key] = record;
    }
    this.perKey.set(seeded);
  }

  /** A stored record, validated layer by layer; null when absent or corrupt. */
  private parse(stored: string | undefined): Record<ChartLayer, boolean> | null {
    if (!stored) return null;
    try {
      const parsed = JSON.parse(stored);
      if (typeof parsed !== 'object' || parsed === null) return null;
      const result: Record<ChartLayer, boolean> = { ...DEFAULT_LAYERS };
      for (const layer of Object.keys(DEFAULT_LAYERS) as ChartLayer[]) {
        if (typeof parsed[layer] === 'boolean') result[layer] = parsed[layer];
      }
      return result;
    } catch {
      return null; // corrupt JSON: ignore it
    }
  }

  toggle(layer: ChartLayer): void {
    this.visibilitySignal.update((current) => {
      const next = { ...current, [layer]: !current[layer] };
      this.store.set(STORAGE_KEY, JSON.stringify(next));
      return next;
    });
  }

  /** This chart's record; a chart with nothing stored follows the global one. */
  visibleFor(key: ChartKey): Signal<Record<ChartLayer, boolean>> {
    let record = this.keyed.get(key);
    if (!record) {
      record = computed(() => this.perKey()[key] ?? this.visibilitySignal());
      this.keyed.set(key, record);
    }
    return record;
  }

  toggleFor(key: ChartKey, layer: ChartLayer): void {
    const current = this.visibleFor(key)();
    const next = { ...current, [layer]: !current[layer] };
    this.store.set(keyStorage(key), JSON.stringify(next));
    this.perKey.update((all) => ({ ...all, [key]: next }));
  }
}
