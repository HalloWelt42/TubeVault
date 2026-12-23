// Der gemeinsame Rahmen aller Fenster und die Rückfrage darin (TV-17).
import { describe, it, expect, afterEach, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import ConfirmDialog from '../lib/components/common/ConfirmDialog.svelte';
import { countText } from '../lib/utils/format.js';

describe('Rückfrage', () => {
  let dialog;
  const start = () => { dialog = mount(ConfirmDialog, { target: document.body }); flushSync(); };
  const ask = (...args) => { const answer = dialog.ask(...args); flushSync(); return answer; };
  const buttons = () => [...document.querySelectorAll('[role=dialog] footer button')];
  const press = (key) => { window.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })); flushSync(); };

  afterEach(() => { unmount(dialog); document.body.innerHTML = ''; });

  it('nennt die Wege in fester Reihenfolge und antwortet mit dem gewählten', async () => {
    start();
    const answer = ask('Kanal entfernen?', 'Text', { confirmLabel: 'Alles löschen', alternativeLabel: 'Nur Kanal' });
    expect(buttons().map((b) => b.textContent.trim())).toEqual(['Abbrechen', 'Nur Kanal', 'Alles löschen']);
    buttons()[1].click();
    expect(await answer).toBe('alternative');
    flushSync();
    expect(document.querySelector('[role=dialog]')).toBeNull();
  });

  it('stellt den Fokus bei Gefahr auf Abbrechen, sonst auf die Zusage', async () => {
    start();
    const risky = ask('Löschen?');
    expect(document.activeElement.textContent.trim()).toBe('Abbrechen');
    press('Escape');
    expect(await risky).toBe(false);
    ask('Umpacken?', '', { confirmLabel: 'Umpacken', danger: false });
    expect(document.activeElement.textContent.trim()).toBe('Umpacken');
  });

  it('hält Tab im Fenster und gibt den Fokus danach zurück', () => {
    const opener = document.body.appendChild(document.createElement('button'));
    opener.focus();
    start();
    ask('Löschen?');
    buttons().at(-1).focus();
    press('Tab');
    expect(document.activeElement).toBe(buttons()[0]);
    press('Escape');
    expect(document.activeElement).toBe(opener);
  });

  it('lässt Escape nicht zur Seite darunter durch', () => {
    const page = vi.fn();
    window.addEventListener('keydown', page);
    start();
    ask('Löschen?');
    document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    expect(page).not.toHaveBeenCalled();
    window.removeEventListener('keydown', page);
  });
});

describe('Anzahl in Rückfragen', () => {
  it('unterscheidet Ein- und Mehrzahl', () => {
    expect(countText(1, 'Video', 'Videos')).toBe('1 Video');
    expect(countText(0, 'Video', 'Videos')).toBe('0 Videos');
    expect(countText(1204, 'Video', 'Videos')).toBe('1.204 Videos');
  });
});
