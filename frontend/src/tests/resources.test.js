import { describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { api } from '../lib/api/client.js';
import { outage, setStorageProblem } from '../lib/stores/outage.js';
import { resourceSpace, resourceSummary } from '../lib/utils/resources.js';

describe('Ressourcen', () => {
  it('nennen freien vor belegtem Platz', () => {
    expect(resourceSpace({ free: 1024 ** 3, total: 4 * 1024 ** 3 })).toBe('1,0 GB frei von 4,0 GB');
    expect(resourceSpace({ used: 2048, total: 1024 ** 3 })).toBe('2,0 KB von 1,0 GB');
    expect(resourceSpace({})).toBe('');
  });
  it('Nicht Eingerichtetes stört das Gesamturteil nicht', () => {
    expect(resourceSummary([{ name: 'A', state: 'ok' }, { name: 'B', state: 'aus' }]).ok).toBe(true);
    expect(resourceSummary([{ name: 'A', state: 'fehlt' }]).text).toBe('Bitte ansehen: A');
  });
});

describe('Störung', () => {
  const answer = (status, body) => vi.stubGlobal('fetch', vi.fn(async () =>
    ({ ok: status < 400, status, statusText: '', json: async () => body })));

  it('nennt den Grund, solange der Server auf die Datenbank wartet', async () => {
    answer(503, { stoerung: 'datenbank', detail: 'Die Datenbank fehlt.' });
    await expect(api.getStats()).rejects.toThrow('Die Datenbank fehlt.');
    expect(get(outage)).toMatchObject({ offline: false, database: 'Die Datenbank fehlt.' });
    answer(200, {});
    await api.getStats();
    expect(get(outage)).toMatchObject({ offline: false, database: null });
  });
  it('gewöhnliche Fehler sind keine Störung', async () => {
    answer(500, { detail: 'kaputt' });
    await expect(api.getStats()).rejects.toThrow('kaputt');
    expect(get(outage).database).toBe(null);
  });
  it('merkt sich eine fehlende Platte', () => {
    setStorageProblem('Die große Platte ist nicht eingehängt');
    expect(get(outage).storage).toContain('nicht eingehängt');
    setStorageProblem(null);
    expect(get(outage).storage).toBe(null);
  });
});
