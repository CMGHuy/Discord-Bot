import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { RouterLink } from '@angular/router';

/**
 * The killswitch state, in the top bar on every device -- v195 Phase 3.
 *
 * The control lives in Risk's page header; this chip is the state, visible
 * from every page and two taps from the control on a phone (Risk is a tab).
 * "Armed" means trading runs; "Halted" means the killswitch is engaged and
 * the bot takes no new positions. The word carries the state, the loss
 * colour only repeats it, so it reads the same to a colour-blind eye.
 *
 * Renders nothing while the state is unknown (`null`): a chip that said
 * "Armed" before the first answer would be the one claim on the page that
 * must never be guessed. A later failed read is the same claim gone stale, so
 * `stale` swaps the last answer for a neutral "Killswitch ?" that still links
 * to Risk.
 */
@Component({
  selector: 'sb-killswitch-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    @if (stale()) {
      <a class="chip sb-hit" routerLink="/risk" aria-label="Killswitch state unknown. Open Risk">
        <span class="dot unknown" aria-hidden="true"></span>Killswitch ?
      </a>
    } @else if (on() !== null) {
      <a class="chip sb-hit" routerLink="/risk" [class.halted]="on()" [attr.aria-label]="label()">
        <span class="dot" aria-hidden="true"></span>{{ on() ? 'Halted' : 'Armed' }}
      </a>
    }
  `,
  styleUrl: './killswitch-chip.component.scss',
})
export class KillswitchChip {
  /** `null` until the shell's first `/risk/killswitch` answer. */
  readonly on = input<boolean | null>(null);
  /** True when the latest `/risk/killswitch` read failed: `on` is then old. */
  readonly stale = input(false);

  protected readonly label = computed(() =>
    this.on() ? 'Killswitch on, trading halted. Open Risk' : 'Killswitch off, trading armed. Open Risk',
  );
}
