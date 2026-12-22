/**
 * TubeVault - Dauer-Stufen der Filterleiste.
 * Eine Auswahl wird zu Grenzen in Sekunden (durationBounds) und aus Grenzen,
 * etwa aus der Adresse, wieder zur Auswahl (durationChoice).
 */
export const DURATION_RANGES = [
  { id: '0-60', label: '< 1 Min', min: 0, max: 60 },
  { id: '60-300', label: '1-5 Min', min: 60, max: 300 },
  { id: '300-1200', label: '5-20 Min', min: 300, max: 1200 },
  { id: '1200-3600', label: '20-60 Min', min: 1200, max: 3600 },
  { id: '3600-0', label: '> 1 Std', min: 3600, max: null },
];

/** Gewählte Stufen als eine Spanne; ohne obere Grenze ist durationMax null. */
export function durationBounds(ids) {
  const ranges = DURATION_RANGES.filter((r) => ids.includes(r.id));
  if (!ranges.length) return { durationMin: null, durationMax: null };
  return {
    durationMin: Math.min(...ranges.map((r) => r.min)),
    durationMax: ranges.some((r) => r.max === null) ? null : Math.max(...ranges.map((r) => r.max)),
  };
}

/** Grenzen in Sekunden als Auswahl: genau eine Stufe, sonst eigene Werte in Minuten. */
export function durationChoice(min, max) {
  const none = { ranges: [], from: '', to: '', custom: false };
  if (min == null && max == null) return none;
  const range = DURATION_RANGES.find((r) => r.min === (min ?? 0) && r.max === (max ?? null));
  if (range) return { ...none, ranges: [range.id] };
  return { ranges: [], from: min ? min / 60 : '', to: max != null ? max / 60 : '', custom: true };
}

/** Grenzen in Sekunden als kurzer Text ("5-20 Min", "ab 90 Min", "bis 10 Min"); ohne Grenze leer. */
export function durationText({ durationMin: min, durationMax: max }) {
  if (!min && max == null) return '';
  const range = DURATION_RANGES.find((r) => r.min === (min ?? 0) && r.max === max);
  if (range) return range.label;
  const minutes = (s) => (s / 60).toLocaleString('de-DE', { maximumFractionDigits: 1 });
  if (max == null) return `ab ${minutes(min)} Min`;
  return min ? `${minutes(min)}-${minutes(max)} Min` : `bis ${minutes(max)} Min`;
}
