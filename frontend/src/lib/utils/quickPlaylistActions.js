/**
 * TubeVault - Video in die Quick-Playlist legen oder herausnehmen
 *
 * Eine Stelle für den Knopf an den Kacheln (QuickPlaylistBtn) und das Menü der
 * Videoseite. Die gewählte Playlist steht in stores/quickPlaylist.js; Erfolg
 * und Fehler melden die Funktionen selbst.
 */
import { get } from 'svelte/store';
import { api } from '../api/client.js';
import { toast } from '../stores/notifications.js';
import { quickPlaylist } from '../stores/quickPlaylist.js';

/** Alle Playlists zur Auswahl, ohne Antwort keine */
export async function loadPlaylistChoices() {
  try {
    const res = await api.getPlaylists();
    return res.playlists || res || [];
  } catch { return []; }
}

/** Liegt das Video schon in der Quick-Playlist? */
export async function isInQuickPlaylist(videoId) {
  const target = get(quickPlaylist);
  if (!target) return false;
  try {
    const detail = await api.getPlaylist(target.id);
    return !!detail.videos?.some((v) => v.id === videoId);
  } catch { return false; }   // Playlist evtl. gelöscht
}

/** Hineinlegen; true, wenn das Video danach darin liegt */
export async function addToQuickPlaylist({ id, title = null, channel_name = null, channel_id = null }) {
  const target = get(quickPlaylist);
  if (!target) return false;
  try {
    await api.addToPlaylist(target.id, id, { title, channel_name, channel_id });
    toast.success(`Zu "${target.name}" hinzugefügt`);
    return true;
  } catch (err) {
    if (err.message?.includes('bereits')) {
      toast.info('Bereits in Playlist');
      return true;
    }
    if (err.message?.includes('nicht gefunden') && err.message?.includes('Playlist')) {
      quickPlaylist.set(null);   // Playlist wurde gelöscht
      toast.error('Quick-Playlist nicht mehr vorhanden');
    } else {
      toast.error(err.message);
    }
    return false;
  }
}

/** Herausnehmen; true, wenn es geklappt hat */
export async function removeFromQuickPlaylist(videoId) {
  const target = get(quickPlaylist);
  if (!target) return false;
  try {
    await api.removeFromPlaylist(target.id, videoId);
    toast.info(`Aus "${target.name}" entfernt`);
    return true;
  } catch (err) {
    toast.error(err.message);
    return false;
  }
}

/** Diese Playlist künftig als Quick-Playlist nehmen */
export function chooseQuickPlaylist({ id, name }) {
  quickPlaylist.set({ id, name });
  toast.success(`"${name}" ist jetzt Quick-Playlist`);
}
