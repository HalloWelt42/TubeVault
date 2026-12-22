/**
 * TubeVault - Liste, aus der ein Video geöffnet wurde (TV-4)
 *
 * Vor und Zurück in der Wiedergabe folgen der Liste, aus der man kommt, mit
 * ihren Filtern und ihrer Sortierung. Gemerkt wird sie so, wie sie zu sehen
 * war: Ein Video, das durch das Ansehen aus dem Filter fällt ("Ungesehen"),
 * bleibt an seiner Stelle. Am Ende des Gemerkten lädt die nächste Seite ab dem
 * Cursor der Liste nach.
 *
 * Anders als die Warteschlange (playlistQueue) spielt sie nichts von selbst
 * weiter; läuft eine Warteschlange, geht diese vor. Die Liste gilt für den
 * Browser-Reiter und übersteht das Neuladen der Seite.
 */
import { api } from '../api/client.js';
import { toast } from './notifications.js';
import { stopQueue } from './playlistQueue.js';
import { videoPage } from '../utils/videoPages.js';

const KEY = 'tv_watch_list';
const slim = ({ id, title, channel_name, duration }) => ({ id, title, channel_name, duration });

function restore() {
  try { return JSON.parse(sessionStorage.getItem(KEY)); } catch { return null; }
}

// { label, hint, params, items, next, current } - params wie für /api/videos,
// next: Cursor der Seite dahinter, current: Id des laufenden Videos
let list = $state.raw(restore());

function set(value) {
  list = value;
  try {
    if (value) sessionStorage.setItem(KEY, JSON.stringify(value));
    else sessionStorage.removeItem(KEY);
  } catch { /* Speicher voll oder gesperrt: die Liste gilt dann bis zum Neuladen */ }
}

const indexOf = (id) => (list ? list.items.findIndex((v) => v.id === id) : -1);

async function extend() {
  const from = list;
  try {
    const page = await videoPage(from.params, 1, from.next);
    if (list?.items !== from.items) return;      // inzwischen eine andere Liste oder schon ergänzt
    const known = new Set(from.items.map((v) => v.id));
    set({ ...list, items: [...from.items, ...page.items.filter((v) => !known.has(v.id)).map(slim)], next: page.next });
  } catch (e) {
    toast.error('Das nächste Video der Liste ließ sich nicht laden: ' + e.message);
  }
}

/**
 * Folgt dieses Video der Liste? Nur das laufende und seine direkten Nachbarn: Wer
 * neben dem kleinen Player anderswo ein Video öffnet, das zufällig auch darin
 * steht, kommt nicht aus der Liste.
 */
function follows(id) {
  const at = indexOf(id);
  return at >= 0 && Math.abs(at - indexOf(list.current)) <= 1;
}

export const watchList = {
  /** Name für die Anzeige ("Archiv, Ungesehen"); ohne Liste null. */
  get label() { return list?.label ?? null; },
  /** Alle Filter und die Sortierung, für den Hinweis beim Überfahren. */
  get hint() { return list?.hint ?? null; },

  /** Ein Video aus einer Liste wird geöffnet; eine laufende Warteschlange endet damit. */
  start({ label, hint, params, items, next = null, current }) {
    stopQueue();
    set({ label, hint, params, items: items.map(slim), next, current });
  },

  clear() { if (list) set(null); },

  /** Vorheriges und nächstes Video: aus der Liste, sonst nach Ladedatum im ganzen Bestand. */
  async neighbors(id) {
    if (!follows(id)) {
      this.clear();                 // über einen Link oder die Suche geöffnet
      return api.getVideoNeighbors(id);
    }
    set({ ...list, current: id });
    if (indexOf(id) === list.items.length - 1 && list.next) await extend();
    const at = indexOf(id);
    return { prev: list?.items[at - 1] ?? null, next: list?.items[at + 1] ?? null };
  },
};
