import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';

import { ConnectionState } from '../stores/connection.store';
import { Button } from '../ui/button';
import { Icon } from '../ui/icon';
import { RowDensity } from '../ui/density.service';
import { Theme } from '../ui/theme.service';
import { MotionMode, parseMotion } from '../ui/motion/motion.service';
import { SegmentOption, Segmented } from '../ui/segmented';

/** The three Motion modes, in the order the control shows them (spec v168 §1). */
const MOTION_OPTIONS: SegmentOption[] = [
  { value: 'on', label: 'On' },
  { value: 'reduced', label: 'Reduced' },
  { value: 'off', label: 'Off' },
];

/** The two row densities, in the order the control shows them (v195 §1.4). */
const DENSITY_OPTIONS: SegmentOption[] = [
  { value: 'dense', label: 'Dense' },
  { value: 'comfortable', label: 'Comfortable' },
];

/** The two grounds, in the order the control shows them: Dark blue first,
 *  since it is the default (spec v240 §1). The stored values stay
 *  `graphite` | `navy`; the labels are what a user reads. */
const THEME_OPTIONS: SegmentOption[] = [
  { value: 'navy', label: 'Dark blue' },
  { value: 'graphite', label: 'Black' },
];

/**
 * The avatar, and what sits behind it — spec v18 Decision 8.
 *
 * This replaces the sidebar's own "Sign out" button rather than joining it.
 * Two sign-out controls is worse than either alone: the second one is the one
 * nobody maintains, and on a destructive action "which of these two is the
 * real one" is not a question to leave open.
 *
 * Closes on Escape and on a click anywhere outside, and returns focus to the
 * trigger when it does — a menu that closes while leaving focus on a
 * now-hidden item strands a keyboard user at the top of the document.
 *
 * Density (v195 §1.4) sits beside Motion: a per-device choice the shell
 * writes through `DensityService`. It changes rows only on a desktop with a
 * fine pointer; the note under it says so, because on a phone or tablet the
 * 44px touch rules win and the control would otherwise seem broken.
 *
 * Theme (spec v225) sits under Density: Black (Graphite) or Dark blue (Navy),
 * a per-browser choice the shell writes through `ThemeService`. Unlike
 * Density it changes every device, so it carries no note; on a phone it is
 * the only switch, because the bar button is tablet and desktop only.
 */
@Component({
  selector: 'sb-profile-menu',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, Icon, Segmented],
  host: {
    '(document:click)': 'onDocumentClick($event)',
    '(document:keydown.escape)': 'close()',
  },
  template: `
    <button
      sb-button
      variant="icon"
      #trigger
      type="button"
      class="avatar"
      [attr.aria-expanded]="open()"
      aria-haspopup="menu"
      [attr.aria-label]="label()"
      [attr.title]="haloTitle()"
      (click)="toggle($event)"
    >
      <span class="halo" [class]="halo()" aria-hidden="true"></span>
      <img
        src="bot-profile.png"
        srcset="bot-profile.png 1x, bot-profile@2x.png 2x"
        alt=""
        width="24"
        height="24"
      />
    </button>

    @if (open()) {
      <div class="menu elev-overlay" role="menu">
        <span class="who">{{ username() || 'Signed in' }}</span>
        <button sb-button variant="ghost" type="button" role="menuitem"
                class="zoom"
                [attr.aria-label]="'Text size ' + zoom() + '%. Click to change.'"
                (click)="zoomCycled.emit()">
          <sb-icon name="expand" [size]="20" />
          <span>Aa {{ zoom() }}%</span>
        </button>
        <div class="motion-row" role="none">
          <span class="menu-label" aria-hidden="true">Motion</span>
          <sb-segmented
            class="motion-control"
            label="Motion"
            [options]="motionOptions"
            [value]="motion()"
            (valueChange)="onMotion($event)"
          />
        </div>
        <div class="density-row" role="none">
          <span class="menu-label" aria-hidden="true">Density</span>
          <sb-segmented
            class="density-control"
            label="Density"
            [options]="densityOptions"
            [value]="density()"
            (valueChange)="onDensity($event)"
          />
          <span class="menu-note">Desktop only: touch screens keep 44px rows.</span>
        </div>
        <div class="theme-row" role="none">
          <span class="menu-label" aria-hidden="true">Theme</span>
          <sb-segmented
            class="theme-control"
            label="Theme"
            [options]="themeOptions"
            [value]="theme()"
            (valueChange)="onTheme($event)"
          />
        </div>
        <button sb-button variant="ghost" type="button" role="menuitem" (click)="signOut()">
          <sb-icon name="signout" [size]="20" />
          <span>Sign out</span>
        </button>
      </div>
    }
  `,
  styles: `
    :host { position: relative; display: inline-flex; }

    /* padding/border/line-height override the icon variant's defaults --
       a tight circle around the photo, not the variant's usual hit-target
       padding. border-radius is the shape; the variant doesn't set one. */
    .avatar {
      padding: 0;
      border: 0;
      border-radius: 50%;
      line-height: 0;
    }
    .avatar { position: relative; }
    .avatar img { border-radius: 50%; display: block; position: relative; }
    /* The bot's live status: a blinking disc behind the photo, green while
       the stream is live and the bot confirmed alive, red when it reported
       itself offline. Idle (nothing known yet) draws nothing. Stilled by
       styles/_motion.scss under Reduced, Off and pending, and while the market
       is closed (.resting) -- a blink would claim activity that is not there. */
    .halo { position: absolute; inset: -2px; border-radius: 50%; pointer-events: none; opacity: 0; }
    .halo.up { background: var(--pos); opacity: 0.55; animation: sb-halo-blink 2s ease-in-out infinite; }
    .halo.down { background: var(--neg); opacity: 0.6; animation: sb-halo-blink 1.2s ease-in-out infinite; }
    .halo.resting { animation: none; }

    .menu {
      position: absolute;
      top: calc(100% + var(--space-6));
      right: 0;
      z-index: 20;
      min-width: 150px;
      display: flex;
      flex-direction: column;
      gap: var(--space-4);
      padding: var(--space-6);
    }
    .who {
      font-size: var(--text-chip);
      color: var(--text-secondary);
      padding: 0 var(--space-4);
    }
    /* justify-content/padding/font-size override the ghost variant's
       defaults (centred, roomy, table-sized) for a compact left-aligned
       menu row; the variant owns colour, hover and focus. */
    .menu button {
      justify-content: flex-start;
      padding: var(--space-4) var(--space-6);
      font-size: var(--text-body);
    }
    /* The Motion control is a segmented group, not a menu row: it keeps its
       own centred segments. The ".menu button" rule above does not reach
       them (emulated encapsulation scopes it to this template's own
       buttons), so nothing has to be undone here. */
    .motion-row,
    .density-row,
    .theme-row {
      display: flex;
      flex-direction: column;
      gap: var(--space-4);
      padding: var(--space-4) var(--space-6);
    }
    .menu-label {
      font-size: var(--text-chip);
      color: var(--text-secondary);
    }
    .menu-note {
      font-size: var(--text-micro);
      color: var(--text-muted);
      max-width: 22ch;
    }
    /* Spec v168 §1 and §5: 44px targets on touch -- phone and tablet since
       v179, the _tokens.scss touch condition. --control-h already gives the
       height there; this gives a short label like "On" the same width. */
    @media (pointer: coarse), (max-width: 1023px) {
      :host ::ng-deep .motion-control .segment,
      :host ::ng-deep .density-control .segment,
      :host ::ng-deep .theme-control .segment { min-width: 44px; justify-content: center; }
    }
  `,
})
export class ProfileMenu {
  readonly state = input<ConnectionState>('connecting');
  /** Null until the bot has ever reported -- distinct from "offline". */
  readonly botAlive = input<boolean | null>(null);
  /** `false` = market closed: the halo stays lit but stops blinking. */
  readonly marketActive = input<boolean | null>(null);

  /** Red: the bot reported itself offline, whatever the stream says. Green:
   *  stream live AND bot confirmed alive. Else none (never a false green). */
  protected readonly halo = computed(() => {
    const kind = this.botAlive() === false ? 'down'
      : this.state() === 'live' && this.botAlive() === true ? 'up' : 'idle';
    return this.marketActive() === false && kind === 'up' ? 'up resting' : kind;
  });
  protected readonly haloTitle = computed(() => ({
    up: 'Bot is live', 'up resting': 'Bot is live (market closed)', down: 'Bot is offline', idle: 'Bot status unknown',
  })[this.halo()]);

  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);

  readonly username = signal<string | null>(null);
  readonly signedOut = output<void>();
  readonly zoom = input<number>(100);
  readonly zoomCycled = output<void>();

  /** The current Motion mode, owned by the shell's MotionService. */
  readonly motion = input<MotionMode>('on');
  readonly motionChanged = output<MotionMode>();

  protected readonly motionOptions = MOTION_OPTIONS;

  /** Validated, not trusted: the segmented control hands back a string. */
  protected onMotion(value: string): void {
    this.motionChanged.emit(parseMotion(value));
  }

  /** The current row density, owned by the shell's DensityService. */
  readonly density = input<RowDensity>('dense');
  readonly densityChanged = output<RowDensity>();

  protected readonly densityOptions = DENSITY_OPTIONS;

  /** Validated, not trusted: anything but 'comfortable' is the default. */
  protected onDensity(value: string): void {
    this.densityChanged.emit(value === 'comfortable' ? 'comfortable' : 'dense');
  }

  /** The current ground, owned by the shell's ThemeService (spec v225); Navy by default (v240). */
  readonly theme = input<Theme>('navy');
  readonly themeChanged = output<Theme>();

  protected readonly themeOptions = THEME_OPTIONS;

  /** Validated, not trusted: anything but exactly 'graphite' is the default, Navy (v240). */
  protected onTheme(value: string): void {
    this.themeChanged.emit(value === 'graphite' ? 'graphite' : 'navy');
  }

  protected readonly open = signal(false);

  protected readonly label = computed(() =>
    this.open() ? 'Close account menu' : 'Account menu',
  );

  protected toggle(event: MouseEvent): void {
    // Stops the document listener below from seeing this same click and
    // closing the menu in the same tick it was opened.
    event.stopPropagation();
    this.open.update((v) => !v);
  }

  protected close(): void {
    if (!this.open()) return;
    this.open.set(false);
    this.focusTrigger();
  }

  protected onDocumentClick(event: MouseEvent): void {
    if (!this.open()) return;
    if (!this.host.nativeElement.contains(event.target as Node)) this.close();
  }

  protected signOut(): void {
    this.open.set(false);
    this.signedOut.emit();
  }

  /** Focus goes back where it came from, or a keyboard user is left at the
   *  top of the document with no idea what happened. */
  private focusTrigger(): void {
    const trigger = this.host.nativeElement.querySelector<HTMLElement>('.avatar');
    trigger?.focus();
  }
}
