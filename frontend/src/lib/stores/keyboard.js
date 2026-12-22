/**
 * TubeVault – Keyboard Shortcuts v1.6.29
 * © HalloWelt42 – Private Nutzung
 */

import { navigate } from '../router/router.js';

const shortcuts = {
  'd': '/',
  'b': '/library',
  'h': '/history',
  'p': '/playlists',
  'f': '/favorites',
  'k': '/categories',
  'o': '/downloads',
  't': '/stats',
  'e': '/settings',
};

let enabled = true;

// Tasten der gerade offenen Seite (z.B. utils/playerKeys.js), höchstens eine Seite zugleich
let pageKeys = [];
// Hat zuletzt die Maus gewählt? Dann gehört die Leertaste der Seite, nicht dem angeklickten Knopf
let pointerFocus = false;
let releasing = null;   // eben ausgeführte Taste, bis sie losgelassen wird
const OPEN_WINDOW = '[role="dialog"], [role="menu"]';
const ACTIVATABLE = 'button, a[href], summary, [role="button"]';

// Das Suchfeld im Kopf (layout/SearchBox.svelte)
export const SEARCH_FIELD = '[data-suchfeld]';

export function initKeyboard() {
  window.addEventListener('keydown', handleKey);
  window.addEventListener('keyup', swallowRelease, true);
  window.addEventListener('pointerdown', () => { pointerFocus = true; }, true);
  window.addEventListener('keydown', (e) => { if (e.key === 'Tab') pointerFocus = false; }, true);
}

/**
 * Tasten der Seite anmelden: [{ key, shift, repeat, run }]. Sie gelten nicht in
 * Eingabefeldern, nicht mit Alt, Strg oder Cmd und nicht bei offenem Dialog.
 * Liefert die Abmeldung.
 */
export function usePageKeys(keys) {
  pageKeys = keys;
  return () => { if (pageKeys === keys) pageKeys = []; };
}

function runPageKey(e) {
  if (e.altKey || e.ctrlKey || e.metaKey || e.defaultPrevented) return false;
  const name = e.key?.length === 1 ? e.key.toLowerCase() : e.key;
  const entry = pageKeys.find((k) => k.key === name && !!k.shift === !!e.shiftKey);
  if (!entry || document.querySelector(OPEN_WINDOW)) return false;

  const control = name === ' ' ? e.target?.closest?.(ACTIVATABLE) : null;
  if (control && !pointerFocus) return false;   // per Tab angesteuert: die Leertaste löst den Knopf aus
  // Gehaltene Taste: nur Sprünge wiederholen, den Rest schlucken
  if (!(e.repeat && !entry.repeat) && entry.run() === false) return false;
  e.preventDefault();
  releasing = e.key;
  return true;
}

// Knöpfe und das <video> selbst reagieren auf das Loslassen der Leertaste: es gehört zur
// schon ausgeführten Taste, sonst wirkte sie doppelt
function swallowRelease(e) {
  if (e.key !== releasing) return;
  e.preventDefault();
  releasing = null;
}

function handleKey(e) {
  if (e.key === releasing) releasing = null;   // neu gedrückt: das alte Loslassen kam nie an
  if (!enabled) return;

  // Ignore wenn in Input/Textarea/Select
  const tag = e.target?.tagName?.toLowerCase();
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
  if (e.target?.isContentEditable) return;

  // Ctrl/Cmd + K, S oder / → Suchfeld im Kopf
  if (((e.ctrlKey || e.metaKey) && e.key === 'k') || (!e.altKey && !e.ctrlKey && !e.metaKey && ['s', 'S', '/'].includes(e.key))) {
    e.preventDefault();
    document.querySelector(SEARCH_FIELD)?.focus();
    return;
  }

  // ? → Show shortcuts help
  if (e.key === '?') {
    window.dispatchEvent(new CustomEvent('tubevault:show-shortcuts'));
    return;
  }

  // Alt + Key → Navigation
  if (e.altKey && shortcuts[e.key]) {
    e.preventDefault();
    navigate(shortcuts[e.key]);
    return;
  }

  if (runPageKey(e)) return;

  // Escape → Suchfeld verlassen
  if (e.key === 'Escape') {
    document.querySelector(SEARCH_FIELD)?.blur();
    return;
  }
}

export function disableKeyboard() { enabled = false; }
export function enableKeyboard() { enabled = true; }
export { shortcuts };
