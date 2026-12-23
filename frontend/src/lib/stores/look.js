/**
 * TubeVault - gewähltes Layout, je Gerät gemerkt.
 * followDevice: hell und dunkel richten sich nach dem Gerät, die Familie bleibt.
 */
import { get, writable } from 'svelte/store';
import { DEFAULT_LOOK, findLook, inScheme } from '../config/looks.js';

const KEY = 'tubevault-look';
const FOLLOW_KEY = 'tubevault-look-geraet';
const light = window.matchMedia?.('(prefers-color-scheme: light)');

export const look = writable(DEFAULT_LOOK);
export const followDevice = writable(false);

function read(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}

function write(key, value) {
  try { localStorage.setItem(key, value); } catch { /* ohne Speicher gilt die Wahl bis zum Neuladen */ }
}

/** Leiste des Browsers in der Farbe der Kopfleiste, sonst bleibt sie im hellen Layout dunkel. Die Telefonansicht setzt dafür --browserleiste. */
function colorBrowserBar() {
  const style = getComputedStyle(document.documentElement);
  const color = (style.getPropertyValue('--browserleiste') || style.getPropertyValue('--tv-leiste')).trim();
  if (color) document.querySelector('meta[name="theme-color"]')?.setAttribute('content', color);
}

function show(id) {
  const chosen = findLook(id).id;
  document.documentElement.dataset.look = chosen;
  colorBrowserBar();
  look.set(chosen);
  write(KEY, chosen);
}

const deviceScheme = () => (light?.matches ? 'light' : 'dark');

/** Layout wählen. Wer eine Fassung selbst anklickt, bekommt genau diese. */
export function chooseLook(id) {
  if (get(followDevice) && inScheme(id, deviceScheme()).id !== id) setFollowDevice(false);
  show(id);
}

export function setFollowDevice(on) {
  followDevice.set(on);
  write(FOLLOW_KEY, String(on));
  if (on) show(inScheme(get(look), deviceScheme()).id);
}

export function initLook() {
  followDevice.set(read(FOLLOW_KEY) === 'true');
  const start = read(KEY) || DEFAULT_LOOK;
  show(get(followDevice) ? inScheme(start, deviceScheme()).id : start);
  light?.addEventListener?.('change', () => { if (get(followDevice)) show(inScheme(get(look), deviceScheme()).id); });
}
