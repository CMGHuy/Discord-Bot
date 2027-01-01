import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { beforeEach, describe, expect, it } from 'vitest';

import { componentCss } from '../ui/testing/component-css';
import { ProfileMenu } from './profile-menu';

describe('ProfileMenu', () => {
  let fixture: ComponentFixture<ProfileMenu>;
  let el: HTMLElement;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(ProfileMenu);
    fixture.detectChanges();
    el = fixture.nativeElement as HTMLElement;
  });

  const trigger = () => el.querySelector('.avatar') as HTMLButtonElement;
  const menu = () => el.querySelector('[role=menu]');

  function openMenu() {
    trigger().click();
    fixture.detectChanges();
  }

  it('marks its host while the menu is open, so the top bar can rise over the toasts', () => {
    expect(el.classList).not.toContain('menu-open');
    openMenu();
    expect(el.classList).toContain('menu-open');
    openMenu();
    expect(el.classList).not.toContain('menu-open');
  });

  it('opens on the avatar', () => {
    expect(menu()).toBeNull();
    openMenu();
    expect(menu()).not.toBeNull();
    expect(trigger().getAttribute('aria-expanded')).toBe('true');
  });

  it('draws its menu-item icons at 20px, the list size (v240 §4)', () => {
    openMenu();
    // Text size and Sign out: the two menu items that carry an icon.
    const svgs = [...el.querySelectorAll('[role=menuitem] > sb-icon svg')];
    expect(svgs).toHaveLength(2);
    for (const svg of svgs) {
      expect(svg.getAttribute('width')).toBe('20');
      expect(svg.getAttribute('height')).toBe('20');
    }
  });

  it('closes on Escape', () => {
    openMenu();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    fixture.detectChanges();
    expect(menu()).toBeNull();
  });

  it('closes on a click outside', () => {
    openMenu();
    document.body.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    fixture.detectChanges();
    expect(menu()).toBeNull();
  });

  it('stays open when the click is inside it', () => {
    // The document listener sees every click; without a containment check it
    // would close the menu the moment someone reached for an item.
    openMenu();
    (menu() as HTMLElement).dispatchEvent(new MouseEvent('click', { bubbles: true }));
    fixture.detectChanges();
    expect(menu()).not.toBeNull();
  });

  it('emits signedOut from the menu item', () => {
    const emitted: unknown[] = [];
    fixture.componentInstance.signedOut.subscribe(() => emitted.push(true));
    openMenu();
    const signOut = Array.from(el.querySelectorAll<HTMLButtonElement>('[role=menuitem]'))
      .find((b) => b.textContent?.includes('Sign out'))!;
    signOut.click();
    fixture.detectChanges();
    expect(emitted).toHaveLength(1);
    expect(menu()).toBeNull();
  });

  it('returns focus to the trigger when it closes', () => {
    // A menu that closes leaving focus on a now-removed item strands a
    // keyboard user at the top of the document.
    openMenu();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    fixture.detectChanges();
    expect(document.activeElement).toBe(trigger());
  });

  it('offers the text-size control inside the menu and emits on click', () => {
    const f = TestBed.createComponent(ProfileMenu);
    f.componentRef.setInput('zoom', 110);
    f.detectChanges();

    const menuEl = f.nativeElement as HTMLElement;
    // Closed, the control is not in the DOM at all.
    expect(menuEl.querySelector('.zoom')).toBeNull();

    menuEl.querySelector<HTMLButtonElement>('.avatar')!.click();
    f.detectChanges();

    const zoom = menuEl.querySelector<HTMLButtonElement>('.zoom')!;
    expect(zoom.textContent?.trim()).toBe('Aa 110%');

    let cycled = 0;
    f.componentInstance.zoomCycled.subscribe(() => (cycled += 1));
    zoom.click();
    expect(cycled).toBe(1);
  });

  describe('no Motion control (v253 §1.1)', () => {
    it('renders no Motion row, label or control: Density and Theme are the only rows', () => {
      openMenu();
      expect(el.querySelector('.motion-row')).toBeNull();
      expect(el.querySelector('sb-segmented.motion-control')).toBeNull();
      const labels = [...el.querySelectorAll('.menu-label')].map((n) => n.textContent!.trim());
      expect(labels).toEqual(['Density', 'Theme']);
      const groups = [...el.querySelectorAll('sb-segmented [role=group]')].map((g) => g.getAttribute('aria-label'));
      expect(groups).toEqual(['Density', 'Theme']);
    });

    it('has no motion input or output any more', () => {
      const menu = fixture.componentInstance as unknown as Record<string, unknown>;
      expect(menu['motion']).toBeUndefined();
      expect(menu['motionChanged']).toBeUndefined();
      expect(menu['onMotion']).toBeUndefined();
    });

    it('carries no motion selector in its stylesheet and no motion import in its class', () => {
      expect(componentCss('app/shell/profile-menu.ts')).not.toMatch(/\.motion-(row|control)/);
      const source = readFileSync(join(process.cwd(), 'src/app/shell/profile-menu.ts'), 'utf8');
      expect(source).not.toMatch(/MotionMode|parseMotion|MOTION_OPTIONS|motion\.service/);
    });
  });

  describe('Density control (v195 §1.4)', () => {
    const control = () => el.querySelector('sb-segmented.density-control');
    const segments = () =>
      Array.from(el.querySelectorAll<HTMLButtonElement>('sb-segmented.density-control .segment'));

    it('offers Dense and Comfortable under the label "Density"', () => {
      openMenu();
      expect(control()!.querySelector('[role=group]')!.getAttribute('aria-label')).toBe('Density');
      expect(segments().map((b) => b.textContent!.trim())).toEqual(['Dense', 'Comfortable']);
    });

    it('defaults to Dense and marks the density it is given', () => {
      openMenu();
      expect(segments().find((b) => b.getAttribute('aria-pressed') === 'true')!.textContent!.trim()).toBe('Dense');
      fixture.componentRef.setInput('density', 'comfortable');
      fixture.detectChanges();
      expect(segments().find((b) => b.getAttribute('aria-pressed') === 'true')!.textContent!.trim()).toBe('Comfortable');
    });

    it('emits the chosen density and keeps the menu open', () => {
      const chosen: string[] = [];
      fixture.componentInstance.densityChanged.subscribe((density) => chosen.push(density));
      openMenu();
      segments()[1].click();
      fixture.detectChanges();
      expect(chosen).toEqual(['comfortable']);
      expect(menu()).not.toBeNull();
    });

    it('says the touch rules win, so a phone or tablet user is not left guessing', () => {
      openMenu();
      expect(el.querySelector('.density-row .menu-note')!.textContent!.trim())
        .toBe('Desktop only: touch screens keep 44px rows.');
    });
  });

  describe('Theme control (v225)', () => {
    const control = () => el.querySelector('sb-segmented.theme-control');
    const segments = () =>
      Array.from(el.querySelectorAll<HTMLButtonElement>('sb-segmented.theme-control .segment'));
    const pressed = () =>
      segments().find((b) => b.getAttribute('aria-pressed') === 'true')!.textContent!.trim();

    it('offers Trading desk and Dark blue under the label "Theme", the default first', () => {
      openMenu();
      expect(control()!.querySelector('[role=group]')!.getAttribute('aria-label')).toBe('Theme');
      expect(el.querySelector('.theme-row .menu-label')!.textContent!.trim()).toBe('Theme');
      expect(segments().map((b) => b.textContent!.trim())).toEqual(['Trading desk', 'Dark blue']);
    });

    it('sits under Density and directly above Sign out', () => {
      openMenu();
      const row = el.querySelector('.theme-row')!;
      expect(row.previousElementSibling!.classList.contains('density-row')).toBe(true);
      expect(row.nextElementSibling!.textContent).toContain('Sign out');
    });

    it('defaults to Trading desk and marks the theme it is given', () => {
      openMenu();
      expect(pressed()).toBe('Trading desk');
      fixture.componentRef.setInput('theme', 'navy');
      fixture.detectChanges();
      expect(pressed()).toBe('Dark blue');
    });

    it('emits the chosen theme and keeps the menu open', () => {
      const chosen: string[] = [];
      fixture.componentInstance.themeChanged.subscribe((theme) => chosen.push(theme));
      openMenu();
      segments()[1].click();
      fixture.detectChanges();
      segments()[0].click();
      fixture.detectChanges();
      expect(chosen).toEqual(['navy', 'desk']);
      expect(menu()).not.toBeNull();
    });

    it('reads anything but navy as desk: the segmented control hands back a string', () => {
      const chosen: string[] = [];
      fixture.componentInstance.themeChanged.subscribe((theme) => chosen.push(theme));
      for (const value of ['navy', 'NAVY', 'navy ', '', 'dark', 'graphite', 'desk']) fixture.componentInstance['onTheme'](value);
      expect(chosen).toEqual(['navy', 'desk', 'desk', 'desk', 'desk', 'desk', 'desk']);
    });

    it('carries no "Desktop only" note: the theme changes every device', () => {
      openMenu();
      expect(el.querySelector('.theme-row .menu-note')).toBeNull();
    });

    it('lays the row out like Density, with 44px segments on touch', () => {
      const sourceCss = componentCss('app/shell/profile-menu.ts');
      expect(sourceCss).toMatch(/\.density-row,\s*\.theme-row\s*\{\s*display: flex;/);
      expect(sourceCss).toMatch(
        /@media \(pointer: coarse\), \(max-width: 1023px\) \{[^{}]*\.theme-control \.segment \{\s*min-width: 44px;/,
      );
    });
  });
});

describe('ProfileMenu for a phone viewer (v277 §3.1, correction 11)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  function render(readOnly: boolean) {
    const fixture = TestBed.createComponent(ProfileMenu);
    fixture.componentRef.setInput('readOnly', readOnly);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const avatar = el.querySelector<HTMLButtonElement>('button.avatar')!;
    const toggle = () => {
      avatar.click();
      fixture.detectChanges();
    };
    return { el, avatar, toggle };
  }

  it('puts a lock on the avatar and says read-only in its name and on the menu\'s first line', () => {
    const { el, avatar, toggle } = render(true);
    const lock = avatar.querySelector('.photo > sb-icon.lock')!;
    expect(lock.getAttribute('title')).toBe('Read-only');
    expect(lock.querySelector('svg')).not.toBeNull();
    expect(avatar.getAttribute('aria-label')).toBe('Account menu, read-only');
    toggle();
    expect(avatar.getAttribute('aria-label')).toBe('Close account menu, read-only');
    const first = el.querySelector('[role=menu]')!.firstElementChild!;
    expect([first.matches('p.menu-read-only'), first.textContent!.trim()]).toEqual([true, 'Read-only']);
  });

  it('shows neither by default', () => {
    const { el, avatar, toggle } = render(false);
    toggle();
    expect(el.querySelector('.lock, .menu-read-only')).toBeNull();
    expect(avatar.getAttribute('aria-label')).toBe('Close account menu');
  });

  it('carries no bot halo: the status button says it (rank 2)', () => {
    const { el, avatar } = render(false);
    expect(el.querySelector('.halo')).toBeNull();
    expect(avatar.hasAttribute('title')).toBe(false);
    expect(componentCss('app/shell/profile-menu.ts')).not.toMatch(/\.halo|--pos|--neg/);
    for (const input of ['halo', 'haloTitle', 'state', 'botAlive', 'marketActive']) {
      expect(input in TestBed.createComponent(ProfileMenu).componentInstance, input).toBe(false);
    }
  });
});
