/**
 * TubeVault - Tasten der Videoseite
 *
 * Ein Ort für Belegung, Beschriftung und Wirkung: die Videoseite meldet die
 * Tasten bei stores/keyboard.js an, die Übersicht (ShortcutsCard) liest hier
 * dieselbe Liste.
 *
 *   playerKeys({
 *     el:         () => videoEl,            // null: Vorschau oder nichts Abspielbares
 *     chapters:   () => [{ title, start_time }],
 *     skipRanges: () => [[start, ende]],    // Werbestellen
 *     next, prev: () => ...,                // wie die Knöpfe unter dem Video
 *     hint:       (icon, text) => ...,      // kurze Anzeige im Bild
 *   })
 */
import { PLAYBACK_RATES, formatRate } from './playbackRate.js';
import { formatDuration } from './format.js';
import { skipTarget } from './adSkip.js';

export const SEEK_S = 10;

// Kurz nach Kapitelbeginn geht "voriges Kapitel" ins Kapitel davor, sonst an den Anfang des laufenden
const CHAPTER_RESTART_S = 3;
// So knapp vor einer Werbestelle landet der Rücksprung, damit sie ihn nicht gleich wieder nach vorn schickt
const BEFORE_AD_S = 0.5;

/** Ziel eines Sprungs um delta Sekunden, immer innerhalb des Videos. */
export function seekTarget(time, delta, duration, skipRanges = []) {
  const end = Number.isFinite(duration) && duration > 0 ? duration : Infinity;
  let target = Math.min(end, Math.max(0, time + delta));
  if (delta < 0 && skipTarget(target, skipRanges, end) !== null) {
    const ad = skipRanges.find(([start, stop]) => target >= start && target < stop);
    // Beginnt das Video mit der Werbung, gibt es davor nichts: an ihr Ende
    target = ad[0] > BEFORE_AD_S ? ad[0] - BEFORE_AD_S : Math.min(ad[1], end);
  }
  return target;
}

/** Nächste Stufe in Richtung step (1 schneller, -1 langsamer), am Rand das jetzige Tempo. */
export function stepRate(rate, step) {
  const stages = step > 0 ? PLAYBACK_RATES : [...PLAYBACK_RATES].reverse();
  return stages.find((r) => (r - rate) * step > 0.001) ?? rate;
}

/** Nächstes (1) oder voriges (-1) Kapitel zur Stelle time, sonst null. */
export function chapterTarget(chapters, time, step) {
  const sorted = [...chapters].sort((a, b) => a.start_time - b.start_time);
  if (step > 0) return sorted.find((c) => c.start_time > time + 0.1) ?? null;
  return sorted.findLast((c) => c.start_time < time - CHAPTER_RESTART_S) ?? sorted[0] ?? null;
}

function toggleFullscreen(el) {
  const change = document.fullscreenElement ? document.exitFullscreen() : el.requestFullscreen?.();
  change?.catch?.(() => {});
}

/**
 * Tasten für usePageKeys: { key, shift, label, name, repeat, always, run }.
 * always: wirkt auch ohne Player (Vorschau).
 * Liefert run false, hat die Taste hier keine Wirkung und bleibt dem Browser.
 */
export function playerKeys({ el, chapters, skipRanges, next, prev, hint }) {
  const withPlayer = (action) => () => {
    const player = el();
    if (!player) return false;
    action(player);
  };
  const seek = (delta) => withPlayer((player) => {
    player.currentTime = seekTarget(player.currentTime, delta, player.duration, skipRanges());
    hint(delta < 0 ? 'fa-rotate-left' : 'fa-rotate-right', formatDuration(Math.floor(player.currentTime)));
  });
  const rate = (step) => withPlayer((player) => {
    player.playbackRate = stepRate(player.playbackRate, step);
    hint('fa-gauge-high', `${formatRate(player.playbackRate)}-fach`);
  });
  const chapter = (step) => withPlayer((player) => {
    const target = chapterTarget(chapters(), player.currentTime, step);
    if (!target) return;
    player.currentTime = target.start_time;
    hint('fa-bookmark', target.title);
  });

  return [
    { key: ' ', name: 'Leertaste', label: 'Abspielen und Pause',
      run: withPlayer((player) => { if (player.paused) player.play().catch(() => {}); else player.pause(); }) },
    { key: 'ArrowLeft', name: '←', label: `${SEEK_S} Sekunden zurück`, repeat: true, run: seek(-SEEK_S) },
    { key: 'ArrowRight', name: '→', label: `${SEEK_S} Sekunden vor`, repeat: true, run: seek(SEEK_S) },
    { key: ',', name: ',', label: 'Langsamer', run: rate(-1) },
    { key: '.', name: '.', label: 'Schneller', run: rate(1) },
    { key: 'f', name: 'F', label: 'Vollbild', run: withPlayer(toggleFullscreen) },
    { key: 'm', name: 'M', label: 'Ton aus und an', run: withPlayer((player) => { player.muted = !player.muted; }) },
    { key: 'n', name: 'N', label: 'Nächstes Video', always: true, run: () => { next(); } },
    { key: 'v', name: 'V', label: 'Voriges Video', always: true, run: () => { prev(); } },
    { key: 'ArrowLeft', shift: true, name: 'Umschalt + ←', label: 'Voriges Kapitel', run: chapter(-1) },
    { key: 'ArrowRight', shift: true, name: 'Umschalt + →', label: 'Nächstes Kapitel', run: chapter(1) },
  ];
}
