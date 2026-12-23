import { beforeEach, describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { LOOKS, findLook, hasBothSchemes, inScheme } from '../lib/config/looks.js';
import { SETTINGS_TABS, tabFrom } from '../lib/config/settingsTabs.js';
import { chooseLook, followDevice, look, setFollowDevice } from '../lib/stores/look.js';

describe('Tabs der Einstellungen', () => {
  it('öffnen ohne oder mit unbekannter Angabe das Layout', () => {
    expect(tabFrom(undefined).id).toBe('layout');
    expect(tabFrom('gibtesnicht').id).toBe('layout');
    expect(tabFrom('statistik').label).toBe('Statistik');
  });
  it('haben eindeutige Kennungen', () => {
    expect(new Set(SETTINGS_TABS.map((t) => t.id)).size).toBe(SETTINGS_TABS.length);
  });
});

describe('Layouts', () => {
  beforeEach(() => { setFollowDevice(false); chooseLook('standard'); });

  it('unbekannte Wahl fällt auf Standard zurück', () => expect(findLook('weg').id).toBe('standard'));
  it('finden die andere Helligkeit derselben Familie', () => {
    expect(inScheme('hifi-dunkel', 'light').id).toBe('hifi-hell');
    expect(inScheme('standard', 'light').id).toBe('standard');
    expect(hasBothSchemes('scifi-hell')).toBe(true);
    expect(hasBothSchemes('standard')).toBe(false);
  });
  it('gelten sofort und bleiben gemerkt', () => {
    for (const { id } of LOOKS) {
      chooseLook(id);
      expect(get(look)).toBe(id);
      expect(document.documentElement.dataset.look).toBe(id);
      expect(localStorage.getItem('tubevault-look')).toBe(id);
    }
  });
  it('eine selbst gewählte Fassung schaltet das Folgen ab', () => {
    chooseLook('hifi-dunkel');
    setFollowDevice(true);
    chooseLook(get(look) === 'hifi-hell' ? 'hifi-dunkel' : 'hifi-hell');
    expect(get(followDevice)).toBe(false);
  });
});
