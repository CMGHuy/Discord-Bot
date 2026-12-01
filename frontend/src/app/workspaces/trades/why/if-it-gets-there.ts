import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { Panel } from '../../../ui/layout';
import { num } from '../../../ui/format';

@Component({
  selector: 'sb-if-it-gets-there',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel],
  template: `
    <sb-panel heading="If it gets there">
      <dl>
        <div>
          <dt>Continues past {{ levelWord() }} 1</dt>
          <dd>
            @if (target2() !== null) {
              next stop <span class="num">{{ fmtNum(target2()) }}</span>
            } @else {
              <span class="absent">no further level found</span>
            }
          </dd>
        </div>
        <div>
          <dt>Reverses at {{ levelWord() }} 1</dt>
          <dd>pulls back toward {{ oppositeWord() }} at <span class="num">{{ fmtNum(stopLoss()) }}</span></dd>
        </div>
      </dl>
    </sb-panel>
  `,
  styleUrl: './if-it-gets-there.component.scss',
})
export class IfItGetsThere {
  readonly direction = input<string | null>(null);
  readonly target2 = input<number | null>(null);
  readonly stopLoss = input<number | null>(null);

  protected readonly fmtNum = num;
  protected readonly levelWord = computed(() => this.direction() === 'bearish' ? 'support' : 'resistance');
  protected readonly oppositeWord = computed(() => this.direction() === 'bearish' ? 'resistance' : 'support');
}
