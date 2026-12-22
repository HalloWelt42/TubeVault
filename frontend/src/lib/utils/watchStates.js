/**
 * TubeVault - Sehstand in der Oberfläche.
 * Schlüssel und Regel kommen vom Server (services/watch_state.py).
 */
export const WATCH_STATES = [
  { id: 'new', label: 'Ungesehen' },
  { id: 'started', label: 'Angefangen' },
  { id: 'finished', label: 'Gesehen' },
];

/** Namen der gewählten Stände (kommagetrennt oder Liste), in fester Reihenfolge. */
export const watchStateLabels = (value) => {
  const wanted = parseWatchStates(value);
  return WATCH_STATES.filter((s) => wanted.includes(s.id)).map((s) => s.label);
};

/** Kommagetrennte Auswahl als Liste; Unbekanntes (etwa aus der Adresse) fällt weg. */
export function parseWatchStates(value) {
  const wanted = String(value || '').split(',');
  return WATCH_STATES.map((s) => s.id).filter((id) => wanted.includes(id));
}
