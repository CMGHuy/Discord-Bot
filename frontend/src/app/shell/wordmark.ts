import { ChangeDetectionStrategy, Component } from '@angular/core';

/**
 * The two-tone "Bomeo Capital" wordmark -- v247 (spec v240 D8). Since v277 §3.1
 * it left the top bar: it heads the phone's More sheet and the sign-in page.
 * Text, never a link or a heading of its own; the holder sets the size.
 * &ngsp; is the ordinary space Angular keeps between the two spans.
 */
@Component({
  selector: 'sb-wordmark',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<span class="word">Bomeo</span>&ngsp;<span class="accent">Capital</span>`,
  styleUrl: './wordmark.component.scss',
})
export class Wordmark {}
