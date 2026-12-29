import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { Icon } from './icon';

/**
 * How a chip is coloured: one of the five quality bands, or neutral.
 *
 * `q1`…`q5` rather than `high`/`mid`/`low` because the ramp has five steps
 * now and the names must not imply three. They map to `--quality-1`…`5`
 * positionally, which is what lets a component pick a band by number instead
 * of string-building a token name — `var(--quality-9)` resolves to nothing and
 * renders invisible text.
 *
 * v80 D4 adds `good`, `warn` and `info`: states that are judgements but not
 * quality levels (a gate passed, a stale feed, a note). v277 §2.5: they colour
 * their words on the hairline, as a quality band does; the word tells them apart.
 *
 * v86 adds `bad` and `muted` for the cohort verdict chip: `bad` is `good`'s
 * negative mirror (the loss/danger colour, tinted the same way) for a cohort
 * that has been closing poorly; `muted` is dimmer than `neutral` (which
 * still reads as an ordinary category tag, like a horizon) for "no opinion
 * yet" -- COHORT_UNKNOWN must not look like a judgement call in either
 * direction.
 */
export type ChipTone =
  | 'neutral'
  | 'good'
  | 'warn'
  | 'info'
  | 'bad'
  | 'muted'
  | 'q1'
  | 'q2'
  | 'q3'
  | 'q4'
  | 'q5';

/**
 * Maps a confidence level (1–5) or a tier (`A`/`B`/`C`) onto the quality ramp
 * — spec v18 Decision 2.
 *
 * This function exists so the mapping is in exactly one place.
 *
 * **These chips used to be greyscale on purpose** (spec v20 Decision 3): the
 * old rule was that green means money and nothing else, so quality could not
 * be coloured without green meaning two things in adjacent columns. v18
 * replaces that with *one colour, one valence* — green means good in every
 * domain — which is what makes the ramp legitimate here. It is also the whole
 * reason the confidence column was asked for back: a greyscale ramp is not
 * scannable down a column, which is the only way this field is ever read.
 *
 * Confidence maps straight through, `Lv1`→`q1` … `Lv5`→`q5`. Tier is a
 * three-step scale onto the same five-step ramp: `A`→`q5` (good), `B`→`q3`
 * (neutral), `C`→`q2` (caution). `C` is amber rather than red because a weak
 * tier is a caution, not a loss — that much of the old reasoning survives.
 */
export function qualityTone(value: number | string | null | undefined): ChipTone {
  if (value === null || value === undefined || value === '') return 'neutral';

  if (typeof value === 'number') {
    if (!Number.isFinite(value)) return 'neutral';
    const band = Math.round(value);
    if (band < 1 || band > 5) return 'neutral';
    return `q${band}` as ChipTone;
  }

  switch (value.trim().toUpperCase()) {
    case 'A':
      return 'q5';
    case 'B':
      return 'q3';
    case 'C':
      return 'q2';
    default:
      return 'neutral';
  }
}

/**
 * A small labelled tag — tier, horizon, confidence.
 *
 * Deliberately toneless by default: a horizon is not a judgement and does not
 * earn a colour. Use `qualityTone()` for the two that are judgements.
 *
 * Mono, in the case its label is typed (v277 §1.3: normal case everywhere),
 * so a quality level reads `Lv4` and an acronym reads as its caller typed it.
 *
 * v277 §2.5: a status tag. One hairline frame (--border-strong) and the
 * --radius-sm corner; a tone colours the words and nothing else, so no chip
 * is tinted. With no tone it is the neutral tag.
 *
 * A `warn` chip leads with the warning glyph (v277 §1.2), so a caller types
 * only the words.
 */
@Component({
  selector: 'sb-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `<span class="chip" [class]="tone()">@if (tone() === 'warn') {<sb-icon class="glyph" name="risk" title="" />}{{ label() }}</span>`,
  styleUrl: './chip.component.scss',
})
export class Chip {
  readonly label = input.required<string>();
  readonly tone = input<ChipTone>('neutral');
}

/**
 * Convenience over `Chip` for the two fields that carry a quality judgement,
 * so no call site has to remember to pass the tone.
 */
@Component({
  selector: 'sb-quality-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Chip],
  template: `<sb-chip [label]="label()" [tone]="tone()" />`,
})
export class QualityChip {
  /** A confidence level (1–5) or a tier (`A`/`B`/`C`). */
  readonly value = input.required<number | string | null>();
  /** Shown instead of the raw value — `Lv4`, `Tier B`. Defaults to the value. */
  readonly label = input.required<string>();

  protected readonly tone = computed(() => qualityTone(this.value()));
}
