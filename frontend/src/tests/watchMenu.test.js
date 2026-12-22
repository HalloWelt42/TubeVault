/** Menü "Mehr" der Videoseite: Einträge, Zustände und die Quick-Playlist. */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { get } from 'svelte/store';

vi.mock('../lib/api/client.js', () => ({ api: {
  addToPlaylist: vi.fn(), removeFromPlaylist: vi.fn(), getPlaylistsWithVideo: vi.fn(), getPlaylists: vi.fn(), setMusicBatch: vi.fn(async () => ({})),
} }));
import { api } from '../lib/api/client.js';
import { quickPlaylist } from '../lib/stores/quickPlaylist.js';
import { addToQuickPlaylist, isInQuickPlaylist } from '../lib/utils/quickPlaylistActions.js';
import { watchMenuItems } from '../lib/utils/watchMenu.js';

const actions = Object.fromEntries(['quickAdd', 'quickRemove', 'quickChoose', 'togglePanel', 'musicChanged', 'suggest', 'dub', 'remove']
  .map((name) => [name, vi.fn()]));
actions.playlists = async () => [{ id: 3, name: 'Werkstatt', video_count: 4 }];
const build = (over = {}) => watchMenuItems({
  video: { id: 'a', is_music: false, suggest_override: null, notes: null },
  quick: { id: 1, name: 'Später' }, inQuick: false, subtitles: 0, panel: null, dubbing: true, actions, ...over });
const find = (items, label) => items.find((i) => i.label === label);

beforeEach(() => { vi.clearAllMocks(); quickPlaylist.set({ id: 1, name: 'Später' }); });

describe('Menü Mehr', () => {
  it('enthält alles, was vorher in der Leiste stand, Löschen zuletzt und abgesetzt', () => {
    const items = build();
    expect(items.filter((i) => !i.trenner).map((i) => i.label)).toEqual(
      ['In Quick-Playlist', 'Liedtext', 'Untertitel', 'Notizen', 'Als Musik', 'Vorschläge', 'Nachvertonen', 'Löschen']);
    expect(items.at(-1).danger).toBe(true);
    expect(items.at(-2).trenner).toBe(true);
    expect(find(build({ dubbing: false }), 'Nachvertonen')).toBeUndefined();
  });

  it('zeigt die Zustände', () => {
    const items = build({ video: { id: 'a', is_music: 1, suggest_override: 'exclude', notes: 'x' }, inQuick: true, subtitles: 2, panel: 'lyrics' });
    expect(find(items, 'Aus Quick-Playlist')).toMatchObject({ hint: 'Später', on: true });
    expect(find(items, 'Liedtext')).toMatchObject({ hint: 'offen', on: true });
    expect(find(items, 'Untertitel').hint).toBe('2');
    expect(find(items, 'Notizen').hint).toBe('vorhanden');
    expect(find(items, 'Keine Musik')).toMatchObject({ hint: 'gilt als Musik', on: true });
    expect(find(items, 'Vorschläge')).toMatchObject({ hint: 'nie', on: true });
  });

  it('Vorschläge: jede Wahl direkt, die geltende ist markiert', () => {
    const choices = find(build(), 'Vorschläge').items;
    expect(choices.filter((c) => c.on)).toHaveLength(1);
    choices.forEach((c) => c.run());
    expect(actions.suggest.mock.calls.flat()).toEqual(['reset', 'include', 'exclude']);
  });

  it('ohne Quick-Playlist lässt sich eine wählen', async () => {
    const choices = await find(build({ quick: null }), 'Quick-Playlist wählen').items();
    choices[0].run();
    expect(actions.quickChoose).toHaveBeenCalledWith(expect.objectContaining({ id: 3 }));
  });
});

describe('Quick-Playlist', () => {
  it('schon enthalten zählt als hineingelegt', async () => {
    api.addToPlaylist.mockRejectedValue(new Error('Video bereits in Playlist'));
    expect(await addToQuickPlaylist({ id: 'a' })).toBe(true);
  });

  it('fragt nur, in welchen Playlists das Video steht', async () => {
    api.getPlaylistsWithVideo.mockResolvedValue([{ id: 2 }, { id: 1 }]);
    expect(await isInQuickPlaylist('a')).toBe(true);
    api.getPlaylistsWithVideo.mockResolvedValue([{ id: 2 }]);
    expect(await isInQuickPlaylist('a')).toBe(false);
  });

  it('eine gelöschte Playlist wird vergessen', async () => {
    api.addToPlaylist.mockRejectedValue(new Error('Playlist nicht gefunden'));
    expect(await addToQuickPlaylist({ id: 'a' })).toBe(false);
    expect(get(quickPlaylist)).toBeNull();
    expect(await isInQuickPlaylist('a')).toBe(false);
  });
});
