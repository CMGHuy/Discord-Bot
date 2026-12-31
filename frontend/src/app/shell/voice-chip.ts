import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, input, signal } from '@angular/core';

import { Hint } from '../ui/hint';
import { VoiceSpeaker } from '../voice/voice-speaker';

/** sessionStorage: the "no voice here" note was already shown this session. */
export const UNAVAILABLE_SEEN_KEY = 'swingbot.voice.unavailable-seen';
export const UNAVAILABLE_SHOW_MS = 8000;
export const BLOCKED_HINT =
  'Your browser blocked sound for this site. Allow sound in the site settings, then tap again.';

type Action = 'unlock' | 'mute' | 'rearm';

interface ChipView {
  text: string;
  aria: string;
  action: Action;
  hint: string | null;
}

/** One row per tappable state; `off` and `unavailable` render no button. */
const VIEWS: Partial<Record<string, ChipView>> = {
  locked: { text: 'Enable voice', aria: 'Enable voice notifications', action: 'unlock', hint: null },
  live: { text: 'Voice on', aria: 'Mute voice notifications', action: 'mute', hint: null },
  muted: { text: 'Voice muted', aria: 'Turn voice notifications back on', action: 'rearm', hint: null },
  blocked: { text: 'Voice blocked', aria: 'Try voice notifications again', action: 'unlock', hint: BLOCKED_HINT },
};

/** v277 §3.2: voice is on and this page still needs the tap browsers ask for before they speak. */
const WAITS_FOR_TAP: ReadonlySet<string> = new Set(['locked', 'blocked']);

/** While true the chip sits in the top bar; otherwise voice lives in the status menu. */
export function voiceWaitsForTap(state: string | null): boolean {
  return state !== null && WAITS_FOR_TAP.has(state);
}

/** True the first time this browser session asks; storage trouble counts as first. */
function firstTimeThisSession(): boolean {
  try {
    const store = globalThis.sessionStorage;
    if (store.getItem(UNAVAILABLE_SEEN_KEY)) return false;
    store.setItem(UNAVAILABLE_SEEN_KEY, '1');
  } catch {
    /* Blocked storage: show the note; it still hides after 8 s. */
  }
  return true;
}

/**
 * The voice state (spec v227 §3): in the top bar while the tap is pending, else
 * in the status menu (v277 §3.2).
 *
 * Browsers refuse speech until the page has had a tap, on every load, so a
 * switched-on voice starts as "Enable voice" and this chip is where that tap
 * happens. Live, it is the stop control: one tap cuts the current headline,
 * drops the queue and mutes for the session. The word carries the state; the
 * icon only repeats it. Voice off in Settings: no chip at all.
 */
@Component({
  selector: 'sb-voice-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Hint],
  template: `
    @if (view(); as v) {
      <button type="button" class="voice-chip sb-hit" [class.busy]="speaking()" [class.warn]="v.hint !== null"
              [class.icon-only]="iconOnly()" [attr.aria-label]="v.aria" (click)="act(v.action)">
        <svg class="speaker" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor"
             stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M2 6h3l4-3v10l-4-3H2z" />
          @if (v.action === 'mute') {
            <path class="waves" d="M11 5.5a3.5 3.5 0 0 1 0 5 M12.8 3.8a6 6 0 0 1 0 8.4" />
          } @else {
            <path d="M11.5 6l3 4 M14.5 6l-3 4" />
          }
        </svg>
        <span class="text">{{ v.text }}</span>
      </button>
      @if (v.hint) {
        <sb-hint [text]="v.hint" label="How to allow sound" />
      }
    } @else if (showUnavailable()) {
      <span class="voice-chip note" role="status">No voice on this browser</span>
    }
  `,
  styleUrl: './voice-chip.component.scss',
})
export class VoiceChip {
  /** v277 §3.2: the phone bar shows the speaker alone; the word stays for screen readers. */
  readonly iconOnly = input(false);
  private readonly speaker = inject(VoiceSpeaker);

  protected readonly view = computed(() => VIEWS[this.speaker.state()] ?? null);
  protected readonly speaking = computed(() => this.speaker.state() === 'live' && this.speaker.busy());
  protected readonly showUnavailable = signal(false);

  constructor() {
    if (this.speaker.state() !== 'unavailable' || !firstTimeThisSession()) return;
    this.showUnavailable.set(true);
    const timer = setTimeout(() => this.showUnavailable.set(false), UNAVAILABLE_SHOW_MS);
    inject(DestroyRef).onDestroy(() => clearTimeout(timer));
  }

  /** Runs inside the click handler: `unlock()` must speak within the user's gesture. */
  protected act(action: Action): void {
    this.speaker[action]();
  }
}
