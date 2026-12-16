import { ChangeDetectionStrategy, Component, inject } from '@angular/core';

import { SessionStore } from '../../stores/session.store';
import { Button } from '../../ui/button';
import { CreditPage } from './credit';
import { CREDIT_PATH } from './credit-path';

/**
 * v275 (spec v274 B1): the logged-out frame around the Credit page.
 *
 * `App` renders this instead of the login form when an anonymous visitor is
 * on `/credit`. It holds the wordmark, **Sign in** and the same `CreditPage`
 * the shell routes to, in public mode -- and nothing else: no tape, dock,
 * banners, chips, toasts, palette or router outlet, so no authenticated
 * poll or event stream starts for a visitor with no session. The wordmark is
 * a paragraph, never a heading: `sb-page` draws the page's one heading.
 */
@Component({
  selector: 'sb-public-credit',
  imports: [Button, CreditPage],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './public-credit.component.scss',
  template: `
    <div class="public">
      <header class="public-bar">
        <p class="public-brand"><span>Bomeo</span>&ngsp;<span>Capital</span></p>
        <button sb-button variant="primary" type="button" data-testid="public-sign-in" (click)="signIn()">
          Sign in
        </button>
      </header>
      <main class="public-main">
        <sb-credit-page mode="public" />
      </main>
    </div>
  `,
})
export class PublicCredit {
  private readonly session = inject(SessionStore);

  protected signIn(): void {
    this.session.beginSignIn(CREDIT_PATH);
  }
}
