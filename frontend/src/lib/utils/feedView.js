/**
 * TubeVault - Ansichten des Feeds: Reiter, Zeitraum, Datumsgruppen.
 *
 * Gemeinsame Wahrheit für den Feed am Rechner (routes/Feed.svelte) und am
 * Telefon (mobile/views/Neu.svelte). feedQuery macht aus der Auswahl die
 * Felder, die Liste und Sammelaktion an die Schnittstelle schicken - beide
 * dieselben, damit "Alle ausblenden" genau das Gezeigte trifft.
 */
import { parseServerTime } from './format.js';

export const FEED_TABS = [
  { id: 'active', label: 'Aktiv', icon: 'fa-solid fa-inbox' },
  { id: 'later', label: 'Später', icon: 'fa-solid fa-bookmark' },
  // "Weggelegt" statt "Archiv": das Archiv sind geladene Videos, hier liegen
  // Einträge, die ohne Laden zur Seite kamen
  { id: 'archived', label: 'Weggelegt', icon: 'fa-solid fa-folder' },
  { id: 'dismissed', label: 'Ausgeblendet', icon: 'fa-solid fa-eye-slash' },
];
export const isFeedTab = (id) => FEED_TABS.some((t) => t.id === id);
export const tabLabel = (id) => FEED_TABS.find((t) => t.id === id)?.label ?? '';

/** Zeitraum im Reiter Aktiv; "neu" zählt ab dem letzten Besuch, days ab dem Erscheinen. */
export const FEED_PERIODS = [
  { id: 'neu', label: 'Neu', title: 'Seit deinem letzten Besuch dazugekommen' },
  { id: '7', label: '7 Tage', days: 7 },
  { id: '30', label: '30 Tage', days: 30 },
  { id: 'alles', label: 'Alles' },
];
export const DEFAULT_PERIOD = '30';
export const knownPeriod = (id) => (FEED_PERIODS.some((p) => p.id === id) ? id : DEFAULT_PERIOD);

/** Auswahl der Seite als Felder der Schnittstelle (FeedFilter im Backend). */
export function feedQuery({ tab = 'active', period = DEFAULT_PERIOD, sinceId = null, filter = {} } = {}) {
  const query = { feed_tab: tab };
  if (tab === 'active') {
    const days = FEED_PERIODS.find((p) => p.id === period)?.days;
    if (period === 'neu') query.since_id = sinceId ?? 0;
    else if (days) query.days = days;
  }
  if (filter.types) query.video_types = filter.types;
  if (filter.channels) query.channel_ids = filter.channels;
  if (filter.keywords) query.keywords = filter.keywords;
  if (filter.durationMin != null) query.duration_min = filter.durationMin;
  if (filter.durationMax != null) query.duration_max = filter.durationMax;
  if (filter.languages) query.languages = filter.languages.split(',');
  return query;
}

/** Eine Seite für den Listen-Lader (listLoader): Zähler stehen nur in der ersten Antwort. */
export function feedPage(result) {
  return { items: result.entries || [], total: result.total, hasMore: !!result.has_more, next: result.next_cursor || null };
}

const DAY_MS = 86400000;

/** Überschrift, unter der ein Eintrag steht: Heute, Gestern, Letzte 7 Tage, Älter. */
export function dateGroup(published, now = new Date()) {
  const at = published ? parseServerTime(published) : null;
  if (!at || Number.isNaN(at.getTime())) return 'Älter';
  // Kalendertage in Ortszeit; runden fängt die Stunde der Zeitumstellung ab
  const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const age = Math.round((day(now) - day(at)) / DAY_MS);
  if (age <= 0) return 'Heute';
  if (age === 1) return 'Gestern';
  return age < 7 ? 'Letzte 7 Tage' : 'Älter';
}
