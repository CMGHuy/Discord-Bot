import { fixed } from './format';
import {ChangeDetectionStrategy,Component,DestroyRef,ElementRef,Signal,computed,inject,input,signal,viewChild} from '@angular/core';import {ViewportService} from './breakpoints';import {tokenPx} from './chart/chart-frame';import {chartWidth} from './chart/chart-width';import {TICK_GAP_X,lineChartTicks,tickLabels} from './chart/svg-axis';import {ChartTooltip,HoverState,hoverPosition} from './chart-tooltip';
/** `figure` is a second-line number that belongs to the name, such as an IQR. */
export interface StripGroup {label:string;figure?:string;values:readonly number[];tone?:'pos'|'neg'|'accent'} export function median(values:readonly number[]):number|null{if(!values.length)return null;const s=[...values].sort((a,b)=>a-b),m=s.length>>1;return s.length%2?s[m]:(s[m-1]+s[m])/2} const W=320,ROW=34,PAD=8,AXIS_H=22,END_ROOM=20,ROW_GAP=8;
/** The label column: fixed on a phone; from `sm` up it fits its two lines, within these bounds. */
const PHONE_LABEL_W = 110, LABEL_MIN_W = 160, LABEL_MAX_W = 240, LABEL_GAP = 6;
/** --text-micro at the 100% text size; an average character's width and a line's height, in em. */
const BASE_PX = 12.5, CHAR_EM = .52, LINE_EM = 1.12;
/** Cuts a word longer than a line into line-sized chunks, so none of it is lost. */
function chunks(word: string, max: number): string[] {
  return word.match(new RegExp(`.{1,${max}}`, 'g')) ?? [];
}
/** Packs `parts` into lines of `max` characters, joined by `joiner` where two share a line. */
function pack(parts: readonly string[], joiner: string, max: number): string[] {
  const lines: string[] = [];
  for (const part of parts) {
    const last = lines.at(-1);
    const joined = last === undefined ? part : `${last}${joiner}${part}`;
    if (last !== undefined && joined.length <= max) lines[lines.length - 1] = joined;
    else lines.push(...(part.length <= max ? [part] : pack(part.split(' ').flatMap((w) => chunks(w, max)), ' ', max)));
  }
  return lines;
}
/** A text token in px, read again whenever the Text size control restyles `<html>`. */
function liveTokenPx(name: string, fallback: number): Signal<number> {
  const size = signal(tokenPx(name, fallback));
  const observer = new MutationObserver(() => size.set(tokenPx(name, fallback)));
  observer.observe(document.documentElement, { attributes: true });
  inject(DestroyRef).onDestroy(() => observer.disconnect());
  return size;
}
@Component({selector:'sb-strip-plot',changeDetection:ChangeDetectionStrategy.OnPush,imports:[ChartTooltip],template:`<div class="host" #host><svg [attr.viewBox]="'0 0 '+w()+' '+height()" width="100%" [attr.height]="height()" role="img" [attr.aria-label]="summary()">@for(g of rows();track g.label;let i=$index){@for(line of g.lines;track $index;let k=$index){<text [attr.class]="line.kind" [attr.x]="labelW()-6" [attr.y]="i*rowH()+lineH()*(k+1)" text-anchor="end">{{line.text}}</text>}<line class="base" [attr.x1]="labelW()"[attr.x2]="w()-pad" [attr.y1]="i*rowH()+mid()" [attr.y2]="i*rowH()+mid()"/>@for(v of g.values;track $index;let j=$index){<line class="tick" [attr.data-tone]="g.tone??'accent'" [attr.x1]="x(v)" [attr.x2]="x(v)" [attr.y1]="i*rowH()+mid()-8+jitter(j)" [attr.y2]="i*rowH()+mid()+8+jitter(j)" tabindex="0" (pointermove)="show($event,g.title,v,host)" (focus)="show($event,g.title,v,host)" (pointerleave)="hover.set(null)" (blur)="hover.set(null)"/>}@if(g.median!==null){<line class="median" [attr.x1]="x(g.median)" [attr.x2]="x(g.median)" [attr.y1]="i*rowH()+mid()-14" [attr.y2]="i*rowH()+mid()+14"/>}}<line class="base" [attr.x1]="labelW()" [attr.x2]="w()-pad" [attr.y1]="rowsHeight()" [attr.y2]="rowsHeight()"/><text class="unit" [attr.x]="labelW()-6"[attr.y]="rowsHeight()+16" text-anchor="end">{{unit()}}</text>@for(t of ticks();track t.value){<text class="axis-tick" [attr.x]="x(t.value)" [attr.y]="rowsHeight()+16" [attr.text-anchor]="t.anchor">{{t.label}}</text>}</svg><sb-chart-tooltip [state]="hover()" [hostWidth]="host.clientWidth"/></div>`,styleUrl: './strip-plot.component.scss'}) export class StripPlot{readonly groups=input.required<readonly StripGroup[]>();
  /** The words drawn on the axis. */
  readonly unit=input.required<string>();readonly suffix=input('d');readonly format=input<(v:number)=>string>((v)=>fixed(v, 2));private readonly hostRef=viewChild<ElementRef<HTMLElement>>('host');protected readonly w=chartWidth(()=>this.hostRef()?.nativeElement,W);protected readonly pad=PAD;protected readonly hover=signal<HoverState|null>(null);
  private readonly viewport = inject(ViewportService);
  private readonly fontPx = liveTokenPx('--text-micro', BASE_PX);
  protected readonly lineH = computed(() => Math.ceil(this.fontPx() * LINE_EM - 1e-9));
  /** `sm` (640px) and up: there is no 768px step, and this is the nearest one. */
  private readonly wide = computed(() => this.viewport.viewport() !== 'xs');
  private readonly entries = computed(() => this.groups().map((g) => this.entry(g)));
  protected readonly labelW = computed(() => (this.wide() ? this.wideLabelW() : PHONE_LABEL_W));
  /** Wide enough for the longest name or figures line, never more than half of a narrow chart. */
  private wideLabelW(): number {
    const scale = this.fontPx() / BASE_PX;
    const longest = Math.max(0, ...this.entries().flatMap((e) => [e.group.label.length, e.shown.join(' · ').length]));
    const need = Math.ceil(longest * this.fontPx() * CHAR_EM) + LABEL_GAP;
    return Math.min(Math.max(need, LABEL_MIN_W * scale), LABEL_MAX_W * scale, Math.max(PHONE_LABEL_W, this.w() / 2));
  }
  /** Every row is as tall as the one with the most label lines, so the strips stay evenly spaced. */
  protected readonly rowH = computed(() => Math.max(ROW, ...this.rows().map((g) => g.lines.length * this.lineH() + ROW_GAP)));
  /** The strip's own centre line, measured from its row's top. */
  protected readonly mid = computed(() => this.rowH() / 2 + 3);
  protected readonly summary = computed(() => ['Distribution by group', this.rows().map((g) => g.full).join('; ')].filter(Boolean).join('. '));
  protected readonly rowsHeight=computed(()=>Math.max(1,this.groups().length)*this.rowH()+6);protected readonly height=computed(()=>this.rowsHeight()+AXIS_H);private readonly max=computed(()=>Math.max(.01,...this.groups().flatMap(g=>g.values)));protected x(v:number){return this.labelW()+v/this.max()*(this.w()-this.labelW()-PAD)}
  protected readonly ticks = computed(() => {
    // Never a step under 0.01: tickLabels stops at two decimals, so finer ticks would repeat a label.
    const count = Math.min(Math.floor((this.w() - this.labelW() - PAD) / TICK_GAP_X), Math.floor(this.max() * 100));
    const values = lineChartTicks(0, this.max(), count);
    const labels = tickLabels(values);
    return values.map((value, i) => ({ value, label: labels[i], anchor: this.anchor(this.x(value)) }));
  });
  /** A tick by either end of the axis starts or ends there, clear of the unit and the box's edge. */
  private anchor(x: number): 'start' | 'middle' | 'end' {
    if (x < this.labelW() + END_ROOM) return 'start';
    return x > this.w() - PAD - END_ROOM ? 'end' : 'middle';
  }
  protected jitter(j:number){return(j*7)%9-4}
  protected readonly rows = computed(() => {
    const max = Math.floor((this.labelW() - LABEL_GAP) / (this.fontPx() * CHAR_EM));
    return this.entries().map((e) => this.row(e, max));
  });
  /** A group's figures: `full` for assistive tech, `shown` for the drawing. */
  private entry(g: StripGroup) {
    const mid = median(g.values);
    const figures = (suffix: string) =>
      [g.figure, `N=${g.values.length}`, mid === null ? '' : `median ${this.format()(mid)}${suffix}`]
        .filter((f): f is string => !!f);
    // From `sm` up a unit spelled as a word (" sessions") is left to the axis, which names it.
    const suffix = this.suffix();
    return { group: g, median: mid, full: figures(suffix), shown: figures(this.wide() && suffix.startsWith(' ') ? '' : suffix) };
  }
  /** A group with its label lines: the name first, then its figures, wrapped to the column. */
  private row({ group: g, median: mid, full, shown }: ReturnType<StripPlot['entry']>, max: number) {
    const lines = [
      ...pack([g.label], ' ', max).map((text) => ({ text, kind: 'label' })),
      ...pack(shown, ' · ', max).map((text) => ({ text, kind: 'sub' })),
    ];
    return { ...g, median: mid, lines, title: g.figure ? `${g.label} (${g.figure})` : g.label, full: [g.label, ...full].join(', ') };
  }
  protected show(e:PointerEvent|FocusEvent,g:string,v:number,h:HTMLElement){this.hover.set({...hoverPosition(e,h),title:g,rows:[{label:'held',value:`${this.format()(v)}${this.suffix()}`}]})}}
