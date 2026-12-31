#!/usr/bin/env node
/**
 * v179 layout audit -- the pre-merge check for every UI change
 * (docs/claude/ui-design.md § Checklist; spec
 * docs/superpowers/specs/2026-10-19-v179-mobile-layout-consistency-design.md §3.5, §6a.6).
 *
 * Visits every route and tab (layout-audit-lib.mjs ROUTES) at each width,
 * headless, on browse.mjs's persistent profile, and reports thirteen checks:
 *   overflow   the page (document, body or the shell's <main> pane) is wider than the viewport
 *   offscreen  text past the right edge of the viewport, outside any scroll box
 *   clipped    text cut by its own overflow/ellipsis or by an overflow:hidden ancestor (never sr-only)
 *   tap        an interactive hit area under 44x44px (widths <= 1023 only; counts .sb-hit's ::after
 *              and a checkbox's label)
 *   text       text under 11px (SVG text at its rendered size)
 *   baseline   side-by-side text in one flex/grid row whose baselines differ by more than 2px
 *              (landmark columns -- main, aside, nav -- are regions, not a text line)
 *   vcenter    a table cell's content more than 2px off the middle of its row, or an icon
 *              (svg, img, checkbox/radio) more than 2px off the centre line of the text beside it
 *   hint       an sb-hint popover that, opened the way the device opens it (hover at 1440, tap at
 *              <= 1023), is zero-size, past a viewport edge, or not topmost at its centre and at
 *              its top-left + 8px (spec v194 A2; the trigger's aria-label names it). Never allowed.
 *   rail-label an icon-rail entry (nav.rail a.rail-link; widths >= 640 only, the phone navigates by
 *              its tab bar) with no accessible name, no aria-describedby role="tooltip", or a
 *              tooltip whose text is not its name (v247 Decision 12, spec v240 §5). Never allowed.
 *   dock       from 1024px the docked Live column (aside.live-column) missing, over main.workspace's
 *              content box, or a live strip beside it; below 1024px a docked column, no live strip,
 *              or a sheet that a tap on the strip does not open inside the viewport (spec v202 §8).
 *              Never allowed.
 *   profile-menu  at widths below 640 the profile menu, opened from sb-profile-menu .avatar, must sit
 *              inside the viewport and its Theme row show two segments at least 44px wide (spec v225).
 *              Never allowed.
 *   transition  (--mid-transition only) an in-app navigation that reached its route with no view
 *              transition to pause (spec v253 Tests).
 *   open       (--open detail,dialog) each OPEN_PROBES route opens a row detail or the gallery
 *              confirm and is judged for sideways scroll, 44px targets and, from 1024px, the live
 *              column's fold (spec v254 Tests). Never allowed.
 *   fullscreen: each OPEN_PROBES.fullscreen chart opens fullscreen on a fixture payload; its size,
 *              the Layers menu below 640 and browser Back are judged, and on the open plan the live
 *              pill's STALE and CLOSED states; on the overview the daily-R heatmap, its day panel (both
 *              ways out, its link and Back) and the equity fullscreen, on fixed analytics fixtures.
 * The dock check alone runs with sb-toast-host hidden (phone toasts cover the live strip it taps);
 * every other check, the frozen measure and its screenshot include any toasts.
 * The default run freezes animations at their end state (finite ones finished, infinite ones
 * cancelled) before measuring. --mid-transition enters every route in-app from transitionFrom(route),
 * pauses the ::view-transition-* animations at MID_TRANSITION_FRACTION of their end time, re-measures
 * overflow and offscreen only, writes <slug>@<width>[-navy]-mid.png viewport shots, never prunes, and
 * judges only allow-list entries for its three checks.
 * Under --mid-transition the run also holds three in-page motions per width, after the routes
 * (layout-audit-lib MID_MOTION_CASES, spec v256 Tests): a page enter (in-app navigation to
 * /insights/analytics, holding sb-enter-up), a tab slide (the Attribution tab on /insights/analytics,
 * holding sb-slide-from-right) and a row insert (Add row in the /ui gallery demo, holding sb-row-in).
 * Each named animation is swapped for a paused copy at MID_TRANSITION_FRACTION of its end time, so a
 * class that comes off meanwhile cannot end it; overflow and offscreen are re-measured, a viewport shot
 * <case>@<width>[-navy]-motion.png is written, and a case whose animation never started reports
 * `transition`.
 * A finding the allow-list names (with a reason and a date) passes; anything
 * else makes the exit code 1. Entries nothing matches any more print as STALE;
 * --prune removes them (only on a run at 390, 768 and 1440).
 *
 *   node frontend/scripts/layout-audit.mjs [--base http://localhost:1234] [--widths 390,768,1440]
 *        [--out DIR] [--allow FILE] [--settle MS] [--prune] [--theme desk|navy] [--mid-transition]
 *        [--open detail,dialog,fullscreen]
 *        [--session admin|viewer|anonymous]
 *
 * Sign in once with `node frontend/scripts/browse.mjs login --base <base>`
 * (headed; close that window first, the profile allows one browser). When
 * the profile has no session this script tries the .env ADMIN_USERNAME /
 * ADMIN_PASSWORD once -- loaded into this process only, never printed -- and
 * otherwise stops and says so.
 *
 * `--session viewer` (v275) signs in on its own profile as AUDIT_VIEWER_USERNAME / AUDIT_VIEWER_PASSWORD
 * (environment, else .env; never printed); `--session anonymous` runs on a fresh empty profile and stops
 * if it finds a session. Both visit only the ROUTES entries whose `sessions` name them (today /credit),
 * skip the rail, dock and profile-menu checks when logged out, report keys such as `/credit [viewer]`,
 * write to <tmp>/swingbot-layout-audit-<session>, and refuse --prune, --open and --mid-transition.
 *
 * `--theme navy` seeds `ui.theme` before every page load (default desk, Trading desk) and stops with exit 2 when
 * the page does not come up in that theme; Navy shots and the default out dir carry a `-navy` suffix.
 *
 * Writes <out>/audit.json and a full-page <slug>@<width>.png per visit
 * (default out: <tmp>/swingbot-layout-audit). Exit 0 clean, 1 unallowed
 * findings, 2 cannot run (no session, no data for a :placeholder, a bad
 * flag or an invalid allow-list).
 */
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import {
  DOCK_MIN_WIDTH, DOCK_SELECTORS, FULL_WIDTHS, MID_TRANSITION_FRACTION, MAX_BASELINE_OFFSET_PX, MAX_CENTER_OFFSET_PX, MIN_TAP_PX, MIN_TEXT_PX, PROFILE_MENU_MAX_WIDTH, PROFILE_MENU_SELECTORS, RAIL_MIN_WIDTH, THEME_KEY, TOUCH_MAX_WIDTH,
  OPEN_PROBES, OPEN_SELECTORS, TARGET_SELECTORS, TOASTS_OFF_CSS, openVerdict,
  PILL_CHIPS, chartFixture, compactVerdict, fullscreenVerdict, pillVerdict, quoteFixture,
  appPrefix, classify, countByCheck, dedupe, defaultOutName, freezeAction, midTransitionFindings, runChecks, transitionFrom, dockVerdict, formatFinding, hintVerdict, inScope, isVisuallyHidden, parseArgs, pickIds, probeHintTwice, profileMenuVerdict, railLabelVerdict,
  resolveRoute, slug, themeSuffix, validateAllow, vcenterGeometry,
  MID_MOTION_CASES, motionCaseShot, motionMidFindings, routePathOf,
  ANALYTICS_API, analyticsFixture, dayVerdict, heatVerdict,
  auditKey, clickOf, hasShell, needsIds, routeOf, routesFor, profileMenuRoute, sessionProblem, viewerCredentials, removeTempProfile, visitedKeys,
} from './layout-audit-lib.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const ENV_FILE = join(HERE, '..', '..', '.env');
/** v275: each session keeps its own cookies. The viewer has a profile of its
 *  own; a logged-out run starts from an empty one every time. */
const PROFILES = Object.freeze({
  admin: () => PROFILE,
  viewer: () => `${PROFILE}-viewer`,
  anonymous: () => mkdtempSync(join(tmpdir(), 'swingbot-audit-anonymous-')),
});
const DEFAULT_ALLOW = join(HERE, 'layout-audit.allow.json');

class CannotRun extends Error {}

/** Runs inside the page (page.evaluate): self-contained, no imports, no closures over module scope. */
function auditPage({ touch, minTap, minText, maxBaseline, maxCenter, hiddenSrc, geometrySrc }) {
  const isVisuallyHidden = new Function(`return ${hiddenSrc}`)();
  const geo = new Function(`return (${geometrySrc})()`)();
  const vw = document.documentElement.clientWidth;
  const findings = [];
  const INTERACTIVE = 'a[href], button, [role="button"], [role="tab"], input:not([type="hidden"]), select, textarea, summary, [tabindex="0"]';
  const canvas = document.createElement('canvas').getContext('2d');

  function name(el) {
    const tag = el.tagName.toLowerCase();
    const classes = [...el.classList].filter((c) => !/^(ng-|cdk-|is-|active$|selected$)/.test(c)).slice(0, 2);
    const self = tag + classes.map((c) => `.${c}`).join('');
    if (tag.includes('-')) return self;
    for (let p = el.parentElement; p; p = p.parentElement) {
      if (p.tagName.includes('-')) return `${p.tagName.toLowerCase()} > ${self}`;
    }
    return self;
  }
  const label = (el) => (el.innerText || el.textContent || el.getAttribute('aria-label') || '')
    .trim().replace(/\s+/g, ' ').slice(0, 50);
  const add = (check, el, detail) => findings.push({ check, selector: name(el), text: label(el), detail });
  /** The element or an ancestor is visually hidden (an sr-only class, or the collapsed rail's inline pattern). */
  function srOnly(el) {
    for (let p = el; p && p !== document.body; p = p.parentElement) {
      if (isVisuallyHidden(getComputedStyle(p), p.getBoundingClientRect())) return true;
    }
    return false;
  }
  const ownText = (el) => [...el.childNodes].some((n) => n.nodeType === Node.TEXT_NODE && n.textContent.trim());

  function visible(el) {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0 || r.right <= 0) return false; // r.right <= 0: the closed off-canvas menu
    const cs = getComputedStyle(el);
    return cs.visibility !== 'hidden' && cs.display !== 'none' && !el.closest('[inert], [aria-hidden="true"]');
  }

  /** The nearest ancestor that scrolls or clips sideways, below <main>. */
  function container(el) {
    for (let p = el.parentElement; p && p !== document.body && p.tagName !== 'MAIN'; p = p.parentElement) {
      // A declared marquee (the shell tape): its content slides past a faded edge by design.
      if (p.hasAttribute('data-marquee')) return { kind: 'marquee', box: p };
      const overflowX = getComputedStyle(p).overflowX;
      if (overflowX === 'auto' || overflowX === 'scroll') return { kind: 'scroll', box: p };
      if (overflowX === 'hidden' || overflowX === 'clip') return { kind: 'clip', box: p };
    }
    return null;
  }

  function textPx(el) {
    const px = parseFloat(getComputedStyle(el).fontSize);
    const ctm = el instanceof SVGGraphicsElement ? el.getScreenCTM() : null;
    return ctm ? px * Math.hypot(ctm.a, ctm.b) : px;
  }

  function clipDetail(el, r, box) {
    const cs = getComputedStyle(el);
    const clipsSelf = /hidden|clip/.test(cs.overflowX) || cs.textOverflow === 'ellipsis';
    if (clipsSelf && el.scrollWidth > el.clientWidth + 1) return `needs ${el.scrollWidth}px, has ${el.clientWidth}px`;
    const edge = box?.kind === 'clip' ? box.box.getBoundingClientRect().right : Infinity;
    return r.right > edge + 1 ? `cut by ${name(box.box)} at ${Math.round(edge)}px` : null;
  }

  function checkText(el) {
    const r = el.getBoundingClientRect();
    const box = container(el);
    if (!box && r.right > vw + 1) add('offscreen', el, `right edge at ${Math.round(r.right)}px of ${vw}px`);
    const clipped = clipDetail(el, r, box);
    if (clipped) add('clipped', el, clipped);
    const px = textPx(el);
    if (px < minText - 0.05) add('text', el, `${px.toFixed(1)}px`);
  }

  /** The tappable box: a checkbox's label, and .sb-hit's centred ::after. */
  function hitBox(el) {
    const target = el.matches('input[type="checkbox"], input[type="radio"]') ? (el.closest('label') ?? el) : el;
    const r = target.getBoundingClientRect();
    const after = getComputedStyle(target, '::after');
    const drawn = after.content !== 'none' && after.position === 'absolute';
    const hitMin = target.classList.contains('sb-hit')
      ? parseFloat(getComputedStyle(target).getPropertyValue('--hit-min')) || 0 : 0;
    const w = Math.max(r.width, drawn ? parseFloat(after.width) || 0 : 0, hitMin);
    const h = Math.max(r.height, drawn ? parseFloat(after.height) || 0 : 0, hitMin);
    return { w, h };
  }

  function checkTap(el) {
    const { w, h } = hitBox(el);
    if (w < minTap - 0.5 || h < minTap - 0.5) add('tap', el, `${Math.round(w)}x${Math.round(h)}px`);
  }

  /** First visible text of a row child, with its baseline from the font's own metrics. */
  function baselineOf(child) {
    const accept = (n) => (n.textContent.trim() && !srOnly(n.parentElement) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP);
    const node = document.createTreeWalker(child, NodeFilter.SHOW_TEXT, { acceptNode: accept }).nextNode();
    if (!node) return null;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rect = range.getClientRects()[0];
    if (!rect || rect.height === 0) return null;
    const cs = getComputedStyle(node.parentElement);
    canvas.font = cs.font || `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    const ascent = canvas.measureText(node.textContent.trim()).fontBoundingBoxAscent;
    return { top: rect.top, bottom: rect.bottom, base: rect.top + ascent, text: node.textContent.trim().slice(0, 25), px: parseFloat(cs.fontSize) };
  }

  const isRow = (cs) => (/flex/.test(cs.display) ? cs.flexDirection.startsWith('row') : /grid/.test(cs.display));

  function checkBaselines(el) {
    // Landmark columns (main, aside, nav) are regions side by side, not text on one line (v203's dock).
    const marks = [...el.children]
      .filter((k) => !/^(MAIN|ASIDE|NAV)$/.test(k.tagName) && visible(k) && getComputedStyle(k).position !== 'absolute')
      .map(baselineOf).filter(Boolean);
    for (let i = 0; i < marks.length; i += 1) {
      for (let j = i + 1; j < marks.length; j += 1) {
        const [a, b] = [marks[i], marks[j]];
        const overlap = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (overlap < 0.5 * Math.min(a.bottom - a.top, b.bottom - b.top)) continue; // not the same visual line
        const offset = Math.abs(a.base - b.base);
        if (offset > maxBaseline) add('baseline', el, `"${a.text}" (${a.px}px) vs "${b.text}" (${b.px}px): ${offset.toFixed(1)}px`);
      }
    }
  }

  /** Vertical extent of what a box shows: its text lines plus icons and form marks, never its padding. */
  function inkBox(root, skip) {
    let top = Infinity;
    let bottom = -Infinity;
    const take = (r) => {
      if (r.height > 0) [top, bottom] = [Math.min(top, r.top), Math.max(bottom, r.bottom)];
    };
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (!n.textContent.trim() || skip?.contains(n) || !visible(n.parentElement) || srOnly(n.parentElement)) continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      [...range.getClientRects()].forEach(take);
    }
    root.querySelectorAll('svg, img, input[type="checkbox"], input[type="radio"]').forEach((m) => {
      if (!m.parentElement?.closest('svg') && visible(m) && !skip?.contains(m)) take(m.getBoundingClientRect());
    });
    return top === Infinity ? null : { top, bottom };
  }

  /** A table cell's content sits in the middle of its row (the cell's box minus its padding). */
  function checkCell(td) {
    const ink = inkBox(td);
    if (!ink) return;
    const cs = getComputedStyle(td);
    const box = geo.contentBox(td.getBoundingClientRect(), {
      padTop: parseFloat(cs.paddingTop), padBottom: parseFloat(cs.paddingBottom),
      borderTop: parseFloat(cs.borderTopWidth), borderBottom: parseFloat(cs.borderBottomWidth),
    });
    const offset = geo.centreOffset(ink, box);
    if (Math.abs(offset) > maxCenter) add('vcenter', td, `cell content ${offset > 0 ? 'low' : 'high'} by ${Math.abs(offset).toFixed(1)}px`);
  }

  /** Text on the icon's own line, beside it: the nearest ancestor (3 up) that holds any. */
  function textBeside(icon) {
    const ir = icon.getBoundingClientRect();
    for (let p = icon.parentElement, depth = 0; p && depth < 3; p = p.parentElement, depth += 1) {
      const rects = [];
      const walker = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        if (!n.textContent.trim() || icon.contains(n) || !visible(n.parentElement) || srOnly(n.parentElement)) continue;
        const range = document.createRange();
        range.selectNodeContents(n);
        rects.push(...range.getClientRects());
      }
      const beside = geo.nearestBeside(ir, rects);
      if (beside) return beside;
    }
    return null;
  }

  /** An icon (or checkbox/radio mark) and the text beside it share a centre line. */
  function checkIcon(icon) {
    const ir = icon.getBoundingClientRect();
    if (ir.width > 32 || ir.height > 32 || icon.querySelector?.('text')) return; // a chart, not an icon
    const t = textBeside(icon);
    if (!t) return;
    const offset = geo.centreOffset(ir, t);
    if (Math.abs(offset) > maxCenter) add('vcenter', icon, `icon ${offset > 0 ? 'low' : 'high'} by ${Math.abs(offset).toFixed(1)}px against its text`);
  }

  const doc = document.documentElement;
  const main = document.querySelector('main');
  const overflowPx = Math.max(doc.scrollWidth - doc.clientWidth, document.body.scrollWidth - document.body.clientWidth,
    main ? main.scrollWidth - main.clientWidth : 0);
  if (overflowPx > 0) findings.push({ check: 'overflow', selector: 'document', text: '', detail: `${overflowPx}px wider than the viewport` });

  for (const el of document.querySelectorAll('body *')) {
    if (!visible(el)) continue;
    if (ownText(el) && !srOnly(el)) checkText(el);
    if (touch && el.matches(INTERACTIVE)) checkTap(el);
    if (!(el instanceof SVGElement) && isRow(getComputedStyle(el))) checkBaselines(el);
    if (el.matches('tr > td, tr > th') && el.parentElement.children.length > 1) checkCell(el);
    if (el.matches('svg, img, input[type="checkbox"], input[type="radio"]') && !el.parentElement.closest('svg')) checkIcon(el);
  }
  return findings;
}

/** How long an opened hint gets to show and be placed (one frame plus the reposition) before it is measured. */
const HINT_SETTLE_MS = 150;

/** Runs inside the page (page.evaluate): the opened popover's geometry for hintVerdict. Self-contained. */
function measureHint(id) {
  const root = document.documentElement;
  const viewport = { width: root.clientWidth, height: root.clientHeight };
  const pop = id ? document.getElementById(id) : null;
  if (!pop) return { rect: { left: 0, top: 0, width: 0, height: 0 }, viewport, hits: { center: false, corner: false } };
  const r = pop.getBoundingClientRect();
  const on = (x, y) => {
    const hit = document.elementFromPoint(x, y);
    return Boolean(hit && pop.contains(hit));
  };
  return {
    rect: { left: r.left, top: r.top, width: r.width, height: r.height },
    viewport,
    hits: { center: on(r.left + r.width / 2, r.top + r.height / 2), corner: on(r.left + 8, r.top + 8) },
  };
}

const hintFinding = (label, reason, rect) => ({
  check: 'hint',
  selector: `sb-hint > button[aria-label="${label}"]`,
  text: label,
  detail: `"${label}" popover ${reason} at ${Math.round(rect.left)},${Math.round(rect.top)} `
    + `${Math.round(rect.width)}x${Math.round(rect.height)}`,
});

/** Escape closes a hint however it opened (hover, focus or a tap's pin); the mouse then leaves it. */
async function closeHint(page, trigger, touch) {
  await trigger.press('Escape', { timeout: 2000 }).catch(() => undefined);
  if (!touch) await page.mouse.move(0, 0);
}

/**
 * The hint check (spec v194 A2): open every visible sb-hint the way the device would -- hover at
 * desktop widths, tap at or below TOUCH_MAX_WIDTH -- and judge its popover with hintVerdict.
 * Playwright-side, not in auditPage, because hover and tap must be real input events. A trigger
 * Playwright cannot hover or tap (detached by a re-render, or covered) is logged, not reported:
 * the tap check owns hit areas.
 */
async function auditHints(page, width) {
  const touch = width <= TOUCH_MAX_WIDTH;
  const triggers = page.locator('sb-hint > button.trigger');
  const findings = [];
  for (let i = 0, n = await triggers.count(); i < n; i += 1) {
    const trigger = triggers.nth(i);
    if (!(await trigger.isVisible())) continue;
    const label = (await trigger.getAttribute('aria-label', { timeout: 2000 }).catch(() => null)) ?? '';
    const geometry = await probeHintTwice({
      open: () => (touch ? trigger.tap({ timeout: 2000 }) : trigger.hover({ timeout: 2000 })),
      measure: async () => {
        await page.waitForTimeout(HINT_SETTLE_MS);
        const geometry = await page.evaluate(measureHint, await trigger.getAttribute('aria-describedby', { timeout: 2000 }));
        // A still-loading tab can swap its KPI strip out mid-check: the popover then measures
        // 0x0 because its trigger is gone, not because it failed to open. Skip that trigger.
        if (await trigger.getAttribute('aria-label', { timeout: 500 }).catch(() => null) !== label) {
          throw new Error('trigger replaced by a re-render');
        }
        return geometry;
      },
      close: () => closeHint(page, trigger, touch),
      onSkip: (step, reason) => console.error(`  hint "${label}" @${width}: cannot ${step} (${reason})`),
    }, (measured) => hintVerdict(measured.rect, measured.viewport, measured.hits).reason === 'zero-size');
    if (!geometry) continue;
    const verdict = hintVerdict(geometry.rect, geometry.viewport, geometry.hits);
    if (!verdict.ok) findings.push(hintFinding(label, verdict.reason, geometry.rect));
  }
  return findings;
}


/** Runs inside the page (locator.evaluate): a rail link's accessible name (aria-labelledby,
 *  aria-label, then text), its href, and the text of the first role="tooltip" its
 *  aria-describedby names (null when none). Self-contained. The tooltip is read closed:
 *  its text is in the DOM whether or not the popover shows. */
function railEntry(link) {
  const ids = (attr) => (link.getAttribute(attr) ?? '').split(/\s+/).filter(Boolean);
  const labelledBy = ids('aria-labelledby')
    .map((id) => document.getElementById(id)?.textContent ?? '').join(' ').trim();
  const name = labelledBy || (link.getAttribute('aria-label') ?? '').trim() || (link.textContent ?? '').trim();
  const tooltip = ids('aria-describedby').map((id) => document.getElementById(id))
    .find((el) => el?.getAttribute('role') === 'tooltip');
  return { name, href: link.getAttribute('href') ?? '', tooltip: tooltip ? (tooltip.textContent ?? '') : null };
}

const railFinding = (entry, reason, extra) => ({
  check: 'rail-label',
  selector: entry.href ? `nav.rail a.rail-link[href="${entry.href}"]` : 'nav.rail a.rail-link',
  text: entry.name,
  detail: `rail entry ${entry.href || '(none)'}: ${reason}${extra ? ` (${extra})` : ''}`,
});

/**
 * The rail-label check (v247 Decision 12): every icon-rail entry needs an accessible name and a
 * describing role="tooltip" (its sb-hint) that reads that name. Skipped below RAIL_MIN_WIDTH (the
 * phone's tab bar navigates). Nothing is hovered: the tooltip text is read from the DOM, and
 * whether it fits on screen when open is V247-16's browser check.
 */
async function auditRailLabels(page, width) {
  if (width < RAIL_MIN_WIDTH) return [];
  const links = page.locator('nav.rail a.rail-link');
  const count = await links.count();
  if (count === 0) return [railFinding({ href: '', name: '' }, 'no rail entries found', `width ${width}`)];
  const findings = [];
  for (let i = 0; i < count; i += 1) {
    const entry = await links.nth(i).evaluate(railEntry);
    const verdict = railLabelVerdict(entry);
    if (!verdict.ok) findings.push(railFinding(entry, verdict.reason, entry.tooltip?.trim() || ''));
  }
  return findings;
}

/** How long the opened live sheet gets for its entrance before it is measured. */
const SHEET_SETTLE_MS = 400;

/** Runs inside the page (page.evaluate): the dock check's DOM facts. Self-contained. */
function measureDock() {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const workspace = document.querySelector('main.workspace');
  const outer = rect(workspace);
  const s = workspace ? getComputedStyle(workspace) : null;
  const content = outer && s ? {
    ...outer,
    left: outer.left + parseFloat(s.borderLeftWidth) + parseFloat(s.paddingLeft),
    right: outer.right - parseFloat(s.borderRightWidth) - parseFloat(s.paddingRight),
  } : null;
  const root = document.documentElement;
  return {
    column: rect(document.querySelector('aside.live-column')),
    workspace: content,
    strip: Boolean(rect(document.querySelector('sb-live-strip button.live-strip'))),
    detailOpen: Boolean(document.querySelector('sb-split-host.split.open')),
    folded: Boolean(document.querySelector('aside.live-column.folded')),
    viewport: { width: root.clientWidth, height: root.clientHeight },
  };
}

/** Runs inside the page: the open live sheet's dialog rect, or null. Self-contained. */
function measureSheet() {
  const r = document.querySelector('sb-live-sheet [role=dialog]')?.getBoundingClientRect();
  return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
}

/** Tap the live strip, measure the sheet it opens, then close it with Escape. */
async function openSheet(page, width) {
  try {
    await page.locator('sb-live-strip button.live-strip').tap({ timeout: 2000 });
  } catch (error) {
    console.error(`  live strip @${width}: cannot tap (${String(error).split('\n')[0]})`);
    return null;
  }
  // 5 s, not 2: on a slow replica a still-rendering tab delayed a sheet that opens in ~100 ms
  // once settled, and the run reported sheet-not-opened on a different tab each time.
  await page.locator('sb-live-sheet [role=dialog]').waitFor({ state: 'visible', timeout: 5000 }).catch(() => null);
  await page.waitForTimeout(SHEET_SETTLE_MS);
  const sheet = await page.evaluate(measureSheet);
  await page.keyboard.press('Escape');
  await page.waitForTimeout(SHEET_SETTLE_MS);
  return sheet;
}

/**
 * The dock check (spec v202 §8 "Layout"): from DOCK_MIN_WIDTH the docked column sits beside the
 * workspace, never over its content; below it the live strip opens the dock as a sheet inside the
 * viewport. Judged by dockVerdict on measured facts.
 */
async function auditDock(page, width) {
  // The strip mounts once the viewport signal settles; give a slow route a moment before judging.
  if (width < DOCK_MIN_WIDTH) await page.locator('sb-live-strip button.live-strip').waitFor({ timeout: 2000 }).catch(() => null);
  const facts = { ...(await page.evaluate(measureDock)), width, sheet: null };
  if (width < DOCK_MIN_WIDTH && facts.strip) facts.sheet = await openSheet(page, width);
  const verdict = dockVerdict(facts);
  if (verdict.ok) return [];
  return [{ check: 'dock', selector: DOCK_SELECTORS[verdict.reason], text: '', detail: `live dock ${verdict.reason} at ${width}px` }];
}

/** How long an opened detail or dialog gets for its entrance, and for its exit. */
const OPEN_SETTLE_MS = 800;

/** Runs inside the page (self-contained): opened, sideways scroll, visible named targets. */
function measureOpen({ shown, targets }) {
  const root = document.documentElement;
  const sizes = [];
  for (const { name, selector } of targets) {
    for (const el of document.querySelectorAll(selector)) {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) sizes.push({ name, selector, width: r.width, height: r.height });
    }
  }
  return { opened: Boolean(document.querySelector(shown)), overflowPx: Math.max(0, root.scrollWidth - root.clientWidth), sizes };
}

async function clickFirst(page, selectors, touch) {
  for (const selector of selectors) {
    const target = page.locator(selector).first();
    if (!(await target.isVisible().catch(() => false))) continue;
    await (touch ? target.tap({ timeout: 2000 }) : target.click({ timeout: 2000 }));
    return true;
  }
  return false;
}

const openFinding = (kind, width) => ({ reason, selector }) =>
  ({ check: 'open', selector, text: kind, detail: `${kind} ${reason} at ${width}px` });

/** The fold, judged only where the column docks: below it nothing taps the live strip here. */
async function openDockFindings(page, width) {
  if (width < DOCK_MIN_WIDTH) return [];
  const verdict = dockVerdict({ ...(await page.evaluate(measureDock)), width, sheet: null });
  if (verdict.ok) return [];
  return [{ check: 'dock', selector: DOCK_SELECTORS[verdict.reason], text: '', detail: `live dock ${verdict.reason} at ${width}px` }];
}

/** The compact chart is judged on a fixture payload like the fullscreen ones: a cold market-data fetch
 *  takes longer than the probe waits, and the verdict is about layout, not about the feed (V255-15c). */
async function probeOpen(page, kind, probe, width, opts) {
  if (probe.compact) await stubChart(page, null);
  try {
    return await openAndJudge(page, kind, probe, width, opts);
  } finally {
    if (probe.compact) await page.unroute(CHART_API);
  }
}

/** Open, settle, judge (openVerdict, the dock's fold), shoot, Escape. */
async function openAndJudge(page, kind, probe, width, opts) {
  const finding = openFinding(kind, width);
  if (!(await clickFirst(page, probe.open, width <= TOUCH_MAX_WIDTH))) {
    console.error(`  open ${kind} ${probe.route} @${width}: nothing to open`);
    return probe.required ? [finding({ reason: 'not-opened', selector: probe.open.join(', ') })] : [];
  }
  await page.waitForTimeout(OPEN_SETTLE_MS);
  const facts = await page.evaluate(measureOpen, { shown: OPEN_SELECTORS[kind], targets: TARGET_SELECTORS });
  const docks = await openDockFindings(page, width);
  const compact = probe.compact ? await compactFindings(page, kind, width) : [];
  await page.screenshot({ path: join(opts.out, `${slug(probe.route)}@${width}-open-${kind}${themeSuffix(opts.theme)}.png`) });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(OPEN_SETTLE_MS);
  return [...openVerdict({ ...facts, kind, width }).map(finding), ...compact, ...docks];
}

const CHART_WAIT_MS = 10_000;
const CHART_API = /\/api\/v1\/market\/chart\//;
const UPDATES_API = /\/api\/v1\/market\/updates/;

/** Runs inside the page: the compact chart in the open detail. Self-contained. */
function measureCompact(paneSelector) {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const host = [...document.querySelectorAll('sb-plan-chart.detail-chart')].find((el) => rect(el)) ?? null;
  const pane = host?.closest(paneSelector) ?? document.querySelector(paneSelector) ?? document.documentElement;
  return { host: rect(host), pane: rect(pane), toolbars: host?.querySelectorAll('sb-chart-toolbar').length ?? 0, drawer: document.querySelector('sb-trade-drawer') !== null };
}

async function compactFindings(page, kind, width) {
  if (await page.locator('sb-trade-drawer').count()) {
    await page.locator('sb-plan-chart.detail-chart').first().waitFor({ state: 'visible', timeout: 5000 }).catch(() => null);
  }
  const facts = await page.evaluate(measureCompact, OPEN_SELECTORS[kind]);
  return compactVerdict(facts).map(openFinding(kind, width));
}

/** The chart a fullscreen probe looks for, on the page and inside the dialog. */
const chartSelector = (probe) => probe.chart ?? 'sb-trade-chart';

/** Runs inside the page: the open fullscreen's geometry; `chart` is the box around every chart in it. Self-contained. */
function measureFullscreen({ shown, chart }) {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const around = (a, b) => ({
    left: Math.min(a.left, b.left), right: Math.max(a.right, b.right), top: Math.min(a.top, b.top), bottom: Math.max(a.bottom, b.bottom),
  });
  const dialog = document.querySelector(shown);
  const boxes = dialog ? [dialog, ...dialog.querySelectorAll('.body, sb-chart-toolbar, .fs-pair')] : [];
  const charts = dialog ? [...dialog.querySelectorAll(chart)].map(rect).filter(Boolean) : [];
  return {
    dialog: rect(dialog),
    chart: charts.length ? charts.reduce(around) : null,
    chartCount: charts.length,
    innerOverflowPx: Math.max(0, ...boxes.map((el) => el.scrollWidth - el.clientWidth)),
    viewport: { width: document.documentElement.clientWidth, height: document.documentElement.clientHeight },
  };
}

/** Runs inside the page: marks the page's first chart and its canvas so a rebuild shows, and reads the scroll. */
function markPage(chartSel) {
  const chart = document.querySelector(chartSel);
  chart?.setAttribute('data-audit', 'page');
  chart?.querySelector('canvas')?.setAttribute('data-audit', 'page');
  const scroll = [...document.querySelectorAll('*')].reduce((sum, el) => sum + (el.closest('dialog') ? 0 : el.scrollTop), 0);
  return { url: location.href, scroll };
}

/** Runs inside the page after Back. Self-contained. */
function measureBack({ before, shown, chart }) {
  const scroll = [...document.querySelectorAll('*')].reduce((sum, el) => sum + (el.closest('dialog') ? 0 : el.scrollTop), 0);
  return {
    closed: document.querySelector(shown) === null,
    sameUrl: location.href === before.url,
    kept: [...document.querySelectorAll(chart)].some((el) => el.matches('[data-audit]') && el.querySelector('canvas[data-audit]')),
    scrolled: scroll - before.scroll,
  };
}

const openFactsOf = (page, kind) => page.evaluate(measureOpen, { shown: OPEN_SELECTORS[kind], targets: TARGET_SELECTORS });

const shot = (page, probe, width, name, opts) =>
  page.screenshot({ path: join(opts.out, `${slug(probe.route)}@${width}-${name}${themeSuffix(opts.theme)}.png`), animations: 'disabled' });

/** Phone only: open one toolbar's Layers menu, measure it and the targets it shows, close it by its button. */
async function probeLayers(page, toolbar, keep) {
  const button = toolbar.locator('button[aria-haspopup=menu]');
  await button.tap({ timeout: 2000 }).catch(() => null);
  const menu = toolbar.locator('[role=menu]');
  await menu.waitFor({ state: 'visible', timeout: 2000 }).catch(() => null);
  const b = await menu.boundingBox({ timeout: 500 }).catch(() => null);
  const facts = await openFactsOf(page, 'fullscreen');
  await keep();
  if (b) await button.tap({ timeout: 2000 }).catch(() => null);
  return { rect: b && { left: b.x, top: b.y, right: b.x + b.width, bottom: b.y + b.height }, facts };
}

/** The trade or plan a probe's route shows; null for a ticker. */
async function rowFor(page, probe, opts) {
  const key = /:(id|plan)\b/.exec(probe.route)?.[1];
  return key ? getJson(page, `${opts.base}/api/v1/trades/${encodeURIComponent(opts.ids[key])}`) : null;
}

/** Answer every `GET /market/chart/:ticker` with a fixture payload around `row`'s levels (null: none). */
function stubChart(page, row) {
  return page.route(CHART_API, (route) => {
    const ticker = decodeURIComponent(new URL(route.request().url()).pathname.split('/').pop());
    return route.fulfill({ json: chartFixture(ticker, row, Date.now()) });
  });
}

/** A probe's answers, so nothing it measures waits for a tick, local bars or the replica's book. */
async function routeFixtures(page, probe, row) {
  if (probe.analytics) {
    await page.route(ANALYTICS_API, (route) =>
      route.fulfill({ json: analyticsFixture(ANALYTICS_API.exec(route.request().url())[1]) }));
    return;
  }
  await stubChart(page, row);
}

async function unrouteFixtures(page) {
  await page.unroute(CHART_API);
  await page.unroute(ANALYTICS_API);
}

async function gotoWithChart(page, probe, row, opts) {
  await routeFixtures(page, probe, row);
  await page.goto(`${opts.base}${resolveRoute(probe.route, opts.ids)}`, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 }).catch(() => console.error(`  still loading: ${probe.route}`));
  const canvas = probe.chart || probe.day ? 'sb-time-series canvas' : 'sb-trade-chart .plot canvas';
  await page.locator(canvas).first().waitFor({ timeout: CHART_WAIT_MS }).catch(() => null);
  await page.waitForTimeout(OPEN_SETTLE_MS);
}

/** Fullscreen on a page already at its chart: Layers, open, measure, Layers again, browser Back. */
async function fullscreenFindings(page, probe, width, opts) {
  const finding = openFinding('fullscreen', width);
  const phone = width < RAIL_MIN_WIDTH;
  const chart = chartSelector(probe);
  const layered = phone && probe.layers !== false;
  const pageBar = page.locator('sb-chart-toolbar').first();
  const keep = (name) => () => shot(page, probe, width, name, opts);
  await pageBar.scrollIntoViewIfNeeded({ timeout: 2000 }).catch(() => null);
  const layers = layered ? [await probeLayers(page, pageBar, keep('layers-page'))] : [];
  const before = await page.evaluate(markPage, chart);
  await clickFirst(page, probe.open, width <= TOUCH_MAX_WIDTH);
  await page.waitForTimeout(OPEN_SETTLE_MS);
  const facts = await openFactsOf(page, 'fullscreen');
  const geometry = await page.evaluate(measureFullscreen, { shown: OPEN_SELECTORS.fullscreen, chart });
  await keep('open-fullscreen')();
  if (!facts.opened) return fullscreenVerdict({ ...facts, kind: 'fullscreen', width }).map(finding);
  if (layered) layers.push(await probeLayers(page, page.locator(`${OPEN_SELECTORS.fullscreen} sb-chart-toolbar`), keep('layers-fullscreen')));
  await page.goBack({ waitUntil: 'commit', timeout: 5000 }).catch(() => null);
  await page.waitForTimeout(OPEN_SETTLE_MS);
  const back = await page.evaluate(measureBack, { before, shown: OPEN_SELECTORS.fullscreen, chart });
  return fullscreenVerdict({
    ...facts, ...geometry, back, chartSelector: chart, charts: probe.charts ?? 1, layers: probe.layers, kind: 'fullscreen', width, menus: layers.map((l) => l.rect),
    sizes: [...facts.sizes, ...layers.flatMap((l) => l.facts.sizes)],
    overflowPx: Math.max(facts.overflowPx, ...layers.map((l) => l.facts.overflowPx)),
  }).map(finding);
}

/** Runs inside the page: the pill, the axis column (last cell of the chart's first row), the strip. */
function measurePill() {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const plot = document.querySelector('sb-trade-chart .plot');
  const pill = plot?.querySelector(':scope > sb-live-pill') ?? null;
  return {
    pill: rect(pill), chip: pill?.querySelector('.chip')?.textContent.trim() ?? null, chipBox: rect(pill?.querySelector('.chip')),
    plot: rect(plot), axis: rect(plot?.querySelector('table tr:first-child > td:last-child')),
    strip: document.querySelector('sb-trade-chart sb-chart-info-strip .plan')?.textContent ?? null,
    pointerEvents: pill ? getComputedStyle(pill).pointerEvents : null,
  };
}

/** One pill state: a quote on the entry answered by the route, never a live tick. */
async function pillFindings(page, probe, row, state, width, opts) {
  await page.route(UPDATES_API, (route) => route.fulfill({ json: quoteFixture(row.ticker, row.entry, state, Date.now()) }));
  try {
    await gotoWithChart(page, probe, row, opts);
    await page.locator('.plot > sb-live-pill').first().waitFor({ timeout: CHART_WAIT_MS }).catch(() => null);
    await page.locator('sb-trade-chart .plot').first().scrollIntoViewIfNeeded({ timeout: 2000 }).catch(() => null);
    await page.waitForTimeout(OPEN_SETTLE_MS);
    const facts = await page.evaluate(measurePill);
    await shot(page, probe, width, `pill-${state}`, opts);
    return pillVerdict({ ...facts, state, width }).map(openFinding(`pill ${state}`, width));
  } finally {
    await page.unroute(UPDATES_API);
    await page.unroute(CHART_API);
  }
}

async function probeFullscreen(page, probe, width, opts) {
  const row = await rowFor(page, probe, opts);
  const findings = [];
  try {
    await gotoWithChart(page, probe, row, opts);
    findings.push(...(await fullscreenFindings(page, probe, width, opts)));
  } finally {
    await unrouteFixtures(page);
  }
  for (const state of probe.pill ? Object.keys(PILL_CHIPS) : []) {
    findings.push(...(await pillFindings(page, probe, row, state, width, opts)));
  }
  return findings;
}

const DAY_STOP = '.daily-panel button.day[tabindex="0"]';

/** Runs inside the page: the closed heatmap, for heatVerdict. Self-contained. */
function measureHeat() {
  const rect = (el) => {
    const r = el?.getBoundingClientRect();
    return r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null;
  };
  const days = [...document.querySelectorAll('.daily-panel button.day')];
  const weeks = document.querySelector('.daily-panel .weeks');
  const scroll = document.querySelector('.daily-panel .scroll');
  const cells = [...document.querySelectorAll('.daily-panel .weeks :is(.day, .empty-day)')];
  const top = cells[0]?.getBoundingClientRect().top;
  const root = document.documentElement;
  const main = document.querySelector('main');
  return {
    days: days.length,
    phone: Boolean(weeks?.classList.contains('phone')),
    cells: days.map((d) => ({ width: d.getBoundingClientRect().width, height: d.getBoundingClientRect().height })),
    stops: days.filter((d) => d.tabIndex === 0).length,
    newestFirst: days.length > 0 && days[0].dataset.date > days[days.length - 1].dataset.date,
    perRow: cells.filter((c) => Math.abs(c.getBoundingClientRect().top - top) < 1).length,
    grid: rect(weeks),
    panel: rect(document.querySelector('.daily-panel')),
    scroll: scroll && {
      left: scroll.scrollLeft, width: scroll.scrollWidth, client: scroll.clientWidth,
      right: scroll.getBoundingClientRect().right, overflowX: getComputedStyle(scroll).overflowX,
    },
    overflowPx: Math.max(0, root.scrollWidth - root.clientWidth, document.body.scrollWidth - document.body.clientWidth,
      main ? main.scrollWidth - main.clientWidth : 0),
  };
}

/** Runs inside the page: the open day panel, for dayVerdict. Self-contained. */
function measureDay() {
  const dialog = document.querySelector('sb-daily-r-day-panel dialog[open]');
  const r = dialog?.getBoundingClientRect();
  const link = dialog?.querySelector('a.show');
  const l = link?.getBoundingClientRect();
  const query = link ? Object.fromEntries(new URL(link.href).searchParams) : null;
  const viewport = { width: document.documentElement.clientWidth, height: document.documentElement.clientHeight };
  const boxes = dialog ? [dialog, ...dialog.querySelectorAll('.body, ul.trades, li')] : [];
  return {
    dialog: r ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null,
    rows: dialog?.querySelectorAll('ul.trades > li').length ?? 0,
    sentence: Boolean(dialog?.querySelector('.note')?.textContent.includes('Trades list shows every close that day')),
    innerOverflowPx: Math.max(0, ...boxes.map((el) => el.scrollWidth - el.clientWidth)),
    past: dialog ? [...dialog.querySelectorAll('span, p, a, h2')].filter((el) => el.getBoundingClientRect().right > r.right + 1).length : 0,
    link: query,
    linkInView: Boolean(l && l.height > 0 && l.top >= r.top - 1 && l.bottom <= viewport.height + 1),
    viewport,
  };
}

/** Runs inside the page after a close: whether it closed and which day has the focus. */
function measureDayClosed() {
  return {
    closed: document.querySelector('sb-daily-r-day-panel dialog[open]') === null,
    focused: document.activeElement?.closest('button.day')?.dataset.date ?? null,
  };
}

/** Press `selector` the way the device does, then let the drawer settle. */
async function press(page, selector, touch) {
  await clickFirst(page, [selector], touch).catch((error) =>
    console.error(`  day panel: cannot press ${selector} (${String(error).split('\n')[0]})`));
  await page.waitForTimeout(OPEN_SETTLE_MS);
}

/** Follow "Show these trades": the list's own request, the page it lands on, the way back. */
async function followDayLink(page, probe, width, opts) {
  const before = page.url();
  const isList = (request) => {
    const url = new URL(request.url());
    return url.pathname === '/api/v1/trades' && url.searchParams.has('closed_from');
  };
  const asked = page.waitForRequest(isList, { timeout: CHART_WAIT_MS }).catch(() => null);
  await press(page, 'sb-daily-r-day-panel a.show', width <= TOUCH_MAX_WIDTH);
  const request = await asked;
  await page.locator('.close-window').first().waitFor({ timeout: 5000 }).catch(() => null);
  const landed = {
    path: new URL(page.url()).pathname,
    requested: request && Object.fromEntries(new URL(request.url()).searchParams),
    note: await page.locator('.close-window span').first().textContent({ timeout: 500 }).catch(() => null),
  };
  await shot(page, probe, width, 'day-list', opts);
  await page.goBack({ waitUntil: 'commit', timeout: 5000 }).catch(() => null);
  await page.locator(DAY_STOP).first().waitFor({ timeout: CHART_WAIT_MS }).catch(() => null);
  const back = await page.evaluate(() => ({
    days: document.querySelectorAll('.daily-panel button.day').length,
    open: document.querySelector('sb-daily-r-day-panel dialog[open]') !== null,
  }));
  return { landed, back: { ...back, sameUrl: page.url() === before } };
}

/** The heatmap at rest, then probeOpen on its latest day (it ends with Escape), then the day's own checks. */
async function dayFindings(page, kind, probe, width, opts) {
  const finding = openFinding('day', width);
  const touch = width <= TOUCH_MAX_WIDTH;
  await page.locator('.daily-panel').first().scrollIntoViewIfNeeded({ timeout: 2000 }).catch(() => null);
  const heat = heatVerdict({ ...(await page.evaluate(measureHeat)), width }).map(openFinding('heatmap', width));
  await shot(page, probe, width, 'heatmap', opts);
  const open = await probeOpen(page, kind, probe, width, opts);
  const escape = await page.evaluate(measureDayClosed);
  await press(page, DAY_STOP, touch);
  const facts = await page.evaluate(measureDay);
  if (!facts.dialog) return [...heat, ...open, ...dayVerdict(facts).map(finding)];
  await press(page, 'sb-daily-r-day-panel button.close', touch);
  const button = await page.evaluate(measureDayClosed);
  const last = analyticsFixture('daily-r').days.at(-1);
  await press(page, DAY_STOP, touch);
  const followed = await followDayLink(page, probe, width, opts);
  const verdict = dayVerdict({
    ...facts, ...followed, date: last.date, expected: last.n, closes: { Escape: escape, 'its button': button },
  });
  return [...heat, ...open, ...verdict.map(finding)];
}

async function probeDay(page, kind, probe, width, opts) {
  try {
    await gotoWithChart(page, probe, null, opts);
    return await dayFindings(page, kind, probe, width, opts);
  } finally {
    await unrouteFixtures(page);
  }
}

/** Which probe function a probe takes: the day panel, a fullscreen, or V254-18's plain open state. */
function runProbe(page, kind, probe, width, opts) {
  if (probe.day) return probeDay(page, kind, probe, width, opts);
  if (kind === 'fullscreen') return probeFullscreen(page, probe, width, opts);
  return probeOpen(page, kind, probe, width, opts);
}

async function auditOpen(page, route, width, opts) {
  const findings = [];
  for (const kind of opts.open) {
    for (const probe of OPEN_PROBES[kind].filter((p) => p.route === route)) {
      findings.push(...(await runProbe(page, kind, probe, width, opts)));
    }
  }
  return findings;
}

/** Runs inside the page: the open profile menu's rect and its Theme segments' widths. Self-contained. */
function measureProfileMenu() {
  const r = document.querySelector('sb-profile-menu [role=menu]')?.getBoundingClientRect();
  const root = document.documentElement;
  return {
    menu: r && r.width > 0 && r.height > 0 ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom } : null,
    segments: [...document.querySelectorAll('sb-profile-menu .theme-control .segment')].map((s) => s.getBoundingClientRect().width),
    viewport: { width: root.clientWidth, height: root.clientHeight },
  };
}

/** Tap the avatar, measure the open menu, keep a shot of it, close it with Escape (spec v225). */
async function auditProfileMenu(page, width, opts) {
  try {
    await page.locator('sb-profile-menu .avatar').tap({ timeout: 2000 });
  } catch (error) {
    console.error(`  profile menu @${width}: cannot tap (${String(error).split('\n')[0]})`);
  }
  await page.locator('sb-profile-menu [role=menu]').waitFor({ state: 'visible', timeout: 5000 }).catch(() => null);
  await page.waitForTimeout(SHEET_SETTLE_MS);
  const facts = await page.evaluate(measureProfileMenu);
  await page.screenshot({ path: join(opts.out, `profile-menu@${width}${themeSuffix(opts.theme)}.png`) });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(SHEET_SETTLE_MS);
  const verdict = profileMenuVerdict(facts);
  if (verdict.ok) return [];
  return [{ check: 'profile-menu', selector: PROFILE_MENU_SELECTORS[verdict.reason], text: '', detail: `profile menu ${verdict.reason} at ${width}px` }];
}

/** Same page-ready rule as browse.mjs: never 'networkidle' (the SPA holds an event stream open). */
function ready() {
  const main = document.querySelector('main') ?? document.body;
  return main.innerText.trim().length > 200 && !/Loading/.test(document.body.innerText)
    && document.querySelector('.skeleton') === null;
}

/** The signed-in role, or null when the browser has no session. A server
 *  whose session answer has no role counts as admin. */
async function sessionRole(page, base) {
  return page.evaluate(async (url) => {
    const res = await fetch(url, { credentials: 'include' });
    if (!res.ok) return null;
    const body = await res.json();
    return body.authenticated === true ? body.role ?? 'admin' : null;
  }, `${base}/api/v1/session`).catch(() => null);
}

/** One POST (the login limiter counts failures); the values stay in this process. */
async function postSession(page, base, credentials) {
  return page.evaluate(async ({ url, body }) => (await fetch(url, {
    method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })).ok, { url: `${base}/api/v1/session`, body: credentials }).catch(() => false);
}

function loadEnv() {
  try {
    process.loadEnvFile(ENV_FILE);
  } catch {
    // no .env: the process environment is all there is
  }
}

async function requireAdmin(page, base) {
  if (await sessionRole(page, base) === 'admin') return;
  loadEnv();
  const { ADMIN_USERNAME: username, ADMIN_PASSWORD: password } = process.env;
  if (username && password && await postSession(page, base, { username, password }) && await sessionRole(page, base) === 'admin') return;
  throw new CannotRun(`not signed in at ${base}: run \`node frontend/scripts/browse.mjs login --base ${base}\` once, then re-run`);
}

async function requireViewer(page, base) {
  if (await sessionRole(page, base) === 'viewer') return;
  loadEnv();
  const credentials = viewerCredentials(process.env);
  if (!credentials) throw new CannotRun('--session viewer needs AUDIT_VIEWER_USERNAME and AUDIT_VIEWER_PASSWORD (environment or .env)');
  if (await postSession(page, base, credentials) && await sessionRole(page, base) === 'viewer') return;
  throw new CannotRun(`could not sign in as a viewer at ${base}: the AUDIT_VIEWER_* account must exist with the viewer role`);
}

async function requireAnonymous(page, base) {
  if (await sessionRole(page, base) !== null) throw new CannotRun(`--session anonymous found a signed-in session at ${base}`);
}

const SESSION_GATES = Object.freeze({ admin: requireAdmin, viewer: requireViewer, anonymous: requireAnonymous });

async function requireSession(page, opts) {
  await page.goto(opts.base, { waitUntil: 'domcontentloaded' });
  await SESSION_GATES[opts.session](page, opts.base);
}

async function getJson(page, url, attempts = 3) {
  try {
    return await page.evaluate(async (target) => {
      const res = await fetch(target, { credentials: 'include' });
      if (!res.ok) throw new Error(`${res.status} ${target}`);
      return res.json();
    }, url);
  } catch (error) {
    // The SPA's own redirect (/ -> /dashboard) can destroy the context mid-call: settle and retry.
    if (attempts <= 1 || !/context was destroyed/.test(String(error))) throw error;
    await page.waitForLoadState('load');
    return getJson(page, url, attempts - 1);
  }
}

async function resolveIds(page, base) {
  const api = (path) => getJson(page, `${base}/api/v1/${path}`);
  return pickIds({
    closed: await api('trades?status=CLOSED&per_page=1'),
    open: await api('trades?status=OPEN&per_page=1'),
    pending: await api('trades?status=PENDING&per_page=1'),
    tickers: await api('watchlist/tickers'),
  });
}

async function withContext(width, opts, fn) {
  const profile = PROFILES[opts.session]();
  const context = await chromium.launchPersistentContext(profile, {
    headless: true, viewport: { width, height: 900 }, deviceScaleFactor: 1,
    serviceWorkers: 'block', // the app's ngsw would serve the profile's cached build, not the one under test
    hasTouch: width <= TOUCH_MAX_WIDTH, isMobile: width < 640,
    reducedMotion: 'no-preference', // under OS reduced motion the route cross-fade is dropped (V253-10)
  });
  // Seed the theme on every document before any page script (the persistent profile may hold the other value).
  await context.addInitScript(([key, value]) => {
    try { localStorage.setItem(key, value); } catch { /* blocked storage: the check below reports it */ }
  }, [THEME_KEY, opts.theme]);
  if (opts.midTransition) await context.addInitScript(catchViewTransitions);
  try {
    return await fn(context.pages()[0] ?? (await context.newPage()));
  } finally {
    await context.close();
    if (opts.session === 'anonymous') removeTempProfile(profile, rmSync);
  }
}

/** browse.mjs's full-page shot: the shell scrolls an inner pane, so grow the viewport to the tallest scroller. */
async function screenshot(page, file, width) {
  const tallest = await page.evaluate(() => Math.max(
    document.documentElement.scrollHeight,
    ...[...document.querySelectorAll('*')].filter((el) => el.scrollHeight > el.clientHeight + 4
      && /(auto|scroll)/.test(getComputedStyle(el).overflowY)).map((el) => el.scrollHeight + el.getBoundingClientRect().top),
  ));
  await page.setViewportSize({ width, height: Math.min(Math.ceil(tallest) + 40, 8000) });
  await page.waitForTimeout(500);
  await page.screenshot({ path: file, fullPage: true, animations: 'disabled' });
  await page.setViewportSize({ width, height: 900 });
}

/** Init script (mid-transition run): remember the last view transition Angular's router starts. */
function catchViewTransitions() {
  const start = Document.prototype.startViewTransition;
  if (!start) return;
  Document.prototype.startViewTransition = function startAndKeep(...args) {
    const transition = start.apply(this, args);
    window.__sbAuditVt = transition;
    return transition;
  };
}

/** Frozen run: every animation at its end state (layout-audit-lib freezeAction decides). */
function freezeAnimations(actionSrc) {
  const action = new Function(`return ${actionSrc}`)();
  const animations = document.getAnimations();
  for (const animation of animations) {
    const timing = animation.effect?.getComputedTiming() ?? {};
    try {
      if (action({ endTime: timing.endTime, iterations: timing.iterations }) === 'finish') animation.finish();
      else animation.cancel();
    } catch {
      animation.cancel();
    }
  }
  return animations.length;
}

/** Mid-transition run: pause the cross-fade at `fraction` of each pseudo-element animation. 0 = none ran. */
async function pauseViewTransition(fraction) {
  const transition = window.__sbAuditVt;
  if (!transition) return 0;
  try {
    await transition.ready; // a skipped transition rejects ready
  } catch {
    return 0;
  }
  const parts = document.getAnimations()
    .filter((animation) => String(animation.effect?.pseudoElement ?? '').startsWith('::view-transition'));
  for (const animation of parts) {
    const end = animation.effect.getComputedTiming().endTime;
    animation.pause();
    if (Number.isFinite(end)) animation.currentTime = end * fraction;
  }
  return parts.length;
}

function resumeViewTransition() {
  document.getAnimations().forEach((animation) => animation.play());
  return window.__sbAuditVt?.finished.catch(() => null) ?? null;
}

/** Angular's router follows popstate, so this is an in-app navigation (the cross-fade runs). */
function navigateInApp(target) {
  window.__sbAuditVt = null;
  history.pushState(null, '', target);
  dispatchEvent(new PopStateEvent('popstate', { state: null }));
}

/** Mid-transition run, v256 cases: wait up to `frames` frames for the CSS animations named in `names`,
 *  then swap each for a paused script copy at `fraction` of its end time. A CSS animation is cancelled
 *  when its rule stops matching (data-route-enter after 750ms, .row-enter at animationend), paused or
 *  not; a script copy is not. Returns how many were held. */
async function holdCssAnimations({ names, fraction, frames }) {
  const named = () => document.getAnimations().filter((animation) => names.includes(animation.animationName));
  let found = named();
  for (let i = 0; i < frames && found.length === 0; i += 1) {
    await new Promise((resolve) => requestAnimationFrame(resolve));
    found = named();
  }
  window.__sbAuditHeld = found.map((css) => {
    const { effect } = css;
    const end = effect.getComputedTiming().endTime;
    const pseudo = effect.pseudoElement ? { pseudoElement: effect.pseudoElement } : {};
    const held = effect.target.animate(effect.getKeyframes(), { ...effect.getTiming(), ...pseudo });
    held.pause();
    held.currentTime = Number.isFinite(end) ? end * fraction : 0;
    css.cancel();
    return held;
  });
  return found.length;
}

/** Ends every held copy: the elements show their end state and the next case starts clean. */
function releaseCssAnimations() {
  for (const held of window.__sbAuditHeld ?? []) held.cancel();
  window.__sbAuditHeld = [];
}

/** The first visit of a width: the page must have come up in the requested theme. */
async function checkTheme(page, opts, width) {
  const applied = await page.evaluate(() => document.documentElement.dataset.theme ?? null);
  if ((opts.theme === 'navy') !== (applied === 'navy')) {
    throw new CannotRun(`--theme ${opts.theme} did not apply at ${width}px (data-theme=${applied})`);
  }
}

/** v275: a ROUTES entry's `click` (the Credit edit form), pressed once the page settled. */
async function pressFirst(page, selector, key, width, opts) {
  if (!selector) return;
  const target = page.locator(selector).first();
  await target.waitFor({ timeout: 10_000 }).catch(() => {
    throw new CannotRun(`${key} @${width}: nothing matches ${selector}`);
  });
  await target.click();
  await page.waitForTimeout(opts.settle);
}

/** Default run: one route with every animation frozen at its end state; all five finding sources, raw. */
async function auditFrozen(page, entry, width, opts, limits) {
  const route = routeOf(entry);
  const key = auditKey(entry, opts.session);
  await page.goto(`${opts.base}${resolveRoute(route, opts.ids)}`, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 })
    .catch(() => console.error(`still loading after 30s: ${key} @${width}`));
  await page.waitForTimeout(opts.settle);
  await pressFirst(page, clickOf(entry), key, width, opts);
  const frozen = await page.evaluate(freezeAnimations, freezeAction.toString());
  const raw = await page.evaluate(auditPage, { ...limits, hiddenSrc: isVisuallyHidden.toString(), geometrySrc: vcenterGeometry.toString() });
  await screenshot(page, join(opts.out, `${slug(key)}@${width}${themeSuffix(opts.theme)}.png`), width);
  const hints = await auditHints(page, width);
  const shell = hasShell(opts.session);
  const rails = shell ? await auditRailLabels(page, width) : [];
  const mask = await page.addStyleTag({ content: TOASTS_OFF_CSS });
  const docks = shell ? await auditDock(page, width) : [];
  await mask.evaluate((el) => el.remove());
  const menus = shell && width <= PROFILE_MENU_MAX_WIDTH && route === profileMenuRoute(opts.session) && !clickOf(entry) ? await auditProfileMenu(page, width, opts) : [];
  const opens = opts.open.length ? await auditOpen(page, route, width, opts) : [];
  const found = [...raw, ...hints, ...rails, ...docks, ...menus, ...opens];
  console.error(`${key} @${width}: froze ${frozen} animation(s), ${found.length} raw finding(s)`);
  return found;
}

/** --mid-transition run: enter `route` in-app from another path and measure with the cross-fade paused. */
async function auditMid(page, entry, width, opts, limits) {
  const route = routeOf(entry);
  const from = transitionFrom(route);
  await page.goto(`${opts.base}${from}`, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 })
    .catch(() => console.error(`still loading after 30s: ${from} @${width}`));
  const prefix = appPrefix(new URL(page.url()).pathname, from);
  await page.evaluate(navigateInApp, `${prefix}${resolveRoute(route, opts.ids)}`);
  await page.waitForFunction(() => window.__sbAuditVt, null, { timeout: 15_000 }).catch(() => null);
  const paused = await page.evaluate(pauseViewTransition, MID_TRANSITION_FRACTION);
  const raw = await page.evaluate(auditPage, { ...limits, hiddenSrc: isVisuallyHidden.toString(), geometrySrc: vcenterGeometry.toString() });
  await page.screenshot({ path: join(opts.out, `${slug(route)}@${width}${themeSuffix(opts.theme)}-mid.png`) });
  await page.evaluate(resumeViewTransition);
  console.error(`${route} @${width}: paused ${paused} view-transition animation(s), ${raw.length} raw finding(s)`);
  return midTransitionFindings(raw, paused);
}

/** How long a v256 case waits for its animations to start: about one second of frames. */
const MOTION_WAIT_FRAMES = 60;

/** Holds every CSS animation named in `names` at `fraction` of its end time; resolves to how many. */
function pauseCssAnimations(page, names, fraction) {
  return page.evaluate(holdCssAnimations, { names: [...names], fraction, frames: MOTION_WAIT_FRAMES });
}

async function gotoReady(page, url, label) {
  await page.goto(url, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 })
    .catch(() => console.error(`still loading after 30s: ${label}`));
}

/** How each v256 case sets its motion going (spec v256 Tests, Layout; index Handoff 12). */
const MOTION_STARTS = Object.freeze({
  'page-enter': async (page, kase, opts, width) => {
    const from = transitionFrom(kase.route);
    await gotoReady(page, `${opts.base}${from}`, `${from} @${width}`);
    const prefix = appPrefix(new URL(page.url()).pathname, from);
    await page.evaluate(navigateInApp, `${prefix}${kase.route}`);
  },
  'tab-slide': async (page, kase, opts, width) => {
    const start = routePathOf(kase.route);
    await gotoReady(page, `${opts.base}${start}`, `${start} @${width}`);
    await page.waitForTimeout(opts.settle);
    const tab = new URLSearchParams(kase.route.split('?')[1]).get('tab');
    await page.getByRole('tab', { name: new RegExp(`^${tab}$`, 'i') }).click();
  },
  'row-insert': async (page, kase, opts, width) => {
    await gotoReady(page, `${opts.base}${kase.route}`, `${kase.route} @${width}`);
    await page.waitForTimeout(opts.settle);
    await page.locator('#motion-demo button[data-demo=add-row]').click();
  },
});

/** One v256 case at one width: start it, hold it half-way, measure sideways overflow, shoot, release. */
async function auditMotionMid(page, kase, width, opts, limits) {
  await MOTION_STARTS[kase.id](page, kase, opts, width);
  const paused = await pauseCssAnimations(page, kase.animations, MID_TRANSITION_FRACTION);
  const raw = await page.evaluate(auditPage, { ...limits, hiddenSrc: isVisuallyHidden.toString(), geometrySrc: vcenterGeometry.toString() });
  await page.screenshot({ path: join(opts.out, motionCaseShot(kase.id, width, opts.theme)) }); // no animations: 'disabled', it would finish the held copies
  await page.evaluate(releaseCssAnimations);
  console.error(`${kase.route} @${width} [${kase.id}]: paused ${paused} in-page animation(s), ${raw.length} raw finding(s)`);
  return motionMidFindings(raw, paused);
}

async function auditMotionCases(page, width, opts, limits) {
  const findings = [];
  for (const kase of MID_MOTION_CASES) {
    const found = await auditMotionMid(page, kase, width, opts, limits);
    findings.push(...found.map((f) => ({ route: kase.route, width, ...f })));
  }
  return findings;
}

async function auditWidth(width, opts) {
  return withContext(width, opts, async (page) => {
    await requireSession(page, opts);
    const limits = { touch: width <= TOUCH_MAX_WIDTH, minTap: MIN_TAP_PX, minText: MIN_TEXT_PX, maxBaseline: MAX_BASELINE_OFFSET_PX, maxCenter: MAX_CENTER_OFFSET_PX };
    const visit = opts.midTransition ? auditMid : auditFrozen;
    const findings = [];
    for (const [index, entry] of routesFor(opts.session, opts).entries()) {
      const raw = await visit(page, entry, width, opts, limits);
      if (index === 0) await checkTheme(page, opts, width);
      findings.push(...raw.map((f) => ({ route: auditKey(entry, opts.session), width, ...f })));
    }
    if (opts.midTransition) findings.push(...(await auditMotionCases(page, width, opts, limits)));
    return findings;
  });
}

function report(verdict, opts) {
  const counts = countByCheck(verdict.unallowed);
  console.log(`layout audit ${opts.base} @ ${opts.widths.join(',')} (${opts.theme}, ${opts.session}${opts.midTransition ? ', mid-transition' : ''}): ${verdict.unallowed.length} unallowed, ${verdict.allowed.length} allowed`);
  console.log(runChecks(opts.midTransition).map((check) => `${check}=${counts[check]}`).join(' '));
  for (const f of verdict.unallowed) console.log(`  FAIL ${formatFinding(f)}`);
  for (const e of verdict.stale) console.log(`  STALE ${e.route} @${e.width} ${e.check} ${e.selector} (added ${e.date})`);
  console.log(`screenshots and audit.json: ${opts.out}`);
}

function prune(doc, stale, file) {
  const entries = doc.entries.filter((entry) => !stale.includes(entry));
  writeFileSync(file, `${JSON.stringify({ ...doc, entries }, null, 2)}\n`);
  console.log(`pruned ${doc.entries.length - entries.length} stale allow-list entr${stale.length === 1 ? 'y' : 'ies'} from ${file}`);
}

function setUp(argv) {
  let opts;
  try {
    opts = parseArgs(argv);
  } catch (error) {
    throw new CannotRun(error.message);
  }
  const problem = sessionProblem(opts);
  if (problem) throw new CannotRun(problem);
  opts.allow ??= DEFAULT_ALLOW;
  opts.out ??= join(tmpdir(), defaultOutName(opts.theme, opts.midTransition, opts.session));
  if (opts.prune && opts.midTransition) throw new CannotRun('--prune needs a frozen run (drop --mid-transition)');
  if (opts.prune && !FULL_WIDTHS.every((w) => opts.widths.includes(w))) {
    throw new CannotRun(`--prune needs a run at ${FULL_WIDTHS.join(',')}`);
  }
  return opts;
}

function loadAllow(file, today) {
  const doc = JSON.parse(readFileSync(file, 'utf8'));
  try {
    validateAllow(doc.entries, today);
  } catch (error) {
    throw new CannotRun(error.message);
  }
  return doc;
}

async function main() {
  const opts = setUp(process.argv.slice(2));
  const today = new Date().toISOString().slice(0, 10);
  const doc = loadAllow(opts.allow, today);
  mkdirSync(opts.out, { recursive: true });
  const entries = routesFor(opts.session, opts);
  opts.ids = needsIds(entries)
    ? await withContext(1440, opts, async (page) => {
      await requireSession(page, opts);
      return resolveIds(page, opts.base);
    })
    : {};
  try {
    entries.forEach((entry) => resolveRoute(routeOf(entry), opts.ids));
  } catch (error) {
    throw new CannotRun(error.message);
  }
  const findings = [];
  for (const width of opts.widths) findings.push(...(await auditWidth(width, opts)));
  const visited = visitedKeys(opts.session);
  const verdict = classify(dedupe(findings), doc.entries.filter((entry) => visited.has(entry.route) && inScope(entry, opts.widths, runChecks(opts.midTransition))), today);
  writeFileSync(join(opts.out, 'audit.json'),
    `${JSON.stringify({ base: opts.base, widths: opts.widths, theme: opts.theme, session: opts.session, mode: opts.midTransition ? 'mid-transition' : 'frozen', ids: opts.ids, date: today, ...verdict }, null, 1)}\n`);
  report(verdict, opts);
  if (opts.prune && verdict.stale.length) prune(doc, verdict.stale, opts.allow);
  return verdict.unallowed.length ? 1 : 0;
}

main().then((code) => {
  process.exitCode = code;
}, (error) => {
  console.error(error instanceof CannotRun ? `cannot run: ${error.message}` : error);
  process.exitCode = 2;
});
