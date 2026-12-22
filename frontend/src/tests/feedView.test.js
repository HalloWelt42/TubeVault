import { describe, it, expect } from 'vitest';
import { dateGroup, feedPage, feedQuery, knownPeriod } from '../lib/utils/feedView.js';
import { durationBounds, durationChoice } from '../lib/utils/durationRanges.js';

describe('feedQuery', () => {
  it('grenzt den Reiter Aktiv nach Zeitraum ein', () => {
    expect(feedQuery({ period: '7' })).toEqual({ feed_tab: 'active', days: 7 });
    expect(feedQuery({ period: 'neu', sinceId: 41 })).toEqual({ feed_tab: 'active', since_id: 41 });
    expect(feedQuery({ period: 'alles' })).toEqual({ feed_tab: 'active' });
  });

  it('lässt den Zeitraum in den übrigen Reitern weg, nicht die Filter', () => {
    expect(feedQuery({ tab: 'later', period: '7', filter: { types: 'live', durationMin: 0, languages: 'de,und' } }))
      .toEqual({ feed_tab: 'later', video_types: 'live', duration_min: 0, languages: ['de', 'und'] });
  });

  it('unbekannter Zeitraum wird zur Vorgabe', () => {
    expect(knownPeriod(null)).toBe('30');
    expect(knownPeriod('neu')).toBe('neu');
  });
});

describe('feedPage', () => {
  it('lässt die Anzahl beim Nachladen stehen', () => {
    expect(feedPage({ entries: [1], has_more: true, next_cursor: 'x' }))
      .toEqual({ items: [1], total: undefined, hasMore: true, next: 'x' });
  });
});

describe('dateGroup', () => {
  const now = new Date(2026, 11, 22, 0, 30);
  const daysAgo = (n) => new Date(2026, 11, 22 - n, 12).toISOString();
  it('zählt Kalendertage, nicht 24 Stunden', () => {
    expect(dateGroup(daysAgo(0), now)).toBe('Heute');
    expect(dateGroup(daysAgo(1), now)).toBe('Gestern');
    expect(dateGroup(daysAgo(6), now)).toBe('Letzte 7 Tage');
    expect(dateGroup(daysAgo(7), now)).toBe('Älter');
    expect(dateGroup(null, now)).toBe('Älter');
  });
});

describe('Dauer-Stufen', () => {
  it('mehrere Stufen ergeben eine Spanne', () => {
    expect(durationBounds(['60-300', '300-1200'])).toEqual({ durationMin: 60, durationMax: 1200 });
    expect(durationBounds(['1200-3600', '3600-0'])).toEqual({ durationMin: 1200, durationMax: null });
    expect(durationBounds([])).toEqual({ durationMin: null, durationMax: null });
  });

  it('Grenzen aus der Adresse werden wieder zur Auswahl', () => {
    expect(durationChoice(300, 1200)).toMatchObject({ ranges: ['300-1200'], custom: false });
    expect(durationChoice(3600, null)).toMatchObject({ ranges: ['3600-0'] });
    expect(durationChoice(60, 1200)).toEqual({ ranges: [], from: 1, to: 20, custom: true });
    expect(durationChoice(null, null)).toMatchObject({ ranges: [], custom: false });
  });
});
