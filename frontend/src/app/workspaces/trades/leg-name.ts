import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { Hint } from '../../ui/hint';

/**
 * A scale-out leg's name ("Leg 2 of 2 · Runner at T2") with its explanation as
 * a tooltip on the text itself -- no separate info icon beside it. The text
 * takes focus (tabindex 0) so a keyboard or a tap opens the tooltip the way a
 * mouse hover does; `sb-hint` in anchor mode does the rest.
 */
@Component({
  selector: 'sb-leg-name',
  imports: [Hint],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<span #name class="name" tabindex="0">{{ label() }}</span>
    <sb-hint [anchor]="name" [wide]="true" [text]="help()" [label]="'About ' + label()" />`,
  styleUrl: './leg-name.component.scss',
})
export class LegName {
  readonly label = input.required<string>();
  readonly help = input.required<string>();
}
