import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterOutlet } from '@angular/router';
import { filter, map } from 'rxjs';

import { ApiClient } from '../api/api-client';
import { Killswitch } from '../api/models';
import { unavailableKillswitch } from '../api/risk-state';
import { EventStream } from '../api/event-stream';
import { ConnectionStore } from '../stores/connection.store';
import { IntradayTrendStore } from '../stores/intraday-trend.store';
import { MarketIndexStore } from '../stores/market-index.store';
import { PreferencesStore } from '../stores/preferences.store';
import { TapeFeed } from '../stores/tape-feed';
import { TapeStore } from '../stores/tape.store';
import { AttentionService } from '../ui/attention/attention.service';
import { CLOCK } from '../ui/clock';
import { ViewportService } from '../ui/breakpoints';
import { Button } from '../ui/button';
import { DensityService } from '../ui/density.service';
import { HINT_HOVER_DELAY_MS, Hint } from '../ui/hint';
import { ThemeService } from '../ui/theme.service';
import { Icon } from '../ui/icon';
import { LongPress } from '../ui/long-press';
import { ProfileMenu } from './profile-menu';
import { RouteLoadingService } from '../routing/route-loading.service';
import { RouteRefreshService } from '../routing/route-refresh.service';
import { RouteTitleService } from '../routing/route-title.service';
import { SessionStore } from '../stores/session.store';
import { ParentLink } from './parent-link';
import { MoreSheet } from './more-sheet';
import { TabBarEditor } from './tab-bar-editor';
import { CommandPalette, isPaletteShortcut, shortcutLabel } from './palette/command-palette';
import { PhoneTabBar } from './phone-tab-bar';
import { RefresherBanner } from './refresher-banner';
import { navEntriesFor, navEntryFor } from './nav';
import { ReadOnlyBadge } from './read-only-badge';
import { SectionTabs } from './section-tabs';
import { ScanProgressStrip } from './scan-progress';
import { LoadBar } from '../ui/load-bar';
import { LiveStore } from '../stores/live.store';
import { LiveDock } from './live/live-dock';
import { KillswitchState, knownPhase, statusEntries as rankedStatus } from './live/live-state';
import { Drawer } from '../ui/layout';
import { closePopovers } from '../ui/popover-panel';
import { StatusBanners } from './status/status-banners';
import { StatusButton } from './status/status-button';
import { LiveValuesStore } from '../stores/live-values.store';
import { RegimeStore } from '../stores/regime.store';
import { Tape } from './tape/tape';
import { BarIndices } from './bar-indices';
import { AttentionToasts } from './attention-toasts';
import { ToastHost } from './toast-host';
import { VoiceChip, voiceWaitsForTap } from './voice-chip';
import { VoiceNotifier } from '../voice/voice-notifier';
import { VoiceSpeaker } from '../voice/voice-speaker';

/**
 * Labelled rail, top bar, connection status, toast host, outlet -- v195 Phase 3.
 *
 * Rendered by App instead of the login form -- it is not itself routed, so
 * there is no state in which the shell exists without a session.
 *
 * **One rail state.** The rail is always 64px, each entry a 24px icon in a
 * 44x44 link named by its aria-label, with an anchored sb-hint that shows
 * the name on hover (after HINT_HOVER_DELAY_MS), on focus and on a touch
 * long-press (v247, spec v240 §5). There is no expanded sidebar, no overlay
 * and no stored collapse choice. The server's pre-v195 sidebar preference
 * is left in place (an older image reads it again on rollback) and is never
 * read or written here.
 *
 * **Scan and bot status live here and nowhere else.** They were on the old
 * Dashboard as well as the header, which meant two renderings of one fact
 * that could disagree; the design system moves them to the shell precisely
 * so a workspace cannot own a second copy. Do not add them to Dashboard.
 *
 * **The parent link.** On a detail page the bar leads with `sb-parent-link`
 * ("‹ Trades"), from 640px (v277 §3.1, correction 18).
 *
 * **The one heading.** The bar's `h1.bar-title` is the page's only `<h1>`:
 * `sb-page` draws none (v277 §3.1).
 */
/** The zoom steps the control offers, as root-font percentages. A closed
 *  set so a stored value can be validated against it. */
const ZOOM_CHOICES = [90, 100, 110, 125] as const;
const ZOOM_DEFAULT = 100;

@Component({
  selector: 'sb-shell',
  imports: [
    RouterOutlet, RouterLink, StatusButton, ToastHost,
    ScanProgressStrip, LoadBar, Icon, Hint, LongPress, ParentLink, StatusBanners, VoiceChip, ProfileMenu, Tape,
    BarIndices, Button, PhoneTabBar, MoreSheet, TabBarEditor, CommandPalette, RefresherBanner, SectionTabs,
    LiveDock, Drawer, ReadOnlyBadge,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './shell.html',
  styleUrl: './shell.component.scss',
  host: { '(document:keydown)': 'onGlobalKeydown($event)' },
})
export class Shell {
  private readonly api = inject(ApiClient);
  private readonly events = inject(EventStream);
  protected readonly session = inject(SessionStore);
  protected readonly connection = inject(ConnectionStore);
  private readonly preferences = inject(PreferencesStore);
  protected readonly routeLoading = inject(RouteLoadingService);
  protected readonly attention = inject(AttentionService);
  private readonly routeRefresh = inject(RouteRefreshService);
  private readonly tape = inject(TapeStore);
  private readonly marketIndex = inject(MarketIndexStore);
  /** The status reads these (v277 §3.2); no surface of their own any more. */
  protected readonly shock = inject(TapeFeed).shock;
  protected readonly intradaySegment = inject(IntradayTrendStore).segment;
  protected readonly clock = inject(CLOCK);

  /** The rail's five work destinations and its foot (System), from the one
   *  nav model the phone bar, More sheet, palette and parent link read
   *  (v202 §1). The /ui gallery is not on it: a developer surface. */
  protected readonly railWork = computed(() => navEntriesFor(this.session.isAdmin()).filter((entry) => !entry.foot));
  protected readonly railFoot = computed(() => navEntriesFor(this.session.isAdmin()).filter((entry) => entry.foot));

  /** The rail hints wait this long on hover, so a pointer crossing the rail
   *  does not flash every label (v247 Decision 6); focus opens at once. */
  protected readonly railHintDelay = HINT_HOVER_DELAY_MS;

  private readonly router = inject(Router);
  private readonly url = toSignal(
    this.router.events.pipe(
      filter((event) => event instanceof NavigationEnd),
      map(() => this.router.url),
    ),
    { initialValue: this.router.url },
  );

  /** The destination and section the current URL belongs to (v202 §1):
   *  the section tabs read it, and the rail (V203-1) lights its entry. */
  protected readonly navHere = computed(() => navEntryFor(this.url()));

  /** v277 §3.1: the page's one h1, in the bar -- the route title, or the
   *  record a detail page names (RouteTitleService.heading). */
  protected readonly heading = inject(RouteTitleService).heading;

  /** The destination the rail lights: one entry, or none off the nav model. */
  protected readonly activePath = computed(() => this.navHere()?.entry.path ?? null);

  /** The tape is the Dashboard's alone (v277 §3.1). */
  readonly onDashboard = computed(() => this.activePath() === '/dashboard');

  /** The rail foot's version hint: the words the old footer block showed,
   *  on one line. Empty until the first /health answer; the template
   *  renders no hint until then. */
  protected readonly versionText = computed(() => {
    const versions = this.connection.versions();
    if (!versions) return '';
    const updated = this.connection.lastUpdated();
    return `ui ${versions.ui} · bot ${versions.bot}${updated ? ` · updated ${updated}` : ''}`;
  });

  /* -- v195 Phase 3: the phone shell ---------------------------------- */

  /** Below 640px the rail gives way to the bottom tab bar and More sheet. */
  private readonly viewport = inject(ViewportService);
  protected readonly isPhone = this.viewport.isPhone;
  /** The search field from 1024px, its icon below (v277 §3.1). */
  protected readonly searchField = computed(() => !this.viewport.isNarrow());
  /** Below 1024px the bar is compact (partner 2026-12-31). */
  protected readonly isNarrow = this.viewport.isNarrow;
  /** The speaker alone below 1024px, and for a viewer up to 1919px (words from 1920),
   *  where the worded badge would squeeze the title under its 96px floor. */
  protected readonly voiceIconOnly = computed(
    () => this.viewport.isNarrow() || (this.session.isViewer() && this.viewport.viewport() !== 'xl'),
  );
  /** The viewer badge adds the account name only where the bar has room for it (v277 §3.1). */
  protected readonly badgeCompact = computed(() => this.viewport.viewport() !== 'xl');

  /** The More sheet's open state. The shell owns it: the tab bar asks, the
   *  sheet reports a close, and a wider window forgets it. */
  protected readonly moreOpen = signal(false);

  /** A sheet left open on a phone must not reappear when the window is
   *  narrowed again later: leaving phone width closes it. */
  private readonly closeMoreOffPhone = effect(() => {
    if (!this.isPhone()) untracked(() => this.closeMore());
  });

  protected toggleMore(): void {
    this.moreOpen.update((open) => !open);
  }

  protected closeMore(): void {
    this.moreOpen.set(false);
    this.closeEditor();
  }

  /** The tab-bar editor (v240 §6) opens over the More sheet and never outlives it. */
  protected readonly editorOpen = signal(false);

  protected openEditor(): void {
    this.editorOpen.set(true);
  }

  protected closeEditor(): void {
    this.editorOpen.set(false);
  }

  /**
   * The phone's search icon and the More sheet's search field both land
   * here (V195-18); both open the command palette, which closes the sheet
   * first.
   */
  protected onSearchRequested(): void {
    this.openPalette();
  }

  /* -- v195 §3.1: the command palette --------------------------------- */

  /** The palette's open state; the shell owns it, like the More sheet's. */
  protected readonly paletteOpen = signal(false);

  /** The trigger's shortcut hint for this platform. */
  protected readonly paletteShortcut = shortcutLabel(typeof navigator === 'undefined' ? '' : navigator.platform);

  /**
   * Every entry point lands here: the top-bar trigger, Ctrl/⌘K, `/`, and
   * through onSearchRequested() the phone's search icon and the More
   * sheet's field. The sheet closes first, so the palette never opens under
   * it; shell.html mounts the palette after the sheet, so the sheet hands
   * focus back before the palette records where to return it.
   */
  protected openPalette(): void {
    // Before the palette records where to return focus.
    closePopovers();
    this.closeMore();
    this.paletteOpen.set(true);
  }

  protected closePalette(): void {
    this.paletteOpen.set(false);
  }

  /** Ctrl/⌘K and `/` (spec §3.1). Ignored while the palette is already
   *  open, and while a native dialog owns the top layer (a confirm dialog or
   *  drawer makes the page behind it inert). */
  protected onGlobalKeydown(event: KeyboardEvent): void {
    if (this.paletteOpen() || !isPaletteShortcut(event)) return;
    if (document.querySelector('dialog[open]')) return;
    event.preventDefault();
    this.openPalette();
  }

  /* -- SR58: font zoom ------------------------------------------------ */

  /**
   * Root font scale, as a percentage.
   *
   * **Persisted through `PreferencesStore`, never `localStorage`** -- a
   * Global Constraint of plan v21. The Jinja version used `localStorage`
   * because it had no alternative; here that would make a setting follow the
   * browser rather than the account, so the same person on a second machine
   * gets a size they never chose and cannot find where it came from.
   */
  protected readonly zoom = signal(ZOOM_DEFAULT);

  /**
   * Applied to `<html>` rather than to a shell element, so it also reaches
   * anything rendered into a portal outside this component -- dialogs, the
   * drawer, the toast host.
   *
   * **`--text-scale`, not `font-size`.** This used to set the root font size
   * on the belief that the design tokens were `rem`-based. They are not:
   * every `--text-*` in `styles/_tokens.scss` is an absolute px, so the root
   * font size reached nothing and the control was inert -- you could pick
   * 125% and watch the page not move. The tokens now multiply through this
   * custom property, which is the thing that actually resizes the type.
   */
  private readonly applyZoom = effect(() => {
    document.documentElement.style.setProperty(
      '--text-scale',
      String(this.zoom() / 100),
    );
  });

  protected setZoom(percent: number): void {
    this.zoom.set(percent);
    this.preferences.update((prefs) => ({ ...prefs, 'shell.zoom': percent }));
  }

  /** One button, not a field -- SR76. Steps through `ZOOM_CHOICES` in
   *  order and wraps from the last back to the first, so repeatedly
   *  clicking cycles the whole set rather than needing a picker. */
  protected cycleZoom(): void {
    const index = ZOOM_CHOICES.indexOf(this.zoom() as (typeof ZOOM_CHOICES)[number]);
    const next = ZOOM_CHOICES[(index + 1) % ZOOM_CHOICES.length];
    this.setZoom(next);
  }

  private readonly applyStoredZoom = effect(() => {
    if (!this.preferences.isLoaded()) return;
    const stored = this.preferences.values()['shell.zoom'];
    untracked(() => {
      // Validated, not trusted: a stale or hand-edited preference must fall
      // back to 100% rather than set the root font to `NaN%` and collapse
      // every rem-based size in the app at once.
      if (typeof stored === 'number' && ZOOM_CHOICES.includes(stored as never)) {
        this.zoom.set(stored);
      }
    });
  });

  /** Row density for this device (v195 §1.4): read by the profile menu,
   *  written through DensityService, which owns `ui.density` and the
   *  `data-density` attribute on <html>. */
  protected readonly density = inject(DensityService);

  /** Trading desk or Dark blue for this browser (specs v225, v277): the profile menu's Theme
   *  row writes through ThemeService, which owns `ui.theme`, `data-theme` and the theme-color
   *  meta. */
  protected readonly theme = inject(ThemeService);

  /**
   * Killswitch state, owned by the shell rather than by RiskStore.
   *
   * The spec requires it to be visible from every workspace, and RiskStore
   * is provided on the /risk route -- it does not exist while you are
   * looking at Trades. This is one observation re-read on a `risk` event, not a
   * second copy of the risk workspace's state.
   *
   * Three-valued (v195): `null` until the first answer, so the status button
   * raises no killswitch state before the first answer.
   */
  protected readonly killObservation = signal<Killswitch | null>(null);
  protected readonly killswitchOn = computed(() => this.killObservation()?.on ?? null);

  /* -- v277 §3.2: "Open activity" -- the Live panel in a drawer ---------- */

  /** /live: the heat the status ranks (rank 7); the Live panel reads the store itself. */
  protected readonly live = inject(LiveStore);

  /** The activity drawer's open state. The shell owns it: the status menu's
   *  "Open activity" asks, the drawer reports its close, leaving the page closes it. */
  readonly activityOpen = signal(false);
  /** The page, without query or fragment: a filter change or RouteRefreshService's
   *  same-URL refresh must not shut a drawer the trader has just opened. */
  private readonly pagePath = computed(() => this.url().split(/[?#]/, 1)[0]);
  private readonly closeActivityOffPage = effect(() => {
    this.pagePath();
    untracked(() => this.activityOpen.set(false));
  });

  openActivity(): void {
    this.activityOpen.set(true);
  }

  private readonly statusButton = viewChild.required(StatusButton);

  /** The drawer's button, Escape, backdrop or a link in it: focus goes back to the status button.
   *  Leaving the page has already shut it, so the drawer's late (closed) does nothing here. */
  closeActivity(): void {
    if (!this.activityOpen()) return;
    this.activityOpen.set(false);
    this.statusButton().focusTrigger();
  }

  /** A link in the drawer closes it: one that only changes the query of this page
   *  keeps the page, and the modal drawer would stay over the result. */
  protected onActivityTap(event: Event): void {
    if ((event.target as Element).closest('a[href]')) this.closeActivity();
  }

  /* -- v277 §3.2: the status button and its banners -------------------- */

  private readonly liveValues = inject(LiveValuesStore);
  private readonly regime = inject(RegimeStore).banner;

  /** Engaged on an answer that says so; unknown once a read has failed; pending before the first answer. */
  readonly killswitchState = computed<KillswitchState>(() => {
    const observed = this.killObservation();
    if (observed === null) return 'pending';
    if (observed.on === true) return 'engaged';
    return observed.availability?.state === 'unavailable' ? 'unknown' : 'off';
  });

  /** Every state that applies, worst first, worded once in live-state.ts; the
   *  button, its menu and the banners all read this one list. */
  readonly statusEntries = computed(() => rankedStatus({
    killswitch: this.killswitchState(),
    botAlive: this.connection.botAlive(),
    streamState: this.connection.state(),
    lastSuccess: this.connection.botLastSuccess(),
    now: this.clock(),
    sessionActive: this.connection.botSessionActive() ?? true,
    utilisationPct: this.live.heat()?.utilisation_pct ?? null,
    shock: this.shock(),
    pricesPaused: this.liveValues.stalled(),
    regime: this.regime(),
    intraday: this.intradaySegment(),
    phase: knownPhase(this.liveValues.status()),
  }));

  private readonly voice = inject(VoiceSpeaker);
  /** The voice chip sits in the bar only while voice waits for its tap (v277 §3.2). */
  protected readonly voiceInBar = computed(() => voiceWaitsForTap(this.voice.state()));

  constructor() {
    // Read once, here rather than in an app initializer: preferences are
    // only meaningful once authenticated, and the shell is the thing that
    // exists exactly when that is true.
    this.preferences.load();

    // Populates the tape before the first scan tick. `TapeStore` itself owns
    // the `scan` refetch (`withHooks` in `tape.store.ts`) -- this is not a
    // second subscription, just the initial load so Lane B is not empty on
    // first paint.
    this.tape.load();
    // Same reasoning for Lane A (`MarketIndexStore` owns its own `scan`
    // refetch) -- it now prices real indices through `/market/tape` rather
    // than rendering a third-party iframe, so it needs the same "don't wait
    // for the first scan tick" initial load Lane B always has.
    this.marketIndex.load();

    // Reading the counter inside the effect is the subscription. The first
    // run is also the initial load, so the load path and the refetch path
    // are the same code and cannot drift apart.
    const risk = this.events.changes('risk');
    effect(() => {
      risk();
      this.refreshKillswitch();
    });
    // v227: speak simple-channel posts while this tab is open. Root service;
    // start() is idempotent and does nothing on a browser without speech.
    inject(VoiceNotifier).start();
    // v254 §4: attention events (fills, targets, stops, gaps, expiries, new
    // alerts) raise a toast that opens the trade. Root service; start() is
    // idempotent.
    inject(AttentionToasts).start();
  }

  protected refreshKillswitch(): void {
    this.api.killswitch().subscribe({
      next: ({ killswitch }) => this.killObservation.set(killswitch),
      error: () => this.killObservation.set(unavailableKillswitch(this.killObservation())),
    });
  }

  protected logout(): void {
    void this.session.logout();
  }
}
