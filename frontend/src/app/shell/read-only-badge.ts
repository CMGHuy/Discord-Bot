import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

/**
 * The viewer's read-only label in the top bar (v207). Presentation only: a
 * non-interactive label, not a link or a control, so it takes no focus stop
 * and needs no 44px target.
 *
 * `compact` shortens the visible text to "Read-only": the shell sets it below
 * 1920px, where the bar has no room for a name (v277 §3.1); from there the
 * name shows, truncated past 16rem. Below 1024px the shell shows a lock on the
 * profile button instead. The full sentence stays in `title` and in a visually hidden span.
 */
@Component({
  selector: 'sb-read-only-badge',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<span class="badge" [attr.title]="spoken()"><span aria-hidden="true">{{ visible() }}</span><span class="sr-only">{{ spoken() }}</span></span>`,
  styleUrl: './read-only-badge.component.scss',
})
export class ReadOnlyBadge {
  readonly username = input.required<string>();
  readonly compact = input(false);

  protected readonly visible = computed(() => (this.compact() ? 'Read-only' : `Read-only · ${this.username()}`));
  protected readonly spoken = computed(() => `Read-only account, signed in as ${this.username()}`);
}
