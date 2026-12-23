/** TubeVault - Texte zur Übersicht der Ressourcen (ResourcesTab) */
import { formatSize } from './format.js';

/** Belegter oder freier Platz einer Ressource in einer Zeile. */
export function resourceSpace({ used, free, total }) {
  if (free != null && total) return `${formatSize(free)} frei von ${formatSize(total)}`;
  if (used != null && total) return `${formatSize(used)} von ${formatSize(total)}`;
  return used != null ? formatSize(used) : '';
}

/** Gesamturteil: Nicht Eingerichtetes zählt nicht, es ist wahlweise. */
export function resourceSummary(resources) {
  const names = resources.filter((r) => r.state === 'fehlt' || r.state === 'warnung').map((r) => r.name);
  return names.length ? { ok: false, text: `Bitte ansehen: ${names.join(', ')}` } : { ok: true, text: 'Alles in Ordnung' };
}
