/**
 * TubeVault - Einträge des Menüs "Mehr" auf der Videoseite (ActionMenu)
 *
 *   watchMenuItems({
 *     video,                 // { is_music, suggest_override, notes, ... }
 *     quick, inQuick,        // Quick-Playlist { id, name } oder null; liegt das Video darin?
 *     subtitles,             // Anzahl
 *     panel,                 // offenes Seitenfeld: 'lyrics' | 'subtitles' | 'notes' | null
 *     dubbing,               // Nachvertonung eingeschaltet
 *     actions: { quickAdd, quickRemove, quickChoose, playlists, togglePanel, musicChanged, suggest, dub, remove },
 *   })
 */
import { musicMenuItem } from './videoMusic.js';

// Vorschläge: Wert für das Backend -> Beschriftung im Untermenü, Kurzform am Eintrag
const SUGGEST = [
  { value: 'reset', label: 'Wie beim Kanal eingestellt', short: 'wie Kanal', icon: 'fa-tv' },
  { value: 'include', label: 'Immer vorschlagen', short: 'immer', icon: 'fa-check' },
  { value: 'exclude', label: 'Nie vorschlagen', short: 'nie', icon: 'fa-ban' },
];

function quickItem(quick, inQuick, actions) {
  if (!quick) {
    return { icon: 'fa-bookmark', label: 'Quick-Playlist wählen',
             items: async () => (await actions.playlists()).map((pl) => ({
               icon: 'fa-list-ul', label: pl.name, hint: String(pl.video_count || 0), run: () => actions.quickChoose(pl) })) };
  }
  return { icon: 'fa-bookmark', label: inQuick ? 'Aus Quick-Playlist' : 'In Quick-Playlist', hint: quick.name, on: inQuick,
           run: inQuick ? actions.quickRemove : actions.quickAdd };
}

export function watchMenuItems({ video, quick, inQuick, subtitles, panel, dubbing, actions }) {
  const panelItem = (key, icon, label, hint) => (
    { icon, label, hint: panel === key ? 'offen' : hint, on: panel === key, run: () => actions.togglePanel(key) });
  const suggest = SUGGEST.find((s) => s.value === (video.suggest_override || 'reset')) || SUGGEST[0];

  return [
    quickItem(quick, inQuick, actions),
    { trenner: true },
    panelItem('lyrics', 'fa-align-left', 'Liedtext'),
    panelItem('subtitles', 'fa-closed-captioning', 'Untertitel', subtitles ? String(subtitles) : 'keine'),
    panelItem('notes', 'fa-note-sticky', 'Notizen', video.notes ? 'vorhanden' : 'keine'),
    { trenner: true },
    { ...musicMenuItem(video, actions.musicChanged), hint: video.is_music ? 'gilt als Musik' : undefined, on: !!video.is_music },
    { icon: 'fa-dice', label: 'Vorschläge', hint: suggest.short, on: suggest.value !== 'reset',
      items: SUGGEST.map((s) => ({ icon: s.icon, label: s.label, on: s === suggest, run: () => actions.suggest(s.value) })) },
    ...(dubbing ? [{ icon: 'fa-language', label: 'Nachvertonen', run: actions.dub }] : []),
    { trenner: true },
    { icon: 'fa-trash-can', label: 'Löschen', danger: true, run: actions.remove },
  ];
}
