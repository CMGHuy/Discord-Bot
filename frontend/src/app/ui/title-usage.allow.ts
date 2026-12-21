/**
 * v194 A3 -- every native `title` left in `src/app`, classified once.
 *
 * A `title` only answers a mouse hover: a phone, a keyboard and a screen
 * reader never see it. So a `title` may only carry what is said elsewhere
 * too (`echo`) or name an icon-only control (`control-name`, beside an
 * `aria-label`). Anything that explains -- a definition, a caveat, why a
 * value is absent -- is an `sb-hint` or visible text instead.
 * `explanation-pending` marks the sites a later v194 task converts; it is
 * empty once V194-15b lands, and `title-usage.spec.ts` fails on any
 * `title` binding not listed here.
 *
 * `binding` is the attribute exactly as written (whitespace runs collapsed
 * to one space); `file` is relative to `src/app`.
 */
export interface TitleSite {
  file: string;
  binding: string;
  kind: 'echo' | 'control-name' | 'explanation-pending';
  note: string;
}

/** Elements whose `title` is a component input rendering visible heading
 *  text, not a tooltip. */
export const TITLE_INPUT_ELEMENTS: readonly string[] = ['sb-panel-header', 'sb-empty-state', 'sb-confirm-dialog', 'sb-icon'];

export const TITLE_ALLOW: readonly TitleSite[] = [
  { file: 'workspaces/dashboard/panels/intraday-flips.ts', binding: '[attr.title]="row.detail"', kind: 'echo', note: "same SPY numbers as the row's visually hidden span (v259)" },
  // -- shell ---------------------------------------------------------------
  { file: 'shell/shock-pill.ts', binding: '[attr.title]="summary()"', kind: 'echo', note: 'same sentence as its aria-label: the market-shock summary (v210)' },
  { file: 'shell/tape/tape.ts', binding: '[attr.title]="shockTitle()"', kind: 'echo', note: 'same sentence as its aria-label: the market-shock summary (v210)' },
  { file: 'shell/read-only-badge.ts', binding: '[attr.title]="spoken()"', kind: 'echo', note: 'full sentence the badge says in its visually hidden span (v207)' },
  { file: 'shell/profile-menu.ts', binding: '[attr.title]="haloTitle()"', kind: 'control-name', note: 'the avatar menu button: bot up/down beside its aria-label' },
  { file: 'shell/tape/tape.ts', binding: "[attr.title]=\"asOfTime() === ABSENT ? null : 'Tape data as of ' + asOfTime()\"", kind: 'echo', note: 'as-of time; each tile shows its own age' },
  // -- ui primitives ---------------------------------------------------------
  { file: 'ui/age-hint.ts', binding: "[attr.title]=\"'Price is ' + t.replace(' ago', '') + ' old'\"", kind: 'echo', note: 'restates the visible age' },
  { file: 'ui/bar-list.ts', binding: '[title]="row.label"', kind: 'echo', note: 'full text of a truncated bar label' },
  { file: 'ui/direction-arrow.ts', binding: '[title]="text"', kind: 'control-name', note: 'glyph name, same as its aria-label' },
  { file: 'ui/guide-link.ts', binding: '[attr.title]="label()"', kind: 'control-name', note: 'the icon-only "?" link: names where it goes, beside its aria-label (v236)' },
  { file: 'ui/icon.ts', binding: "'[attr.title]': 'tip()'", kind: 'control-name', note: 'names an icon' },
  { file: 'ui/layout.ts', binding: '[attr.title]="tab.icon ? tab.label : null"', kind: 'control-name', note: 'icon-only tab, beside its aria-label' },
  { file: 'ui/matrix.ts', binding: '[attr.title]="cellTitle(row, col, r, c)"', kind: 'echo', note: 'row, column and value the cell colour encodes' },
  { file: 'ui/market-value.ts', binding: '[attr.title]="error()"', kind: 'echo', note: 'full text of the shortened "refresh failed: ..." the cell prints (v248)' },
  { file: 'ui/position-price.ts', binding: '[title]="prevTitle()"', kind: 'echo', note: 'spells out the visible "prev MM-DD" tag: previous close, not live (v248)' },
  { file: 'ui/position-price.ts', binding: "[title]=\"'No live quote -- last close, ' + (row().last_close_date ?? 'date unknown')\"", kind: 'echo', note: 'restates the greyed "close MM-DD" tag the cell prints; moved from trades.ts (v248)' },
  { file: 'ui/plan-cell.ts', binding: '[title]="tooltip()"', kind: 'echo', note: 'the levels the trade detail plan card shows, spelled out' },
  { file: 'ui/status-cell.ts', binding: '[title]="b.title"', kind: 'echo', note: 'same text as the progress bar aria-label: the status label, or the previous-close label (v248)' },
  // -- calendar --------------------------------------------------------------
  // -- cancels / dashboard ---------------------------------------------------
  { file: 'workspaces/dashboard/panels/equity-candles.ts', binding: 'title="Back to today: chart and figures"', kind: 'control-name', note: 'reset button, beside its aria-label' },
  { file: 'workspaces/credit/credit.ts', binding: 'title="CV preview"', kind: 'control-name', note: "the CV iframe's accessible name; an iframe is named by its title (v275)" },
  // -- research / system -----------------------------------------------------
  { file: 'workspaces/research/research.ts', binding: '[attr.title]="row.hypothesis"', kind: 'echo', note: 'full text of a truncated hypothesis' },
  { file: 'workspaces/system/settings-tab.ts', binding: 'title="Default value"', kind: 'echo', note: 'names the default badge the row prints' },
  { file: 'workspaces/system/settings-tab.ts', binding: "[title]=\"'Reset to ' + field.default\"", kind: 'echo', note: 'the default the badge beside it shows' },
  { file: 'workspaces/system/swallowed-errors-panel.ts', binding: '[attr.title]="line.lastSeenAt"', kind: 'echo', note: 'exact timestamp of the relative time shown' },
  // -- trades ----------------------------------------------------------------
  { file: 'workspaces/trades/trade-detail.ts', binding: "[title]=\"'Trade ID: ' + trade.id\"", kind: 'echo', note: 'the id printed beside it' },
  // -- versions / watchlist --------------------------------------------------
  { file: 'workspaces/versions/versions.ts', binding: "[attr.title]=\"component + ' ' + version + ' — click to filter'\"", kind: 'control-name', note: 'filter chip button: names what a click does' },
];

/** Sites a later v194 task converts. Empty once V194-15b lands. */
export const TITLE_PENDING: readonly TitleSite[] = TITLE_ALLOW.filter((s) => s.kind === 'explanation-pending');
