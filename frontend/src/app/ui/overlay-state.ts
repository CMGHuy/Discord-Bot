import { Injectable, signal } from '@angular/core';

/**
 * What one overlay needs to know about another (spec v254 §4). The phone
 * sheet sets `sheetDragging` while the finger pulls it down; the toast host
 * hides while it is true, so a toast never sits on the sheet being dragged.
 */
@Injectable({ providedIn: 'root' })
export class OverlayStateService {
  readonly sheetDragging = signal(false);
}
