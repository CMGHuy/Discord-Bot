import { ComponentFixture } from '@angular/core/testing';

/** The confirm button of the topmost open sb-confirm-dialog under `root`
 *  (a page, a host element, or the dialog itself). */
export function confirmButton(root: ParentNode): HTMLButtonElement {
  const found = [...root.querySelectorAll<HTMLButtonElement>('sb-confirm-dialog dialog[open] button.confirm')].at(-1);
  if (!found) throw new Error('confirmButton: no open sb-confirm-dialog under this root');
  return found;
}

/** v254 §2: confirm a [requireHold]="true" dialog the keyboard way -- two
 *  activations (click detail 0) within ARM_MS. Throws when the first press
 *  does not arm, so a spec cannot silently pass against a no-hold site. */
export function confirmTwoStep(root: ParentNode, fixture: ComponentFixture<unknown>): void {
  const press = () => {
    confirmButton(root).dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 0 }));
    fixture.detectChanges();
  };
  press();
  if (!confirmButton(root).classList.contains('armed')) {
    throw new Error('confirmTwoStep: the first press did not arm -- is [requireHold] true here?');
  }
  press();
}

// A tag runs to the first ">" outside a quoted attribute value (an event
// binding may hold "a > b"). Same shape as V254-1's census regex. The opener
// is written "[<]" so this file does not match its own gate.
const CONFIRM_TAG = /[<]sb-confirm-dialog\b((?:[^>"']|"[^"]*"|'[^']*')*)>/g;
const HOLD_BINDING = /\[requireHold\]\s*=/;

/** v254 §2: one "<name>:<line>" per sb-confirm-dialog tag in `source` that
 *  carries no [requireHold] binding; the line is where the tag opens. */
export function confirmTagsMissingHold(name: string, source: string): string[] {
  return [...source.matchAll(CONFIRM_TAG)]
    .filter((match) => !HOLD_BINDING.test(match[1]))
    .map((match) => `${name}:${source.slice(0, match.index).split('\n').length}`);
}
