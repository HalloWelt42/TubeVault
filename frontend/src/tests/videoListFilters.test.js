// Filter von Bibliothek und Archiv nach Dauer und Sehstand (TV-4): eine
// Auswahl gilt gleich für Liste, Schlagwortleiste, Adresse und Speicher.
import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { get } from 'svelte/store';
import { flushSync, mount, unmount } from 'svelte';
import { navigate, route } from '../lib/router/router.js';
import { durationText } from '../lib/utils/durationRanges.js';
import { parseWatchStates } from '../lib/utils/watchStates.js';
import { createVideoListFilters } from '../lib/utils/videoListFilters.svelte.js';
import MultiFilter from '../lib/components/common/MultiFilter.svelte';

describe('Dauer und Sehstand', () => {
  beforeEach(() => { localStorage.clear(); navigate('/library', {}, true); });

  it('sind anfangs aus', () => {
    const filters = createVideoListFilters('neu');
    expect(filters.hasActive).toBe(false);
    expect(filters.apiParams()).toEqual({ sort_by: 'upload_date', sort_order: 'desc' });
  });

  it('gehen gleich an Liste, Schlagwortleiste und Adresse und kommen von dort zurück', () => {
    const filters = createVideoListFilters('library');
    filters.setMulti({ durationMin: 300, durationMax: 1200, watchStates: 'new,started' });
    const expected = { duration_min: 300, duration_max: 1200, watch_states: 'new,started' };
    expect(filters.hasActive).toBe(true);
    expect(filters.apiParams()).toMatchObject(expected);
    expect(filters.tagParams()).toMatchObject(expected);

    filters.persist();
    expect(get(route).params).toMatchObject({ dmin: '300', dmax: '1200', stand: 'new,started' });
    expect(createVideoListFilters('andere').apiParams()).toMatchObject(expected);     // aus der Adresse
    navigate('/library', {}, true);
    expect(createVideoListFilters('library').apiParams()).toMatchObject(expected);    // aus dem Speicher
  });

  it('übergeht Unbekanntes aus der Adresse', () => {
    expect(parseWatchStates('finished,halb,new')).toEqual(['new', 'finished']);
    navigate('/library', { dmin: 'lang', stand: 'halb' }, true);
    expect(createVideoListFilters('library').hasActive).toBe(false);
  });

  it('nennt die Dauer kurz', () => {
    expect(durationText({ durationMin: null, durationMax: null })).toBe('');
    expect(durationText({ durationMin: 300, durationMax: 1200 })).toBe('5-20 Min');
    expect(durationText({ durationMin: null, durationMax: 60 })).toBe('< 1 Min');
    expect(durationText({ durationMin: null, durationMax: 1200 })).toBe('bis 20 Min');
    expect(durationText({ durationMin: 5400, durationMax: null })).toBe('ab 90 Min');
  });
});

describe('Aufklapplisten der Filterleiste', () => {
  let component;
  const show = (props) => {
    component = mount(MultiFilter, { target: document.body, props: {
      showTypes: false, showChannels: false, showDuration: true, durationAsMenu: true, showWatchStates: true, ...props } });
    flushSync();
  };
  const triggers = () => [...document.querySelectorAll('button.trigger')];
  const options = () => [...document.querySelectorAll('[role=option]')].map((o) => o.textContent.trim());
  const click = (el) => { el.dispatchEvent(new MouseEvent('click', { bubbles: true })); flushSync(); };
  const choose = (label) => click([...document.querySelectorAll('[role=option]')].find((o) => o.textContent.trim() === label));

  afterEach(() => { unmount(component); document.body.innerHTML = ''; });

  it('wählen, melden und zeigen die Auswahl; nur eine ist offen', () => {
    const seen = [];
    show({ onchange: (f) => seen.push(f) });
    const [duration, state] = triggers();
    click(duration);
    choose('5-20 Min');
    expect(seen.at(-1)).toMatchObject({ durationMin: 300, durationMax: 1200, watchStates: null });
    expect(duration.textContent.trim()).toBe('5-20 Min');

    click(state);
    expect(options()).toEqual(['Ungesehen', 'Angefangen', 'Gesehen']);
    choose('Ungesehen');
    expect(seen.at(-1)).toMatchObject({ durationMin: 300, watchStates: 'new' });
    click(document.body);
    expect(options()).toEqual([]);
  });

  it('zeigen eine übergebene Startauswahl', () => {
    show({ initial: { durationMax: 1200, watchStates: 'started' } });
    expect(triggers().map((t) => t.textContent.trim())).toEqual(['bis 20 Min', 'Angefangen']);
  });
});
