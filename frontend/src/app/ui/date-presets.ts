/**
 * The date range's preset list (spec v277 §2.2, correction 3): Today; This
 * week from Monday; This month from the 1st; All with no bounds. This week and
 * This month leave `to` open (index Handoff, controller 2026-12-21), so a
 * range picked on Thursday still catches Friday's trades.
 *
 * Dates are the browser's local calendar day as `YYYY-MM-DD`, built from the
 * local getters. Date's UTC ISO form would turn 23:30 in New York into the
 * next day.
 */
export type DatePreset = 'today' | 'week' | 'month' | 'all';

export const DATE_PRESETS: readonly { value: DatePreset; label: string }[] = [
  { value: 'today', label: 'Today' },
  { value: 'week', label: 'This week' },
  { value: 'month', label: 'This month' },
  { value: 'all', label: 'All' },
];

export interface DateBounds {
  from: string | null;
  to: string | null;
}

export function localIsoDate(day: Date): string {
  const month = String(day.getMonth() + 1).padStart(2, '0');
  const date = String(day.getDate()).padStart(2, '0');
  return `${day.getFullYear()}-${month}-${date}`;
}

export function datePresetRange(preset: DatePreset, now: Date): DateBounds {
  const year = now.getFullYear();
  const month = now.getMonth();
  switch (preset) {
    case 'today':
      return { from: localIsoDate(now), to: localIsoDate(now) };
    case 'week': {
      // getDay(): Sunday 0 .. Saturday 6, so the days since Monday are (day + 6) % 7.
      const monday = new Date(year, month, now.getDate() - ((now.getDay() + 6) % 7));
      return { from: localIsoDate(monday), to: null };
    }
    case 'month':
      return { from: localIsoDate(new Date(year, month, 1)), to: null };
    case 'all':
      return { from: null, to: null };
  }
}

/** The preset these bounds equal today, or null: marks the pressed preset and names the trigger. */
export function matchingPreset(from: string | null, to: string | null, now: Date): DatePreset | null {
  const match = DATE_PRESETS.find(({ value }) => {
    const range = datePresetRange(value, now);
    return range.from === from && range.to === to;
  });
  return match?.value ?? null;
}

/** The trigger's words for a range no preset names. */
export function rangeSummary(from: string | null, to: string | null): string {
  if (from && to) return `${from} – ${to}`;
  if (from) return `From ${from}`;
  if (to) return `Until ${to}`;
  return 'Any date';
}
