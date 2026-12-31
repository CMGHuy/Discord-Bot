import {
  ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, signal, untracked, viewChild,
} from '@angular/core';

import { SettingField } from '../../api/models';
import { SystemStore } from '../../stores/system.store';
import { asyncInputs, Async } from '../../ui/async';
import { Button } from '../../ui/button';
import { Hint } from '../../ui/hint';
import { Checkbox, Select, SelectOption, TextInput } from '../../ui/form-controls';
import { dateTime } from '../../ui/format';
import { Icon } from '../../ui/icon';
import { ControlRow, Panel } from '../../ui/layout';
import { edgeFades, revealActive } from '../../ui/scroll-rail';
import { controlOf, groupByControl, settingsCategories } from './settings-grouping';
import { VoiceSettings } from './voice-settings';

/**
 * The settings form — rendered from the schema, with no field list anywhere.
 *
 * `GET /system/settings` ships `config.py`'s `Field` entries together with
 * their values, and this component walks them. **A new setting in
 * `config.py` must appear here with zero frontend change**; that property
 * exists in the Jinja UI and spec v14 Decision 8 forbids losing it. Any
 * `if (key === ...)` added below would quietly end it.
 *
 * The flow is preview → diff → save, in that order and not optional. The
 * diff comes from the same `settings_diff` the save runs, over the same
 * overlay, so what is approved is what is written.
 */
/** v194 A3: what the "restart" mark means. */
export const SETTINGS_RESTART_HINT = 'Restart required to take effect.';

@Component({
  selector: 'sb-settings-tab',
  host: { '(window:resize)': 'measureRail()' },
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, Button, TextInput, Select, Checkbox, ControlRow, Async, Hint, VoiceSettings, Icon],
  template: `
    @if (store.settingsStale()) {
      <!-- Spec v14 Decision 8: warn, do not silently reload. Another
           session saved (or a SIGHUP landed) while there are unsaved edits
           here. Reloading would discard configuration mid-sentence, and it
           is the kind of loss you notice only after pressing save. -->
      <p class="stale-form" role="alert">
        <sb-icon class="glyph" name="risk" title="" />Settings changed elsewhere while you were editing. Your edits are
        untouched — save them, or
        <button sb-button variant="ghost" type="button" (click)="store.discardDraftAndReload()">
          discard and load the newer values
        </button>
      </p>
    }

    <!-- The search/filter bar, the section fields and the save bar are all
         meaningless before the schema has loaded (nothing to search, dirty
         defaults to false against an empty draft), so they -- and
         settingsError, which is this same fetch -- move inside one
         sb-async. "Recent changes" and "Export and import" below stay
         outside: independent data, and a plain download link respectively. -->
    <sb-async
      [loading]="settingsAsync().loading"
      [error]="settingsAsync().error"
      [empty]="settingsAsync().empty"
      [refreshing]="settingsAsync().refreshing" [stale]="settingsAsync().stale" [asOf]="settingsAsync().asOf"
      emptyReason="no-data-yet"
      emptyTitle="No settings loaded"
      emptyWhen="Settings appear here once the server has read its configuration."
      shape="panel" [size]="{ rows: 10 }"
      (retry)="store.loadSettings()"
    >
    <!-- SR56. Over a hundred fields had no way to find one by name. The
         controls sit above the form rather than in the save bar: they change
         what you are looking at, not what you are about to commit. -->
    <sb-control-row class="find" role="search">
      <sb-text-input
        label="Find a setting"
        type="text"
        [value]="store.settingsQuery()"
        (valueChange)="store.setSettingsQuery($event)"
      />
      <!-- topLabel is what lets the checkbox sit beside the labelled search
           input: both now have a label band above a --control-h control band, so
           their boxes land on the same line. -->
      <sb-checkbox
        topLabel="Filter"
        label="Only changed from default"
        [checked]="store.onlyChanged()"
        (checkedChange)="store.setOnlyChanged($event)"
      />
      <span class="found">{{ foundLabel() }}</span>
    </sb-control-row>

    <!-- SR63. settings.html:101-103. The dot has meant this since SR56; the
         legend saying so is what makes it readable without guessing. -->
    <p class="legend"><span class="legend-dot"></span> = changed from default</p>

    @if (!store.visibleSections().length && !store.settingsEmpty()) {
      <p class="no-match" role="status">
        No setting matches. Clear the search or the only-changed filter.
      </p>
    }

    <div class="settings-layout">
    <div class="rail-strip" [class.fade-start]="railFades().start" [class.fade-end]="railFades().end">
    <nav #rail class="category-rail" aria-label="Settings categories" (scroll)="measureRail()">
      @for (category of categories(); track category.id) {
        <button sb-button variant="ghost" type="button"
                [class.active]="activeCategory() === category.id"
                (click)="activeCategory.set(category.id)">
          {{ category.label }} <span>{{ category.keys.length }}</span>
        </button>
      }
    </nav>
    </div>
    <div class="category-content">
    @for (section of categorySections(); track section.name) {
      <sb-panel [heading]="section.name">
        <!-- SR63. settings.html:115. -->
        <span class="field-count">{{ fieldCount(section.fields.length) }}</span>
        @if (section.description) {
          <p class="section-help">{{ section.description }}</p>
        }

        @for (group of groupsOf(section.fields); track group.kind) {
        <div class="fields">
          @for (field of group.fields; track field.key) {
            <div
              class="field"
              [class.changed]="isChanged(field)"
              [class.off-default]="store.differsFromDefault(field)"
            >
              <!-- The label band is empty because each control renders its own
                   label; it exists so all four rows of every cell map onto the
                   parent's four rows, which is what makes the subgrid align. -->
              <span class="band-label"></span>

              <div class="band-control">
              @switch (controlOf(field)) {
                @case ('checkbox') {
                  <sb-checkbox
                    [label]="field.label"
                    [checked]="boolValue(field)"
                    (checkedChange)="store.edit(field, $event)"
                  />
                }
                @case ('select') {
                  <sb-select
                    [label]="field.label"
                    [options]="optionsOf(field)"
                    [value]="textValue(field)"
                    (valueChange)="store.edit(field, $event)"
                  />
                }
                @default {
                  <sb-text-input
                    [label]="field.label"
                    [type]="inputTypeOf(field)"
                    [min]="field.min"
                    [max]="field.max"
                    [step]="field.step"
                    [value]="textValue(field)"
                    (valueChange)="store.edit(field, $event)"
                  />
                }
              }
              </div>

              <!-- Unguarded on purpose: an empty <p> collapses visually but
                   keeps the band count at four, and a missing band would shift
                   every later band of that cell up a row. -->
              <p class="help">{{ field.help }}</p>
              <div class="meta">
                <span class="meta-badges">
                  <span class="key">{{ field.key }}</span>
                  <!-- SR63. settings.html:50. Without it "what was this before I
                       touched it" has no answer on screen -- and the per-field
                       reset SR56 added is far less useful when you cannot see
                       what it will reset TO. -->
                  @if (field.default) {
                    <span class="default-badge" title="Default value">{{ field.default }}</span>
                  }
                  @if (!field.hot_reloadable) {
                    <!-- Named per field rather than only in the diff: it is
                         the difference between a change that takes effect and
                         one that waits for a restart nobody knew to do. -->
                    <span class="restart">restart</span><sb-hint [text]="restartHint" label="About restart" align="left" />
                  }
                  @if (field.sensitive) {
                    <span class="secret">stored value hidden — type to replace</span>
                  }
                </span>
                @if (store.differsFromDefault(field)) {
                  <!-- On its own line, right-aligned: real button chrome
                       (border/background/padding) reads as an action rather
                       than another badge once it is out of .meta-badges' row
                       -- the plain-link style e66c06b introduced was needed
                       only because a full sb-button used to share that row
                       with plain-text badges and towered over them at its
                       own --control-h (32px). Decoupled now, so it can look
                       like a button again without that clash. -->
                  <button
                    sb-button
                    variant="icon"
                    type="button"
                    class="reset"
                    [title]="'Reset to ' + field.default"
                    (click)="store.resetField(field)"
                  >
                    Reset
                  </button>
                }
              </div>
            </div>
          }
        </div>
        }
      </sb-panel>
    }
    </div>
    </div>

    <!-- v195 Phase 4: Discard is the page header's; the bar keeps Preview and Save. -->
    <!-- the save bar --------------------------------------------------- -->

    @if (store.dirty()) {
    <sb-control-row class="bar unsaved" role="status">
      <span class="count">
        {{ store.dirtyKeys().length }} unsaved change{{ store.dirtyKeys().length === 1 ? '' : 's' }}
      </span>

      <sb-control-row class="bar-actions">
        <button
          sb-button
          variant="secondary"
          type="button"
          [loading]="store.previewing()"
          [disabled]="!store.dirty()"
          (click)="store.previewChanges()"
        >
          Preview changes
        </button>
        <button
          sb-button
          variant="primary"
          type="button"
          [loading]="store.saving()"
          [disabled]="!store.awaitingSave()"
          (click)="store.save()"
        >
          Save
        </button>
      </sb-control-row>
    </sb-control-row>
    }

    @if (store.formError(); as message) {
      <!-- The server validates against the schema this form was built from,
           so its message names the field and the bound it broke. Ours would
           be a worse copy. -->
      <p class="form-error" role="alert">{{ message }}</p>
    }

    @if (store.preview(); as diff) {
      <sb-panel heading="Pending changes">
        @if (diff.length) {
          <table class="diff">
            <thead>
              <tr><th>Setting</th><th>Now</th><th>After save</th></tr>
            </thead>
            <tbody>
              @for (row of diff; track row.key) {
                <tr>
                  <td>{{ row.label }}</td>
                  <!-- Already masked on both sides by the server for a
                       sensitive field, so a secret cannot reach the DOM
                       through the diff either. -->
                  <td class="old num">{{ row.old }}</td>
                  <td class="new num">{{ row.new }}</td>
                </tr>
              }
            </tbody>
          </table>
        } @else {
          <!-- Reachable: blank on a field that already has a value counts
               as "no change" server-side, so an edit can diff to nothing. -->
          <p class="none">These edits change nothing on disk.</p>
        }

        @if (store.restartRequired().length) {
          <p class="restart-note">
            <sb-icon class="glyph" name="risk" title="" />Needs a bot restart to take effect:
            {{ store.restartRequired().join(', ') }}
          </p>
        }
      </sb-panel>
    }

    @if (store.saved(); as saved) {
      <p class="saved" role="status">
        Saved {{ saved.diff.length }} change{{ saved.diff.length === 1 ? '' : 's' }}.
        @if (!saved.hot_reload.ok) {
          <!-- The write SUCCEEDED; only the signal telling the bot to
               re-read .env did not, which is routine outside Docker.
               Calling this a failure would tell the user their settings did
               not save when they did. -->
          <span class="hot-reload">
            The bot was not signalled — {{ saved.hot_reload.message }}
          </span>
        }
      </p>
    }
    </sb-async>

    <!-- v227: per-browser voice choices. Outside sb-async on purpose: they
         never touch the /system/settings payload, so they render (and work)
         while it loads or fails. -->
    <sb-voice-settings />

    <!-- audit, export, import ------------------------------------------ -->

    <sb-panel heading="Recent changes">
      @if (store.audit().length) {
        <ul class="audit">
          @for (entry of store.audit(); track entry.ts) {
            <li>
              <span class="audit-ts">{{ fmtDateTime(entry.ts) }}</span>
              <span class="audit-changes">
                @for (change of entry.changes; track change.key) {
                  <span class="audit-change">
                    {{ change.key }}: {{ change.old }} → {{ change.new }}
                  </span>
                }
              </span>
            </li>
          }
        </ul>
      } @else {
        <p class="none">No settings have been changed yet.</p>
      }
    </sb-panel>

    <sb-panel heading="Export and import">
      <p class="section-help">
        The export omits sensitive values entirely rather than masking them,
        so an exported file is safe to copy but cannot restore a credential.
      </p>
      <!-- A plain link, not a fetch: the browser then gets a Save dialog and
           the server's filename, both of which an XHR throws away. -->
      <a class="export sb-hit" [href]="exportUrl" download>Download .env</a>
      <!-- SR63. settings.html:209. The asymmetry is the reason an exported
           file is safe to hand around, and it was nowhere on screen. -->
      <span class="asymmetry">
        Export omits credentials/tokens entirely; import accepts them.
      </span>

      <details class="import">
        <summary class="sb-hit">Import from text or file</summary>
        <!-- SR56's fifth gap row. The file is read in the browser and its
             text goes through the SAME import endpoint as the textarea —
             no upload route, no second parser, and the user can see and
             edit what was read before committing it. -->
        <label class="import-file">
          <span>Choose a .env file</span>
          <input type="file" accept=".env,text/plain" (change)="onImportFile($event)" />
        </label>
        <textarea
          class="import-text"
          rows="6"
          [value]="importText()"
          (input)="importText.set($any($event.target).value)"
          placeholder="KEY=value, one per line — as exported."
        ></textarea>
        <sb-control-row class="import-actions">
          <button
            sb-button
            variant="secondary"
            type="button"
            [loading]="store.importing()"
            [disabled]="!importText().trim()"
            (click)="runImport()"
          >
            Import
          </button>
          @if (store.importMessage(); as message) {
            <span class="import-message">{{ message }}</span>
          }
        </sb-control-row>
      </details>
    </sb-panel>
  `,
  styleUrl: './settings-tab.component.scss',
})
export class SettingsTab {
  protected readonly restartHint = SETTINGS_RESTART_HINT;
  protected readonly store = inject(SystemStore);

  /** Settings is a fixed schema -- once loaded it is never meaningfully
   *  "empty" -- so isEmpty always reports false and this sb-async exists
   *  only for the loading skeleton and the error/stale display. */
  protected readonly settingsAsync = computed(() =>
    asyncInputs(
      { data: this.store.settings, loading: this.store.settingsLoading, error: this.store.settingsError },
      { isEmpty: () => false },
    ),
  );

  /** Through the store, not by injecting `ApiClient`: components read
   *  stores, and one exception is how "the component can fetch" starts. */
  protected readonly exportUrl = this.store.exportUrl();

  protected readonly importText = signal('');
  protected readonly activeCategory = signal<string | null>(null);
  private readonly rail = viewChild<ElementRef<HTMLElement>>('rail');
  protected readonly railFades = signal({ start: false, end: false });

  constructor() {
    // v179 §6b.5: the rail only exists once settings have loaded (it sits
    // inside the sb-async body), hence the optional viewChild. Reveal the
    // chosen category and re-measure after every render that changed it.
    afterRenderEffect(() => {
      this.activeCategory();
      this.categories();
      const rail = this.rail()?.nativeElement;
      if (!rail) return;
      untracked(() => {
        revealActive(rail, rail.querySelector('button.active'));
        this.measureRail();
      });
    });
  }

  protected measureRail(): void {
    const rail = this.rail()?.nativeElement;
    if (rail) this.railFades.set(edgeFades(rail));
  }

  protected readonly categories = computed(() => settingsCategories(this.store.visibleSections()));
  protected readonly categorySections = computed(() => {
    const categories = this.categories();
    // Search is deliberately cross-category: filtering the result through
    // the selected rail item would make a setting disappear merely because
    // the reader did not first guess its category.
    if (this.store.settingsQuery().trim() || this.store.onlyChanged()) {
      return this.store.visibleSections();
    }
    const active = this.activeCategory() ?? categories[0]?.id ?? null;
    return this.store.visibleSections().filter((section) =>
      categories.find((category) => category.id === active)?.label === section.name,
    );
  });

  protected readonly fmtDateTime = dateTime;

  /** Which control a field gets, and a section's fields partitioned by it.
   *  Both live in `settings-grouping.ts` so they are pure functions with
   *  their own tests rather than methods on a 585-line component. */
  protected readonly groupsOf = groupByControl;
  protected readonly controlOf = controlOf;

  protected inputTypeOf(field: SettingField): 'text' | 'number' | 'password' {
    if (field.sensitive || field.type === 'password') return 'password';
    return field.type === 'number' || field.type === 'float' ? 'number' : 'text';
  }

  /** The server ships `[{value, label}]`, typed `unknown[]` because the
   *  shape is `config.py`'s to decide. Narrowed here rather than trusted, so
   *  a changed shape renders nothing instead of `[object Object]`. */
  protected optionsOf(field: SettingField): SelectOption[] {
    return field.options
      .filter((option): option is Record<string, unknown> =>
        typeof option === 'object' && option !== null,
      )
      .map((option) => ({
        value: String(option['value'] ?? ''),
        label: String(option['label'] ?? option['value'] ?? ''),
      }));
  }

  protected textValue(field: SettingField): string {
    const value = this.store.currentValue(field);
    return typeof value === 'boolean' ? String(value) : value;
  }

  protected boolValue(field: SettingField): boolean {
    return this.store.currentValue(field) === true;
  }

  /** Edited in THIS draft — deliberately a different question from
   *  `store.differsFromDefault`, which asks whether the value is away from
   *  the code default. Both are shown, by different marks. */
  protected isChanged(field: SettingField): boolean {
    return field.key in this.store.draft();
  }

  /** How much of the form the current filters are showing. Worth stating:
   *  "3 of 118" is the difference between a narrow search and a filter that
   *  has accidentally hidden the setting being looked for. */
  protected readonly foundLabel = computed(() => {
    const shown = this.store.visibleFields().length;
    const total = this.store.fields().length;
    return shown === total ? `${total} settings` : `${shown} of ${total}`;
  });

  /** SR63. settings.html:115 -- pluralised, because "1 fields" is the kind
   *  of detail that makes a page look unfinished. */
  protected fieldCount(n: number): string {
    return `${n} field${n === 1 ? '' : 's'}`;
  }

  protected runImport(): void {
    this.store.importSettings(this.importText());
    this.importText.set('');
  }

  /**
   * SR56 — read a chosen `.env` into the textarea rather than importing it
   * straight away.
   *
   * Deliberately NOT a one-click import: this endpoint rewrites the whole
   * configuration, and a mis-clicked file would do it silently. Landing the
   * contents in the box means the same Import button, the same preview, and
   * a chance to see what is about to be applied.
   */
  protected onImportFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    file.text().then((text) => this.importText.set(text));
    // Cleared so choosing the SAME file again still fires a change event.
    input.value = '';
  }
}
