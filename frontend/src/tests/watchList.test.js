// Vor und Zurück in der Wiedergabe (TV-4): der Liste folgen, aus der man kommt,
// und in einer Warteschlange überspringen, was nicht geladen ist.
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { get } from 'svelte/store';

const { api } = vi.hoisted(() => ({ api: { getVideos: vi.fn(), getVideoNeighbors: vi.fn() } }));
vi.mock('../lib/api/client.js', () => ({ api }));

import { watchList } from '../lib/stores/watchList.svelte.js';
import { playlistQueue, startQueue, stopQueue, nextInQueue, prevInQueue, nextItem, prevItem, hasNext, hasPrev } from '../lib/stores/playlistQueue.js';
import { filterTexts, listLabel } from '../lib/utils/listLabel.js';

const videos = (...ids) => ids.map((id) => ({ id, title: `Titel ${id}`, notes: 'lang' }));
const ids = ({ prev, next }) => [prev?.id ?? null, next?.id ?? null];
const open = (extra = {}) => watchList.start({ label: 'Archiv', hint: 'Archiv', params: { is_archived: true }, items: videos('a', 'b', 'c'), current: 'a', ...extra });

beforeEach(() => {
  vi.clearAllMocks();
  watchList.clear();
  stopQueue();
  api.getVideoNeighbors.mockResolvedValue({ prev: { id: 'älter' }, next: { id: 'jünger' } });
});

describe('Liste, aus der ein Video geöffnet wurde', () => {
  it('nennt Vor und Zurück in ihrer Reihenfolge, ohne den Bestand zu fragen', async () => {
    open();
    expect(ids(await watchList.neighbors('a'))).toEqual([null, 'b']);
    expect(ids(await watchList.neighbors('b'))).toEqual(['a', 'c']);
    expect(ids(await watchList.neighbors('c'))).toEqual(['b', null]);
    expect(api.getVideoNeighbors).not.toHaveBeenCalled();
    expect(api.getVideos).not.toHaveBeenCalled();
  });

  it('lädt am Ende des Gemerkten mit denselben Filtern weiter, ohne Doppelte', async () => {
    api.getVideos.mockResolvedValue({ videos: videos('c', 'd'), total: 4, next_cursor: null });
    open({ next: 'zeiger', current: 'c' });
    expect(ids(await watchList.neighbors('c'))).toEqual(['b', 'd']);
    expect(api.getVideos).toHaveBeenCalledWith({ is_archived: true, page: 1, after: 'zeiger' });
    expect(ids(await watchList.neighbors('d'))).toEqual(['c', null]);
    expect(api.getVideos).toHaveBeenCalledTimes(1);
  });

  it('behält Zurück, wenn das Nachladen scheitert, und versucht es wieder', async () => {
    api.getVideos.mockRejectedValueOnce(new Error('weg')).mockResolvedValue({ videos: videos('d'), next_cursor: null });
    open({ next: 'zeiger', current: 'c' });
    expect(ids(await watchList.neighbors('c'))).toEqual(['b', null]);
    expect(ids(await watchList.neighbors('c'))).toEqual(['b', 'd']);
  });

  it('gilt nicht für ein Video, das nicht aus ihr stammt', async () => {
    open();
    expect(ids(await watchList.neighbors('fremd'))).toEqual(['älter', 'jünger']);
    expect(watchList.label).toBeNull();
  });

  it('gilt nur Schritt für Schritt, nicht für ein Video, das zufällig auch darin steht', async () => {
    open();
    expect(ids(await watchList.neighbors('c'))).toEqual(['älter', 'jünger']);
    expect(watchList.label).toBeNull();
  });

  it('beendet eine laufende Warteschlange und übersteht das Neuladen der Seite', async () => {
    startQueue(null, 'Feed', videos('x', 'y'));
    open();
    expect(get(playlistQueue).active).toBe(false);
    vi.resetModules();
    const fresh = (await import('../lib/stores/watchList.svelte.js')).watchList;
    expect(fresh.label).toBe('Archiv');
    expect(ids(await fresh.neighbors('b'))).toEqual(['a', 'c']);
  });
});

describe('Warteschlange mit nicht geladenen Videos', () => {
  const queue = [{ id: 'a' }, { id: 'b', loaded: false }, { id: 'c', loaded: false }, { id: 'd', loaded: true }, { id: 'e', loaded: false }];

  it('überspringt sie vorwärts und rückwärts', () => {
    startQueue(null, 'Feed', queue);
    expect([hasPrev(), hasNext()]).toEqual([false, true]);
    expect(nextItem(get(playlistQueue)).id).toBe('d');
    expect(nextInQueue()).toBe('d');
    expect([hasNext(), nextInQueue()]).toEqual([false, null]);
    expect(prevItem(get(playlistQueue)).id).toBe('a');
    expect(prevInQueue()).toBe('a');
    expect(prevInQueue()).toBeNull();
  });

  it('blättert von einer Vorschau aus eins nach dem anderen, von selbst nur zu geladenen', () => {
    startQueue(null, 'Feed', queue, 1);
    expect(nextItem(get(playlistQueue)).id).toBe('c');
    expect(nextItem(get(playlistQueue), true).id).toBe('d');
    expect(nextInQueue()).toBe('c');
    expect(prevInQueue()).toBe('b');
    expect(nextInQueue(true)).toBe('d');
    startQueue(null, 'Feed', [{ id: 'x', loaded: false }, { id: 'y', loaded: false }]);
    expect([hasNext(), nextInQueue(true)]).toEqual([true, null]);
  });

  it('beginnt bei "Wiederholen" vorn, auch über nicht geladene hinweg', () => {
    startQueue(null, 'Reihe', queue, 3, { repeat: true });
    expect(nextInQueue()).toBe('a');
    startQueue(null, 'Reihe', [{ id: 'nur' }], 0, { repeat: true });
    expect(nextInQueue()).toBe('nur');
  });
});

describe('Name der Reihe', () => {
  it('nennt Seite und Filter, kurz und vollständig', () => {
    const texts = filterTexts({ watchStates: 'new', durationMin: 300, durationMax: 1200, channels: 'UC1,UC2' }, ['Brot']);
    expect(texts).toEqual(['Ungesehen', '5-20 Min', 'Brot', '2 Kanäle']);
    expect(listLabel('Archiv', texts, 'Titel (aufsteigend)')).toEqual({
      label: 'Archiv, Ungesehen, 5-20 Min +2',
      hint: 'Archiv, Ungesehen, 5-20 Min, Brot, 2 Kanäle - sortiert nach Titel (aufsteigend)',
    });
    expect(listLabel('Bibliothek', filterTexts({}), 'Dauer (absteigend)').label).toBe('Bibliothek');
  });
});
