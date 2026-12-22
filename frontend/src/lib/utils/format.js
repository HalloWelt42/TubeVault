/**
 * TubeVault – Format Utilities v1.5.52
 * Zentrale Formatierungsfunktionen – keine lokalen Duplikate mehr nötig
 * © HalloWelt42 – Private Nutzung
 */

/**
 * Dauer als kompaktes Zeitformat: 1:23:45 oder 3:45
 */
export function formatDuration(seconds) {
  if (!seconds || seconds < 0) return '0:00';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  return `${m}:${String(s).padStart(2, '0')}`;
}

/**
 * Dauer als lesbarer Text: "2 Std 15 Min" oder "45 Min"
 */
export function formatDurationLong(seconds) {
  if (!seconds) return '–';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h} Std ${m} Min`;
  return `${m} Min`;
}

/**
 * Zeitspanne als Uhr mit Tagen: dd:hh:mm:ss (z.B. 01:03:12:05 = 1 Tag, 3 Std.,
 * 12 Min., 5 s). Für Restzeiten und Laufzeiten langer Hintergrundarbeiten.
 */
export function formatClock(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  const two = (n) => String(n).padStart(2, '0');
  const days = Math.floor(total / 86400);
  return `${two(days)}:${two(Math.floor(total % 86400 / 3600))}:${two(Math.floor(total % 3600 / 60))}:${two(total % 60)}`;
}

/**
 * Bytes als lesbare Größe, deutsch mit Komma: 1,5 GB, 320,0 MB, 4,2 KB
 */
export function formatSize(bytes) {
  if (!bytes || bytes < 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  let size = bytes;
  while (size >= 1024 && i < units.length - 1) { size /= 1024; i++; }
  const digits = i > 0 ? 1 : 0;
  return `${size.toLocaleString('de-DE', { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: false })} ${units[i]}`;
}

/**
 * Stream-Größe: Kompakteres Format für Stream-Dialoge (nur MB/GB)
 */
export function formatStreamSize(bytes) {
  if (!bytes) return '?';
  if (bytes > 1073741824) return (bytes / 1073741824).toFixed(1) + ' GB';
  return (bytes / 1048576).toFixed(0) + ' MB';
}

/**
 * Datum als deutsches Format: 15.03.2026
 */
/**
 * Zeitstempel vom Server lesen. Die Datenbank speichert Weltzeit (UTC) ohne
 * Zonenangabe ("2026-10-02 18:55:09"); der Browser würde das als Ortszeit
 * deuten und je nach Jahreszeit ein bis zwei Stunden danebenliegen
 * ("vor 2 Std." für etwas, das gerade geschah). Angaben mit Zone oder ohne
 * Uhrzeit bleiben unverändert.
 */
export function parseServerTime(value) {
  if (value instanceof Date) return value;
  const text = String(value ?? '').trim();
  const naive = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(text);
  return new Date(naive ? text.replace(' ', 'T') + 'Z' : text);
}

export function formatDate(dateStr) {
  if (!dateStr) return '–';
  const d = parseServerTime(dateStr);
  return d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

/**
 * Relatives Datum: "vor 5 Min.", "vor 3 Tagen", etc.
 */
export function formatDateRelative(dateStr) {
  if (!dateStr) return '–';
  const d = parseServerTime(dateStr);
  const now = new Date();
  const diff = Math.floor((now - d) / 1000);
  if (diff < 60) return 'gerade eben';
  if (diff < 3600) return `vor ${Math.floor(diff / 60)} Min.`;
  if (diff < 86400) return `vor ${Math.floor(diff / 3600)} Std.`;
  if (diff < 604800) {
    const days = Math.floor(diff / 86400);
    return days === 1 ? 'vor 1 Tag' : `vor ${days} Tagen`;
  }
  return formatDate(dateStr);
}

/**
 * Aufrufzahlen: 1.2 Mio., 5.3K, etc.
 */
export function formatViews(count) {
  if (!count) return '–';
  // Deutsch: Komma, Tsd./Mio./Mrd.; unter 10 eine Nachkommastelle, sonst ganz
  const steps = [[1e9, 'Mrd.'], [1e6, 'Mio.'], [1e3, 'Tsd.']];
  for (let i = 0; i < steps.length; i++) {
    const [unit, name] = steps[i];
    if (count < unit) continue;
    const value = count / unit;
    const shown = value < 10 ? Math.round(value * 10) / 10 : Math.round(value);
    // 999.999 rundet auf "1.000 Tsd." - dann ist es die nächste Stufe
    if (shown >= 1000 && i > 0) return formatViews(steps[i - 1][0]);
    return `${shown.toLocaleString('de-DE')} ${name}`;
  }
  return count.toLocaleString('de-DE');
}

/**
 * Text kürzen mit Ellipsis
 */
export function truncate(text, maxLen = 100) {
  if (!text || text.length <= maxLen) return text || '';
  return text.slice(0, maxLen) + '…';
}

/**
 * Klartext-Label für einen Stream-Unavailable-Grund (vom Backend:
 * info.unavailable_reason). Wird im Download-Dialog gezeigt wenn keine
 * Streams abrufbar sind.
 */
export function streamUnavailableLabel(reason) {
  const map = {
    'MEMBERS-ONLY': 'Nur für Kanal-Mitglieder',
    'AGE-GATE': 'Altersbeschränkt – Login erforderlich',
    'GEO-BLOCKED': 'In deiner Region gesperrt',
    'PRIVATE': 'Privates Video',
    'REMOVED': 'Video wurde entfernt',
    'COPYRIGHT': 'Wegen Urheberrecht gesperrt',
    'LIVE-COMING': 'Livestream noch nicht gestartet',
    'UNAVAILABLE': 'Video nicht verfügbar',
    'RATE-429': 'YouTube-Limit erreicht – später erneut',
    'BOT-DETECTION': 'Von YouTube als Bot blockiert – später erneut',
  };
  return map[reason] || 'Keine Streams verfügbar';
}
