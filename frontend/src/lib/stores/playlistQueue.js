/**
 * TubeVault - Warteschlange der Videowiedergabe
 * Eine Reihe von Videos, die nacheinander laufen (Playlist, Favoriten, Feed,
 * Kanal ...). Die Quelle (z.B. "playlist:59", "favorites:Standard") erlaubt
 * es, die Warteschlange nach dem Neuladen der Seite wiederherzustellen;
 * ohne Quelle gilt sie nur bis dahin.
 * © HalloWelt42 – Private Nutzung
 */
import { writable, get } from 'svelte/store';

const EMPTY = {
  active: false,
  source: null,         // Sammlung, aus der die Reihe stammt (oder null)
  playlistId: null,     // Kennung, wenn die Quelle eine Playlist ist
  playlistName: '',     // Anzeigename der Reihe
  videos: [],           // [{ id, title, channel_name, duration, loaded, ... }]; loaded false: noch nicht geladen
  currentIndex: 0,
  resume: false,        // an der gemerkten Stelle fortsetzen statt von vorn
  repeat: false,        // nach dem letzten Video wieder von vorn
};

export const playlistQueue = writable({ ...EMPTY });

/** Quelle vereinheitlichen: eine Zahl ist eine Playlist (ältere Aufrufe und Adressen). */
export function queueSource(source) {
  if (source === null || source === undefined || source === '') return null;
  return /^\d+$/.test(String(source)) ? `playlist:${source}` : String(source);
}

/**
 * Warteschlange starten.
 *   source   Quelle (siehe queueSource) oder null
 *   options  { resume, repeat }
 */
export function startQueue(source, name, videos, startIndex = 0, { resume = false, repeat = false } = {}) {
  const normalized = queueSource(source);
  playlistQueue.set({
    active: true,
    source: normalized,
    playlistId: normalized?.startsWith('playlist:') ? Number(normalized.slice(9)) : null,
    playlistName: name,
    videos,
    currentIndex: Math.max(0, Math.min(startIndex, videos.length - 1)),
    resume,
    repeat,
  });
}

export function stopQueue() {
  playlistQueue.set({ ...EMPTY });
}

/**
 * Stelle des nächsten (step 1) oder vorigen (step -1) Videos, sonst -1. Bei
 * "Wiederholen" geht es nach dem letzten vorn weiter.
 *
 * onlyLoaded überspringt noch nicht geladene Einträge (loaded: false, etwa aus dem
 * Feed), sonst bliebe die Wiedergabe dort stehen. Ohne Angabe gilt das, solange ein
 * geladenes Video läuft; von einer Vorschau aus blättert man eins nach dem anderen.
 */
function neighborIndex(q, step, onlyLoaded = q.videos[q.currentIndex]?.loaded !== false) {
  if (!q.active) return -1;
  const wrap = q.repeat && step > 0;
  for (let n = 1; n <= q.videos.length; n++) {
    let at = q.currentIndex + n * step;
    if (wrap) at %= q.videos.length;
    if (at < 0 || at >= q.videos.length) return -1;
    if (!onlyLoaded || q.videos[at].loaded !== false) return at;
  }
  return -1;
}

/** Was in dieser Reihe folgt bzw. davor liegt (ohne hinzuspringen); null, wenn nichts. */
export const nextItem = (q, onlyLoaded) => q.videos[neighborIndex(q, 1, onlyLoaded)] ?? null;
export const prevItem = (q, onlyLoaded) => q.videos[neighborIndex(q, -1, onlyLoaded)] ?? null;

const move = (step, onlyLoaded) => playAtIndex(neighborIndex(get(playlistQueue), step, onlyLoaded));

/** Zum nächsten Video; null am Ende. */
export const nextInQueue = (onlyLoaded) => move(1, onlyLoaded);
export const prevInQueue = (onlyLoaded) => move(-1, onlyLoaded);

export function playAtIndex(index) {
  const q = get(playlistQueue);
  if (!q.active || index < 0 || index >= q.videos.length) return null;
  playlistQueue.update(s => ({ ...s, currentIndex: index }));
  return q.videos[index]?.id || null;
}

export const hasNext = () => nextItem(get(playlistQueue)) !== null;
export const hasPrev = () => prevItem(get(playlistQueue)) !== null;

/** Video direkt nach dem laufenden einreihen (nur bei aktiver Warteschlange). */
export function queueNext(video) {
  playlistQueue.update(s => {
    if (!s.active) return s;
    const videos = s.videos.filter((v, i) => v.id !== video.id || i === s.currentIndex);
    const current = videos.findIndex(v => v.id === s.videos[s.currentIndex]?.id);
    videos.splice(current + 1, 0, video);
    return { ...s, videos, currentIndex: current };
  });
}

/** Video ans Ende der Warteschlange stellen (nur bei aktiver Warteschlange). */
export function queueAppend(video) {
  playlistQueue.update(s => {
    if (!s.active || s.videos.some(v => v.id === video.id)) return s;
    return { ...s, videos: [...s.videos, video] };
  });
}

export function setRepeat(repeat) {
  playlistQueue.update(s => ({ ...s, repeat }));
}
