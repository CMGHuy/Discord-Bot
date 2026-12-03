import { ChangeDetectionStrategy, Component, input } from '@angular/core';

/**
 * The 3px indeterminate top bar (spec v253 §3): sb-async's first load and,
 * from V253-10, the shell's route change. One accent segment sweeps a
 * clipped track on transform only; under OS reduced motion it rests as a
 * static full-width strip at .4 (styles/_motion.scss). Indeterminate, so
 * role="progressbar" with a label and no aria-valuenow.
 */
@Component({
  selector: 'sb-load-bar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { role: 'progressbar', '[attr.aria-label]': 'label()' },
  template: `<span class="seg" aria-hidden="true"></span>`,
  styleUrl: './load-bar.component.scss',
})
export class LoadBar {
  readonly label = input('Loading');
}
