import { HttpClient, HttpContext, HttpEvent, HttpEventType, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, filter, map, of } from 'rxjs';

import { SKIP_ROUTE_REFRESH } from './interceptors';
import type { EventRange } from '../stores/system.store';
import type { TimeWindow } from '../workspaces/dashboard/panels/equity-range.model';

import {
  AdminUser,
  AnalyticsBenchmark,
  AnalyticsByDimension,
  AnalyticsByDimensions,
  AnalyticsCalibration,
  AnalyticsDailyR,
  AnalyticsEquityCurve,
  AnalyticsHeatGrid,
  AnalyticsExitQuality,
  AnalyticsJournal,
  AnalyticsPartials,
  AnalyticsPerformance,
  AnalyticsPlans,
  AnalyticsRHistogram,
  AnalyticsRegistry,
  AnalyticsSnapshot,
  AnalyticsStrategies,
  AnalyticsVarianceBand,
  BookScope,
  BotRestartResult,
  CalendarDaySparklines,
  CalendarDayTrades,
  ChartResponse,
  ClearHistoryResult,
  ClearResult,
  CloseOpenResult,
  CloseScope,
  Credit,
  CreditCvMeta,
  CreditProfileInput,
  CvUploadEvent,
  Dashboard,
  MarketUpdates,
  DashboardScope,
  Collection,
  EquityBasis,
  EquityCandlesResponse,
  EquityTimeframe,
  ExpectancyAttribution,
  FeedKindFamily,
  FeedPostsPage,
  GateCounterfactual,
  GuideChapter,
  GuideIndex,
  Health,
  Identity,
  Job,
  JobList,
  JobResult,
  JobStarted,
  ExtBrakeResult,
  KillswitchResult,
  LogClearResult,
  Logs,
  OverrideFidelity,
  PnlCalendar,
  Preferences,
  Proposal,
  ProposalList,
  IntradayResponse,
  RegimeResponse,
  ReportEnvelope,
  ResearchLedger,
  Risk,
  ScanCommandResult,
  ScanStatus,
  Settings,
  SettingsImportResult,
  SettingsPreview,
  SettingsSaveResult,
  EventsSummary,
  SystemHealth,
  TapeResponse,
  TickerAddResult,
  TickerList,
  TickerRemoveResult,
  TickerSuggestions,
  TradeDetail,
  TradeCollection,
  TradeNote,
  TradeQuery,
  TradeRow,
  TradeJournal,
  TuneDefaults,
  VersionHistory,
  LiveSnapshot,
  RthCfPayload,
} from './models';

export interface BenchmarkParams { from?: string; to?: string; capture?: string; limit?: number; before?: string }

/** Omits unset scope fields so one state has one request URL (v94 D2/D5). */
export function scopeParams(scope?: Partial<BookScope> | null, extra?: Record<string, string>): HttpParams {
  let params = new HttpParams();
  for (const [key, value] of Object.entries(extra ?? {})) params = params.set(key, value);
  for (const field of ['from', 'to', 'ledger', 'strategy', 'horizon', 'direction'] as const) {
    const value = scope?.[field]; if (value) params = params.set(field, String(value));
  }
  return params;
}

/** The application's only HTTP surface.
 *
 * **Components never inject `HttpClient`, and never inject this.** Stores
 * call `ApiClient`; components read stores. The rule is what keeps refetch
 * logic in one layer -- once a component can fetch, "refetch on this event"
 * ends up implemented three times with three different loading flags.
 *
 * Every method is a thin typed wrapper over one endpoint, with no caching,
 * no merging and no retry. Freshness is the event stream's job (sub-project
 * 2): an event means refetch, and a client that cached would be the thing
 * standing between the event and the new data.
 */
@Injectable({ providedIn: 'root' })
export class ApiClient {
  private readonly http = inject(HttpClient);

  /** Relative, so it works identically behind `ng serve`'s proxy, behind
   *  Flask in the container, and behind any reverse proxy in front. */
  private readonly base = '/api/v1';
  private readonly skipRouteRefresh = { context: new HttpContext().set(SKIP_ROUTE_REFRESH, true) };

  /* -- session --------------------------------------------------------- */

  /** Not auth-guarded server-side: this is the "am I logged in" question the
   *  SPA asks at boot, and a 401 would make it unanswerable. */
  session(): Observable<Identity> {
    return this.http.get<Identity>(`${this.base}/session`);
  }

  login(username: string, password: string): Observable<Identity> {
    return this.http.post<Identity>(`${this.base}/session`, { username, password }, this.skipRouteRefresh);
  }

  logout(): Observable<Identity> {
    return this.http.delete<Identity>(`${this.base}/session`, this.skipRouteRefresh);
  }

  /* -- users (v207, admin-only) ---------------------------------------- */

  /** Unwrapped here: the envelope carries nothing but the list, and the
   *  store should not have to know it exists. */
  listUsers(): Observable<AdminUser[]> {
    return this.http.get<{ users: AdminUser[] }>(`${this.base}/users`).pipe(map((body) => body.users));
  }

  /** 409 `conflict` for a taken name (case-insensitive) or the `.env`
   *  admin's own; 400 `invalid` names the field. */
  createUser(body: { username: string; password: string }): Observable<AdminUser> {
    return this.http.post<AdminUser>(`${this.base}/users`, body, this.skipRouteRefresh);
  }

  /** Disabling ends the viewer's live sessions server-side (V207-6). */
  setUserDisabled(id: number, disabled: boolean): Observable<AdminUser> {
    return this.http.patch<AdminUser>(`${this.base}/users/${id}`, { disabled }, this.skipRouteRefresh);
  }

  /** 204, no body. Ends the viewer's live sessions. */
  resetUserPassword(id: number, password: string): Observable<void> {
    return this.http.post<void>(`${this.base}/users/${id}/password`, { password }, this.skipRouteRefresh);
  }

  deleteUser(id: number): Observable<void> {
    return this.http.delete<void>(`${this.base}/users/${id}`, this.skipRouteRefresh);
  }

  health(): Observable<Health> {
    return this.http.get<Health>(`${this.base}/health`);
  }

  /** v203: the dock's one read -- heat, plans awaiting order, the killswitch
   *  and recent activity, from Postgres only (spec v202 §5). The server
   *  defaults `limit` to 8 and caps it at 50. */
  live(limit?: number): Observable<LiveSnapshot> {
    const params = limit === undefined ? new HttpParams() : new HttpParams().set('limit', String(limit));
    return this.http.get<LiveSnapshot>(`${this.base}/live`, { params });
  }

  /* -- v201: live market values ------------------------------------------ */

  /** Everything that changed since `since` (null: everything held). */
  marketUpdates(since: string | null): Observable<MarketUpdates> {
    const options = since === null ? {} : { params: { since } };
    return this.http.get<MarketUpdates>(`${this.base}/market/updates`, options);
  }

  /** Ask the refresher for fresh quotes or snapshots. The answer arrives as a market event. */
  refreshMarket(body: { symbols: string[]; snapshots?: string[] }): Observable<{ queued: number }> {
    return this.http.post<{ queued: number }>(`${this.base}/market/refresh`, body, this.skipRouteRefresh);
  }

  /* -- v227: voice notifications ------------------------------------------ */

  /** Simple-channel posts after `after`, oldest first. `null` asks only for
   *  `latest_id` (the server returns no items), which is how a fresh page
   *  starts without speaking a backlog. */
  feedPosts(after: number | null, limit = 20): Observable<FeedPostsPage> {
    let params = new HttpParams().set('limit', String(limit));
    if (after !== null) params = params.set('after', String(after));
    return this.http.get<FeedPostsPage>(`${this.base}/feed-posts`, { params });
  }

  /** The kinds Settings may silence, grouped by family. */
  feedPostKinds(): Observable<FeedKindFamily[]> {
    return this.http
      .get<{ families: FeedKindFamily[] }>(`${this.base}/feed-posts/kinds`)
      .pipe(map((body) => body.families));
  }

  /* -- dashboard --------------------------------------------------------- */

  /** SR58 — the scope is a query parameter, so the server does the date
   *  filtering. A client-side scope over an all-time payload could not
   *  narrow the realised figures at all. */
  dashboard(mode?: DashboardScope, window?: TimeWindow | null): Observable<Dashboard> {
    let params = new HttpParams();
    if (mode) params = params.set('mode', mode);
    if (window) params = params.set('from', window.from).set('to', window.to);
    return this.http.get<Dashboard>(`${this.base}/dashboard`, { params });
  }

  /* -- trades ---------------------------------------------------------- */

  /** `openedFrom`/`openedTo` and `closedFrom`/`closedTo` are handled here
   *  rather than by `toParams`: the
   *  wire names (`opened_from`/`opened_to`, R6-01) don't match the store's
   *  own camelCase field names, and `toParams` sends a key as-is. Same
   *  pattern as `analyticsPerformance`'s `from`/`to` below -- an omitted or
   *  null bound is left off the URL rather than sent empty. */
  trades(query: TradeQuery = {}): Observable<TradeCollection> {
    const { openedFrom, openedTo, closedFrom, closedTo, ...rest } = query;
    let params = toParams(rest);
    if (openedFrom) params = params.set('opened_from', openedFrom);
    if (openedTo) params = params.set('opened_to', openedTo);
    if (closedFrom) params = params.set('closed_from', closedFrom);
    if (closedTo) params = params.set('closed_to', closedTo);
    return this.http.get<TradeCollection>(`${this.base}/trades`, {
      params,
    });
  }

  trade(id: string): Observable<TradeDetail> {
    return this.http.get<TradeDetail>(`${this.base}/trades/${encodeURIComponent(id)}`);
  }

  closeTrade(id: string): Observable<TradeDetail> {
    return this.http.post<TradeDetail>(
      `${this.base}/trades/${encodeURIComponent(id)}/close`, {},
    );
  }

  cancelTrade(id: string): Observable<TradeDetail> {
    return this.http.post<TradeDetail>(
      `${this.base}/trades/${encodeURIComponent(id)}/cancel`, {},
    );
  }

  deleteTrade(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/trades/${encodeURIComponent(id)}`);
  }

  /** Banks every ACTIVE/PARTIAL position (or, with `scope`, just the one).
   *  NOT clearOpenTrades below, which deletes the records instead. */
  closeOpenTrades(scope?: CloseScope): Observable<CloseOpenResult> {
    let params = new HttpParams();
    if (scope) params = params.set('scope', scope);
    return this.http.post<CloseOpenResult>(`${this.base}/trades/close-open`, {}, { params });
  }

  clearOpenTrades(): Observable<ClearResult> {
    return this.http.post<ClearResult>(`${this.base}/trades/clear-open`, {});
  }

  clearTradeHistory(force = false): Observable<ClearHistoryResult> {
    return this.http.post<ClearHistoryResult>(`${this.base}/trades/clear-history`, force ? { force: true } : {});
  }

  setTradeNote(id: string, note: string): Observable<TradeNote> {
    return this.http.put<TradeNote>(
      `${this.base}/trades/${encodeURIComponent(id)}/note`, { note },
    );
  }

  /** SR55 — one position's excursions, tags and auto-lesson. Never 404s for
   *  an unjournaled trade; it answers `journaled: false`. */
  tradeJournal(tradeId: string): Observable<TradeJournal> {
    return this.http.get<TradeJournal>(
      `${this.base}/trades/${encodeURIComponent(tradeId)}/journal`);
  }

  /** The CSV export URL. Returned rather than fetched: the browser should
   *  download this through a normal navigation so it gets a Save dialog and
   *  the server's filename, which an XHR would throw away.
   *
   *  **Takes no query, deliberately.** It used to pass the current one, and
   *  the endpoint ignored every parameter — so a user who filtered to one
   *  ticker and clicked Export got the whole book, with nothing on screen
   *  saying so (NG54). The endpoint exports the TRADE LOG, which is not the
   *  set this collection shows: the collection joins plans and trades, and a
   *  PENDING plan has no trade to export. `status=PENDING` is not a filter
   *  the export could honour even in principle.
   *
   *  So the link stops promising a filter rather than the endpoint inventing
   *  one. Byte-parity with the Jinja route — which the acceptance gate
   *  checks — is preserved by construction. */
  tradesExportUrl(): string {
    return `${this.base}/trades/export.csv`;
  }

  /* -- analytics ------------------------------------------------------- */

  analyticsSnapshot(): Observable<AnalyticsSnapshot> {
    return this.http.get<AnalyticsSnapshot>(`${this.base}/analytics/snapshot`);
  }

  /**
   * SR54 — the range is a query parameter, for the same reason the Trades
   * filters are: it has to reach the arithmetic. A range applied client-side
   * to an all-time payload would scope the charts and leave every KPI card
   * reading all-time, which is worse than no range control at all.
   *
   * An omitted bound is omitted from the URL rather than sent empty, so the
   * server sees "unbounded" instead of having to treat `''` as unset.
   */
  analyticsPerformance(scope?: Partial<BookScope> | null):
    Observable<AnalyticsPerformance> {
    return this.http.get<AnalyticsPerformance>(
      `${this.base}/analytics/performance`, { params: scopeParams(scope) });
  }

  /** v85 D39 (R9-01) — one point per closed trade, cumulative in R, with a
   *  drawdown-from-peak series alongside it. Same from/to vocabulary as
   *  `analyticsPerformance`, plus an optional `strategy` scope the
   *  Performance tab's overall payload does not take. */
  analyticsEquityCurve(scope?: Partial<BookScope> | null):
    Observable<AnalyticsEquityCurve> {
    return this.http.get<AnalyticsEquityCurve>(
      `${this.base}/analytics/equity-curve`, { params: scopeParams(scope) });
  }

  /** v255 -- realised R in 0.5R bins with mean, median and the mean without
   *  the best trade, over the same scope as the equity curve. R only: the
   *  server does no currency conversion here. */
  analyticsRHistogram(scope?: Partial<BookScope> | null): Observable<AnalyticsRHistogram> {
    return this.http.get<AnalyticsRHistogram>(
      `${this.base}/analytics/r-histogram`, { params: scopeParams(scope) });
  }

  /** v255 -- realised R summed by close day, each day with its trades. */
  analyticsDailyR(scope?: Partial<BookScope> | null): Observable<AnalyticsDailyR> {
    return this.http.get<AnalyticsDailyR>(
      `${this.base}/analytics/daily-r`, { params: scopeParams(scope) });
  }

  /** v85 D40 (R9-02) — one row per strategy or per horizon, carrying BOTH
   *  ExpR and total R; the Performance tab's strategy table and horizon
   *  bars share this one endpoint and toggle client-side (R9-05). */
  analyticsByDimension(dim: string, scope?: Partial<BookScope> | null): Observable<AnalyticsByDimension> {
    const params = scopeParams(scope, { dim });
    return this.http.get<AnalyticsByDimension>(
      `${this.base}/analytics/by-dimension`, { params });
  }

  /** v249 -- several dimensions in one request; one block per dimension. */
  analyticsByDimensions(dims: readonly string[], scope?: Partial<BookScope> | null): Observable<AnalyticsByDimensions> {
    const params = scopeParams(scope, { dims: dims.join(',') });
    return this.http.get<AnalyticsByDimensions>(`${this.base}/analytics/by-dimension`, { params });
  }

  /** SR55 — the trailing-week digest and recurring lessons. */
  analyticsJournal(scope?: Partial<BookScope> | null, lessons?: number): Observable<AnalyticsJournal> {
    return this.http.get<AnalyticsJournal>(`${this.base}/analytics/journal`, { params: scopeParams(scope, lessons ? { lessons: String(lessons) } : undefined) });
  }

  analyticsStrategies(scope?: Partial<BookScope> | null): Observable<AnalyticsStrategies> {
    return this.http.get<AnalyticsStrategies>(`${this.base}/analytics/strategies`, { params: scopeParams(scope) });
  }

  analyticsCalibration(): Observable<AnalyticsCalibration> {
    return this.http.get<AnalyticsCalibration>(`${this.base}/analytics/calibration`);
  }

  /** v142 — the Partials tab: TP1->TP2 conversion and runner counterfactuals. */
  analyticsPartials(scope?: Partial<BookScope> | null): Observable<AnalyticsPartials> {
    return this.http.get<AnalyticsPartials>(`${this.base}/analytics/partials`, { params: scopeParams(scope) });
  }

  /** v267: the 23h-vs-RTH comparison. Unscoped by design: the decisive test is
   *  registered over the whole v267 book (V267-27). */
  rthCf(): Observable<RthCfPayload> {
    return this.http.get<RthCfPayload>(`${this.base}/analytics/rth-cf`);
  }

  /** v208 — account-wide benchmark data, without BookScope fields. */
  analyticsBenchmark(params: BenchmarkParams = {}): Observable<AnalyticsBenchmark> {
    let query = new HttpParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== '') query = query.set(key, String(value));
    }
    return this.http.get<AnalyticsBenchmark>(`${this.base}/analytics/benchmark`, { params: query });
  }

  /** v175 — the whole-book losing-run band. Unscoped on purpose: the route
   *  rejects any query parameter, so no `BookScope` is ever sent. */
  analyticsVarianceBand(): Observable<AnalyticsVarianceBand> {
    return this.http.get<AnalyticsVarianceBand>(`${this.base}/analytics/variance-band`);
  }

  /** v173 — manual overrides vs the engine. Global: every manual close, never scoped. */
  analyticsOverrideFidelity(): Observable<OverrideFidelity> {
    return this.http.get<OverrideFidelity>(`${this.base}/analytics/override-fidelity`);
  }

  analyticsExitQuality(scope?: Partial<BookScope> | null): Observable<AnalyticsExitQuality> {
    return this.http.get<AnalyticsExitQuality>(`${this.base}/analytics/exit-quality`, { params: scopeParams(scope) });
  }

  analyticsHeatGrid(scope?: Partial<BookScope> | null): Observable<AnalyticsHeatGrid> {
    return this.http.get<AnalyticsHeatGrid>(`${this.base}/analytics/heat-grid`, { params: scopeParams(scope) });
  }

  analyticsRegistry(): Observable<AnalyticsRegistry> {
    return this.http.get<AnalyticsRegistry>(`${this.base}/analytics/registry`);
  }

  analyticsPlans(): Observable<AnalyticsPlans> {
    return this.http.get<AnalyticsPlans>(`${this.base}/analytics/plans`);
  }

  /* -- research ---------------------------------------------------------- */

  /** The whole pre-registration ledger. Filtering and paging are client-side. */
  researchLedger(): Observable<ResearchLedger> {
    return this.http.get<ResearchLedger>(`${this.base}/research/ledger`);
  }

  /* -- guide ------------------------------------------------------------- */

  /** The guide's chapters and headings, in reading order. */
  guide(): Observable<GuideIndex> {
    return this.http.get<GuideIndex>(`${this.base}/guide`);
  }

  /** One chapter, placeholders resolved. 404 `not_found` for an unknown slug. */
  guideChapter(slug: string): Observable<GuideChapter> {
    return this.http.get<GuideChapter>(`${this.base}/guide/${encodeURIComponent(slug)}`);
  }

  /* -- v275: credit (two public reads, two admin writes) ----------------- */

  /** Public: answers logged out too (`access.PUBLIC_READS`). */
  credit(): Observable<Credit> {
    return this.http.get<Credit>(`${this.base}/credit`);
  }

  /** Replaces the profile whole. Skips the route refresh: the Credit page
   *  must not be re-resolved under an open form (trap T8). */
  saveCredit(body: CreditProfileInput): Observable<Credit> {
    return this.http.put<Credit>(`${this.base}/credit`, body, this.skipRouteRefresh);
  }

  /** Multipart field `file`, with upload progress. The declared type is not
   *  trusted server-side; the client checks type and size before calling. */
  uploadCv(file: File): Observable<CvUploadEvent> {
    const body = new FormData();
    body.append('file', file, file.name);
    // One line: write-calls.spec finds a write by `this.http.<verb>` on a single line.
    const request = this.http.post<CreditCvMeta>(`${this.base}/credit/cv`, body, {
      ...this.skipRouteRefresh,
      reportProgress: true,
      observe: 'events',
    });
    return request.pipe(
      map(toUploadEvent),
      filter((event): event is CvUploadEvent => event !== null),
    );
  }

  /* -- reports ----------------------------------------------------------- */

  /** v146's latest result, or `status: 'not_run'`. Never recomputed here. */
  reportExpectancyAttribution(): Observable<ReportEnvelope<ExpectancyAttribution>> {
    return this.http.get<ReportEnvelope<ExpectancyAttribution>>(`${this.base}/reports/expectancy-attribution`);
  }

  /** v147's latest result, or `status: 'not_run'`. */
  reportGateCounterfactual(): Observable<ReportEnvelope<GateCounterfactual>> {
    return this.http.get<ReportEnvelope<GateCounterfactual>>(`${this.base}/reports/gate-counterfactual`);
  }

  /* -- jobs and tuning proposals ---------------------------------------- */

  jobs(): Observable<JobList> {
    return this.http.get<JobList>(`${this.base}/jobs`);
  }

  job(id: string): Observable<Job> {
    return this.http.get<Job>(`${this.base}/jobs/${encodeURIComponent(id)}`);
  }

  /** A finished tuning job's grid — one row per parameter combination, each
   *  carrying its own `row_index` and whether it cleared the acceptance bar.
   *
   *  Returns an empty grid rather than 404ing while the job is still running,
   *  so the caller distinguishes "not finished" from "failed" by the job's own
   *  state, which it already has (SR51). */
  jobResult(id: string): Observable<JobResult> {
    return this.http.get<JobResult>(
      `${this.base}/jobs/${encodeURIComponent(id)}/result`,
    );
  }

  startTuneJob(args: Record<string, unknown>): Observable<JobStarted> {
    return this.http.post<JobStarted>(`${this.base}/jobs/tune`, args);
  }

  /** v162 — the Tuning launcher's training-data default and choices. */
  getTuneDefaults(): Observable<TuneDefaults> {
    return this.http.get<TuneDefaults>(`${this.base}/jobs/tune/defaults`);
  }

  proposals(): Observable<ProposalList> {
    return this.http.get<ProposalList>(`${this.base}/analytics/tuning/proposals`);
  }

  createProposal(body: Record<string, unknown>): Observable<Proposal> {
    return this.http.post<Proposal>(`${this.base}/analytics/tuning/proposals`, body);
  }

  deleteProposal(filename: string): Observable<void> {
    return this.http.delete<void>(
      `${this.base}/analytics/tuning/proposals/${encodeURIComponent(filename)}`,
    );
  }

  /* -- watchlist -------------------------------------------------------- */

  tickers(): Observable<TickerList> {
    return this.http.get<TickerList>(`${this.base}/watchlist/tickers`);
  }

  /** Always a list, single add included: the endpoint absorbs both, and two
   *  client methods over one endpoint is how the two grow different
   *  validation. */
  addTickers(tickers: string[]): Observable<TickerAddResult> {
    return this.http.post<TickerAddResult>(`${this.base}/watchlist/tickers`, { tickers });
  }

  removeTicker(symbol: string): Observable<TickerRemoveResult> {
    return this.http.delete<TickerRemoveResult>(
      `${this.base}/watchlist/tickers/${encodeURIComponent(symbol)}`,
    );
  }

  suggestTickers(q: string): Observable<TickerSuggestions> {
    return this.http.get<TickerSuggestions>(`${this.base}/watchlist/suggest`, {
      params: { q },
    });
  }

  /* -- versions -------------------------------------------------------- */

  /** The ui/bot pairing history behind the Versions workspace. Served from a
   *  committed file, so it is cheap and never touches git at runtime. */
  versionHistory(): Observable<VersionHistory> {
    return this.http.get<VersionHistory>(`${this.base}/versions`);
  }

  /* -- risk ------------------------------------------------------------ */

  risk(): Observable<Risk> {
    return this.http.get<Risk>(`${this.base}/risk`);
  }

  /** The killswitch alone, for the shell banner on every page -- `risk()`
   *  rebuilds the whole exposure picture server-side to answer one boolean. */
  killswitch(): Observable<KillswitchResult> {
    return this.http.get<KillswitchResult>(`${this.base}/risk/killswitch`);
  }

  /** Returns the killswitch alone, not the whole risk resource: rebuilding
   *  that server-side means re-clustering open positions, which fetches
   *  daily history per ticker. The `risk` event that follows is what brings
   *  the rest of the page up to date. */
  setKillswitch(on: boolean, reason?: string): Observable<KillswitchResult> {
    return this.http.post<KillswitchResult>(`${this.base}/risk/killswitch`, {
      on,
      reason,
    });
  }

  /** v267: clear the extended-hours brake. The route accepts exactly
   *  `{on: false}`: only the bot trips the brake. */
  clearExtBrake(): Observable<ExtBrakeResult> {
    return this.http.post<ExtBrakeResult>(`${this.base}/risk/ext-brake`, { on: false });
  }

  /* -- system ---------------------------------------------------------- */

  settings(): Observable<Settings> {
    return this.http.get<Settings>(`${this.base}/system/settings`);
  }

  /** Both take the CHANGED fields only, wrapped in `settings` — the server
   *  overlays them on what is on disk before diffing, so a partial body is
   *  the expected shape rather than a shortcut. The wrapper is added here
   *  and not by callers: a body posted bare is a 400 that reads like a
   *  validation error. */
  previewSettings(settings: Record<string, unknown>): Observable<SettingsPreview> {
    return this.http.post<SettingsPreview>(
      `${this.base}/system/settings/preview`,
      { settings }, this.skipRouteRefresh
    );
  }

  /** Returns the diff that was written, NOT the settings document — the
   *  form reloads through `settings()` so it re-reads what is on disk. */
  saveSettings(settings: Record<string, unknown>): Observable<SettingsSaveResult> {
    return this.http.put<SettingsSaveResult>(`${this.base}/system/settings`, { settings }, this.skipRouteRefresh);
  }

  /** A URL, not a request -- same reason as the CSV export. */
  settingsExportUrl(): string {
    return `${this.base}/system/settings/export`;
  }

  importSettings(
    body: FormData | Record<string, unknown>,
  ): Observable<SettingsImportResult> {
    return this.http.post<SettingsImportResult>(
      `${this.base}/system/settings/import`,
      body,
    );
  }

  logs(source?: string, lines?: number): Observable<Logs> {
    return this.http.get<Logs>(`${this.base}/system/logs`, {
      params: toParams({ source, lines }),
    });
  }

  logsRawUrl(source?: string): string {
    const params = toParams({ source }).toString();
    return `${this.base}/system/logs/raw${params ? `?${params}` : ''}`;
  }

  clearLogs(source?: string): Observable<LogClearResult> {
    return this.http.delete<LogClearResult>(`${this.base}/system/logs`, {
      params: toParams({ source }),
    });
  }

  scanStatus(): Observable<ScanStatus> {
    return this.http.get<ScanStatus>(`${this.base}/system/scan`);
  }

  /** v148 — provider rows and swallowed-error counts for System → Scan. */
  systemHealth(): Observable<SystemHealth> {
    return this.http.get<SystemHealth>(`${this.base}/system/health`);
  }

  /** v261 — the event-file summary behind System → Events. Read-only and
   *  never polled: a cold 10-day read is seconds of CPU on the one admin worker. */
  eventsSummary(days: EventRange): Observable<EventsSummary> {
    return this.http.get<EventsSummary>(`${this.base}/system/events/summary`, {
      params: toParams({ days }),
    });
  }

  triggerScan(): Observable<ScanCommandResult> {
    return this.http.post<ScanCommandResult>(`${this.base}/system/scan/trigger`, {});
  }

  stopScan(): Observable<ScanCommandResult> {
    return this.http.post<ScanCommandResult>(`${this.base}/system/scan/stop`, {});
  }

  pauseScan(): Observable<ScanCommandResult> {
    return this.http.post<ScanCommandResult>(`${this.base}/system/scan/pause`, {});
  }

  resumeScan(): Observable<ScanCommandResult> {
    return this.http.post<ScanCommandResult>(`${this.base}/system/scan/resume`, {});
  }

  /** 503 `unavailable` when the Docker socket is not mounted. That is not a
   *  failure to restart -- it is a deployment that cannot, which the caller
   *  must tell apart from a restart that went wrong. */
  restartBot(): Observable<BotRestartResult> {
    return this.http.post<BotRestartResult>(`${this.base}/system/bot/restart`, {});
  }

  preferences(): Observable<{ preferences: Preferences }> {
    return this.http.get<{ preferences: Preferences }>(`${this.base}/system/preferences`);
  }

  savePreferences(preferences: Preferences): Observable<{ preferences: Preferences }> {
    return this.http.put<{ preferences: Preferences }>(
      `${this.base}/system/preferences`, { preferences }, this.skipRouteRefresh
    );
  }

  /* -- market ---------------------------------------------------------- */

  /** Everything any chart draws, keyed by TICKER. The plan is an optional
   *  `trade_id` on top: its lines, its working stop and its overlays only
   *  exist relative to a position, but the candles, indicators and volume
   *  profile do not, and requiring a trade for them is what forced a second
   *  endpoint and a second chart component.
   *
   *  `trade_id` and `window` both ride through `toParams` rather than being
   *  baked into the path: an out-of-range window is a 400 the caller must
   *  see, so nothing here clamps or defaults it. */
  chart(ticker: string, params: Record<string, unknown> = {}): Observable<ChartResponse> {
    return this.http.get<ChartResponse>(
      `${this.base}/market/chart/${encodeURIComponent(ticker)}`,
      { params: toParams(params) },
    );
  }

  /** Lane B's rows. Returns an empty response without a request when nothing
   *  is flagged: the tape is hidden in that state, and an empty round-trip on
   *  every scan tick would be pure noise. */
  tape(symbols: string[]): Observable<TapeResponse> {
    if (!symbols.length) return of({ as_of: new Date().toISOString(), rows: [] });
    const query = encodeURIComponent(symbols.join(','));
    return this.http.get<TapeResponse>(`${this.base}/market/tape?symbols=${query}`);
  }

  /** v239: the daily bear-regime reading for the coming session (shadow). */
  marketRegime(): Observable<RegimeResponse> {
    return this.http.get<RegimeResponse>(`${this.base}/market/regime`);
  }

  /** v259: SPY's intraday trend, today's flips and today's held setups. */
  marketIntraday(): Observable<IntradayResponse> {
    return this.http.get<IntradayResponse>(`${this.base}/market/intraday`);
  }

  /** Equity candles for the Dashboard chart (v172). `limit` is left to the
   *  server's default (120) unless given. `before` (v181) pages older
   *  history: an oldest candle's `t`, sent back unchanged. */
  equityCandles(
    tf: EquityTimeframe,
    basis: EquityBasis,
    limit?: number,
    before?: string,
  ): Observable<EquityCandlesResponse> {
    let params = new HttpParams().set('tf', tf).set('basis', basis);
    if (limit !== undefined) params = params.set('limit', String(limit));
    if (before !== undefined) params = params.set('before', before);
    return this.http.get<EquityCandlesResponse>(`${this.base}/equity/candles`, { params });
  }

  /** One month of daily P&L, plus the all-history context beside it. */
  calendarPnl(query: {
    month: string;
    strategy?: string;
    horizon?: string;
  }): Observable<PnlCalendar> {
    let params = new HttpParams().set('month', query.month);
    if (query.strategy) params = params.set('strategy', query.strategy);
    if (query.horizon) params = params.set('horizon', query.horizon);
    return this.http.get<PnlCalendar>(`${this.base}/calendar/pnl`, { params });
  }

  /** Every trade closed on one day. 404s for a day with no closes, which
   *  the store surfaces as an empty drawer rather than an error. */
  calendarPnlDay(query: {
    date: string;
    strategy?: string;
    horizon?: string;
  }): Observable<CalendarDayTrades> {
    let params = new HttpParams().set('date', query.date);
    if (query.strategy) params = params.set('strategy', query.strategy);
    if (query.horizon) params = params.set('horizon', query.horizon);
    return this.http.get<CalendarDayTrades>(`${this.base}/calendar/pnl/day`, {
      params,
    });
  }

  /** Daily-close sparklines for one day's rows (v165 D4). Fetched after the
   *  day itself so the page renders before any bar file is read. */
  calendarPnlDaySparklines(query: {
    date: string;
    strategy?: string;
    horizon?: string;
  }): Observable<CalendarDaySparklines> {
    let params = new HttpParams().set('date', query.date);
    if (query.strategy) params = params.set('strategy', query.strategy);
    if (query.horizon) params = params.set('horizon', query.horizon);
    return this.http.get<CalendarDaySparklines>(`${this.base}/calendar/pnl/day/sparklines`, {
      params,
    });
  }
}

/** One upload event as the page sees it: progress in whole percent (0 while
 *  the browser does not know the total), then the stored file's metadata.
 *  Every other HttpEvent (sent, headers, download progress) is dropped. */
function toUploadEvent(event: HttpEvent<CreditCvMeta>): CvUploadEvent | null {
  if (event.type === HttpEventType.UploadProgress) {
    const percent = event.total ? Math.round((100 * event.loaded) / event.total) : 0;
    return { kind: 'progress', percent };
  }
  if (event.type === HttpEventType.Response && event.body) {
    return { kind: 'done', cv: event.body };
  }
  return null;
}

/** Drop undefined/null/empty entries and stringify the rest.
 *
 * Empty values are dropped rather than sent as `?ticker=`, because the API
 * rejects a parameter it does not recognise but treats an empty one as
 * absent -- so sending them would work, and would put a dozen meaningless
 * pairs in every URL and in the log the SPA displays.
 */
// Takes `object` rather than Record<string, unknown>: a declared interface
// like TradeQuery has no index signature, so it is not assignable to a
// Record, and widening the callers instead would mean giving every query
// interface an index signature -- which would then accept any key at all and
// throw away the compile-time check that a filter name is one the API knows.
function toParams(query: object): HttpParams {
  let params = new HttpParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue;
    params = params.set(key, String(value));
  }
  return params;
}
