/** Tasten der Videoseite: Wirkung, Grenzen und wann sie ruhen. */
import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from 'vitest';
import { initKeyboard, usePageKeys } from '../lib/stores/keyboard.js';
import { playerKeys, seekTarget, stepRate, chapterTarget } from '../lib/utils/playerKeys.js';

const CHAPTERS = [{ title: 'Schluss', start_time: 80 }, { title: 'Anfang', start_time: 0 }, { title: 'Mitte', start_time: 40 }];

describe('Ziele', () => {
  it('Sprung bleibt im Video', () => {
    expect(seekTarget(5, -10, 100)).toBe(0);
    expect(seekTarget(95, 10, 100)).toBe(100);
    expect(seekTarget(50, 10, NaN)).toBe(60);
  });

  it('Sprung zurück kommt an einer Werbestelle vorbei', () => {
    expect(seekTarget(62, -10, 100, [[30, 60]])).toBe(29.5);
    expect(seekTarget(22, -10, 100, [[0, 20]])).toBe(20);
    expect(seekTarget(75, -10, 100, [[30, 60]])).toBe(65);
  });

  it('Tempo geht stufenweise bis zum Rand', () => {
    expect(stepRate(1, 1)).toBe(1.25);
    expect(stepRate(1, -1)).toBe(0.75);
    expect(stepRate(2, 1)).toBe(2);
    expect(stepRate(0.75, -1)).toBe(0.75);
    expect(stepRate(1.1, 1)).toBe(1.25);
  });

  it('Kapitel vor und zurück, auch unsortiert', () => {
    expect(chapterTarget(CHAPTERS, 10, 1).title).toBe('Mitte');
    expect(chapterTarget(CHAPTERS, 90, 1)).toBeNull();
    expect(chapterTarget(CHAPTERS, 60, -1).title).toBe('Mitte');
    expect(chapterTarget(CHAPTERS, 41, -1).title).toBe('Anfang');
    expect(chapterTarget([], 10, -1)).toBeNull();
  });
});

describe('Tasten', () => {
  let player, next, prev, hint, stop, present;
  beforeAll(() => initKeyboard());
  beforeEach(() => {
    present = true;
    player = { paused: true, currentTime: 50, duration: 100, playbackRate: 1, muted: false,
               play: vi.fn(() => Promise.resolve()), pause: vi.fn() };
    next = vi.fn(); prev = vi.fn(); hint = vi.fn();
    stop = usePageKeys(playerKeys({ el: () => (present ? player : null), chapters: () => CHAPTERS, skipRanges: () => [], next, prev, hint }));
  });
  afterEach(() => { stop(); document.body.innerHTML = ''; });

  const press = (key, options = {}, target = document.body) => {
    const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options });
    target.dispatchEvent(event);
    return event;
  };
  const add = (html) => { document.body.innerHTML = html; return document.body.firstElementChild; };

  it('bedienen den Player', () => {
    expect(press(' ').defaultPrevented).toBe(true);
    expect(player.play).toHaveBeenCalledOnce();
    press('ArrowRight'); expect(player.currentTime).toBe(60);
    press('ArrowLeft'); expect(player.currentTime).toBe(50);
    press('.'); expect(player.playbackRate).toBe(1.25);
    expect(hint).toHaveBeenLastCalledWith('fa-gauge-high', '1,25-fach');
    press(','); expect(player.playbackRate).toBe(1);
    press('M'); expect(player.muted).toBe(true);
    press('n'); expect(next).toHaveBeenCalledOnce();
    press('v'); expect(prev).toHaveBeenCalledOnce();
    press('ArrowRight', { shiftKey: true }); expect(player.currentTime).toBe(80);
    expect(hint).toHaveBeenLastCalledWith('fa-bookmark', 'Schluss');
  });

  it('gehalten wiederholen sich nur Sprünge', () => {
    press('n', { repeat: true }); expect(next).not.toHaveBeenCalled();
    expect(press(' ', { repeat: true }).defaultPrevented).toBe(true);
    expect(player.play).not.toHaveBeenCalled();
    press('ArrowRight', { repeat: true }); expect(player.currentTime).toBe(60);
  });

  it('lassen Kürzel mit Strg, Cmd und Alt in Ruhe', () => {
    for (const modifier of ['ctrlKey', 'metaKey', 'altKey']) press('v', { [modifier]: true });
    expect(prev).not.toHaveBeenCalled();
  });

  it('ruhen beim Schreiben und bei offenem Dialog', () => {
    press('n', {}, add('<textarea></textarea>'));
    add('<div role="dialog"></div>'); press('n');
    expect(next).not.toHaveBeenCalled();
  });

  it('Leertaste: angeklickter Knopf gibt ab, per Tab gewählter behält sie', () => {
    const button = add('<button>Favorit</button>');
    press('Tab', {}, button); button.focus();
    expect(press(' ', {}, button).defaultPrevented).toBe(false);
    expect(player.play).not.toHaveBeenCalled();
    window.dispatchEvent(new Event('pointerdown')); button.focus();
    press(' ', {}, button);
    expect(player.play).toHaveBeenCalledOnce();
    const release = new KeyboardEvent('keyup', { key: ' ', bubbles: true, cancelable: true });
    button.dispatchEvent(release);
    expect(release.defaultPrevented).toBe(true);
  });

  it('ohne Player bleibt die Leertaste dem Browser, Vor geht weiter', () => {
    present = false;
    expect(press(' ').defaultPrevented).toBe(false);
    press('n'); expect(next).toHaveBeenCalledOnce();
  });

  it('gelten nach dem Verlassen der Seite nicht mehr', () => {
    stop(); press('n');
    expect(next).not.toHaveBeenCalled();
  });
});
