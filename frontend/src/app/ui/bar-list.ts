import { ChangeDetectionStrategy, Component, computed, input, signal } from '@angular/core';
import { SVG_CHART_TOKENS } from './chart/chart-theme';
import { ABSENT } from './format';
import { ChartTooltip, HoverState, hoverPosition } from './chart-tooltip';

export interface BarRow { label: string; value: number | null; n?: number | null; withheld?: boolean; }
export type BarListMode = 'signed' | 'rate';
type Tone = 'pos' | 'neg' | 'above' | 'below';
interface Drawn extends BarRow { text: string; left: number; width: number; tone: Tone; }

/* v179 §3.3: below a 26rem CONTAINER the item is two lines -- label, value and
 * n= on the first, the bar on the second. 26rem is the list's own minimum
 * (9rem label + 5rem value + 4.5rem n + gaps + a readable bar), measured on
 * the panel it sits in, so it is a container size, not one of BREAKPOINTS'
 * viewport widths. The old @media (max-width: 639px) squeeze overflowed every
 * phone panel and is gone. */
@Component({selector:'sb-bar-list',changeDetection:ChangeDetectionStrategy.OnPush,host:{'[style.--chart-stroke-thin]':'chartStrokeThin'},imports:[ChartTooltip],template:`<div class="host" #host><ul>@for(row of drawn();track row.label){<li class="sb-hit" tabindex="0" (pointermove)="show($event,row,host)" (focus)="show($event,row,host)" (pointerleave)="hover.set(null)" (blur)="hover.set(null)" [class.withheld]="row.withheld"><span class="label" [title]="row.label">{{row.label}}</span><span class="track" aria-hidden="true">@if(mode()==='signed'){<span class="axis"></span>}@if(mode()==='rate'&&reference()!==null){<span class="ref" [style.left.%]="clamp(reference()!)"></span>}@if(row.width>0){<span class="fill" [attr.data-tone]="row.tone" [style.left.%]="row.left" [style.width.%]="row.width"></span>}</span><span class="value num">{{row.text}}</span><span class="n num">{{nText(row)}}</span></li>}</ul><sb-chart-tooltip [state]="hover()" [hostWidth]="host.clientWidth"/></div>`,styleUrl: './bar-list.component.scss'})
export class BarList {
  protected readonly chartStrokeThin = SVG_CHART_TOKENS.strokeWidthThin;
 readonly rows=input.required<readonly BarRow[]>(); readonly mode=input<BarListMode>('signed'); readonly format=input.required<(value:number)=>string>(); readonly max=input<number|null>(null); readonly reference=input<number|null>(null); readonly withheldFloor=input<number|null>(null);
 protected readonly hover=signal<HoverState|null>(null);
 private readonly ceiling=computed(()=>{const x=this.max();if(x!==null&&x>0)return x;const a=this.rows().map(r=>r.value).filter((v):v is number=>typeof v==='number'&&Number.isFinite(v)).map(Math.abs);return a.length?Math.max(...a)||1:1;});
 protected readonly drawn=computed<Drawn[]>(()=>this.rows().map(row=>{const v=row.value,usable=!row.withheld&&typeof v==='number'&&Number.isFinite(v),text=usable?this.format()(v):ABSENT;if(!usable||v===0)return {...row,text,left:0,width:0,tone:'pos' as Tone};if(this.mode()==='rate'){const width=this.clamp(v),ref=this.reference();return {...row,text,left:0,width,tone:(ref===null||v>=ref?'above':'below')as Tone};}const half=Math.min(50,Math.abs(v)/this.ceiling()*50);return v>0?{...row,text,left:50,width:half,tone:'pos'as Tone}:{...row,text,left:50-half,width:half,tone:'neg'as Tone};}));
 protected clamp(value:number){return Math.min(100,Math.max(0,value));} protected nText(row:Drawn){if(row.n===null||row.n===undefined)return '';const floor=this.withheldFloor();return row.withheld&&floor!==null?`n=${row.n} · <${floor}`:`n=${row.n}`;}
 protected show(event:PointerEvent|FocusEvent,row:Drawn,host:HTMLElement){this.hover.set({...hoverPosition(event,host),title:row.label,rows:[{label:row.label,value:row.text},{label:'trades',value:this.nText(row)}]})}
}
