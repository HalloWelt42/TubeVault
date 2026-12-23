// Layouts (TV-8): Wahl gilt sofort, wird je Gerät gemerkt, unbekannte fallen
// auf Standard zurück. Jeder Eintrag der Auswahl braucht seine Stildatei.
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { existsSync, readFileSync } from 'node:fs';
import { get } from 'svelte/store';
import { LOOKS } from '../lib/config/looks.js';

const DIR = 'src/lib/styles/looks';

describe('Layouts', () => {
  let store;
  beforeEach(async () => {
    localStorage.clear(); delete document.documentElement.dataset.look;
    vi.resetModules(); store = await import('../lib/stores/look.js');
  });

  it('beginnt mit Standard und merkt sich die Wahl', () => {
    store.initLook();
    expect(document.documentElement.dataset.look).toBe('standard');
    store.chooseLook('scifi-hell');
    expect(document.documentElement.dataset.look).toBe('scifi-hell');
    store.look.set('standard'); store.initLook();
    expect(get(store.look)).toBe('scifi-hell');
  });

  it('nimmt Standard, wenn das gemerkte Layout nicht mehr existiert', () => {
    localStorage.setItem('tubevault-look', 'gibt-es-nicht');
    store.initLook();
    expect(get(store.look)).toBe('standard');
  });

  it('hat zu jedem Layout eine eingebundene Stildatei', () => {
    const index = readFileSync(`${DIR}/fassungen.css`, 'utf8');
    for (const { id } of LOOKS) {
      expect(existsSync(`${DIR}/${id}.css`), id).toBe(true);
      expect(index).toContain(`'./${id}.css'`);
      expect(readFileSync(`${DIR}/${id}.css`, 'utf8')).toContain(`[data-look="${id}"]`);
    }
  });

  it('gilt mit denselben Marken in der vollen Ansicht und am Telefon', () => {
    expect(readFileSync(`${DIR}/looks.css`, 'utf8')).toContain("'./fassungen.css'");
    expect(readFileSync('src/mobile/looks.css', 'utf8')).toContain('looks/fassungen.css');
    for (const entry of ['src/main.js', 'src/mobile/main.js']) expect(readFileSync(entry, 'utf8')).toContain('initLook()');
  });
});
