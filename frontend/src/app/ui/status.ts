import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { ABSENT } from './format';
export type StatusShape = 'pending' | 'active' | 'partial' | 'closed' | 'unknown';
const SHAPES: Record<string, StatusShape> = { PENDING: 'pending', ACTIVE: 'active', PARTIAL: 'partial', CLOSED: 'closed' };
@Component({ selector: 'sb-status', changeDetection: ChangeDetectionStrategy.OnPush, template: `<span class="status" [class]="shape()">@if (shape() !== 'unknown') { <span class="marker" aria-hidden="true"></span> }<span class="word">{{ word() }}</span></span>`, styleUrl: './status.component.scss' })
export class Status { readonly status = input.required<string | null>(); readonly label = input<string | null>(null); protected readonly shape = computed<StatusShape>(() => SHAPES[(this.status() ?? '').trim().toUpperCase()] ?? 'unknown'); protected readonly word = computed(() => { const label = this.label(); if (label) return label; const raw = (this.status() ?? '').trim(); return raw ? raw.charAt(0).toUpperCase() + raw.slice(1).toLowerCase() : ABSENT; }); }
