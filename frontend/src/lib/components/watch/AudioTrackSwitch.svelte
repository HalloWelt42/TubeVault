<!--
  TubeVault – Tonspur-Umschalter
  Zeigt sich nur, wenn ein Video zusätzliche Tonspuren hat. Umschalten
  zwischen Original und z.B. der deutschen Nachvertonung, ohne dass das
  Video doppelt gespeichert ist. Die Wahl gilt als Vorliebe für alle Videos.
  Die gewählte Zusatzspur lässt sich löschen; ask stellt die Rückfrage (ConfirmDialog),
  ondeleted kommt danach, weil ihre Untertitel mitgehen.
-->
<script>
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { followVideo, preferredLanguage, rememberLanguage } from '../../utils/audioTrackSync.js';
  import { videoSession } from '../../stores/videoSession.svelte.js';

  let { videoId, videoEl, originalLanguage = null, mediaKey = 0, ask, ondeleted = () => {} } = $props();

  const LANGUAGE_NAMES = { de: 'Deutsch', en: 'Englisch', fr: 'Französisch', es: 'Spanisch', it: 'Italienisch' };

  let tracks = $state([]);
  let activeId = $state(null);     // null = Original-Ton
  let audioEl = $state(null);
  let sync = null;

  let activeTrack = $derived(tracks.find(t => t.id === activeId) || null);
  let originalLabel = $derived(
    originalLanguage ? `Original (${LANGUAGE_NAMES[originalLanguage] || originalLanguage.toUpperCase()})` : 'Original'
  );

  async function load() {
    try {
      tracks = (await api.getAudioTracks(videoId)).tracks || [];
    } catch { tracks = []; }
    const wanted = tracks.find(t => t.language === preferredLanguage());
    activeId = wanted ? wanted.id : null;
  }

  function choose(track) {
    activeId = track ? track.id : null;
    rememberLanguage(track ? track.language : '');
  }

  async function remove(track) {
    const ok = await ask(`Tonspur "${track.label}" löschen?`,
      'Die Tonspur und ihre Untertitel werden endgültig gelöscht. Das Video und sein Original-Ton bleiben.');
    if (!ok) return;
    try {
      await api.deleteAudioTrack(videoId, track.id);
      if (activeId === track.id) activeId = null;     // zurück zum Original, die Vorliebe bleibt
      tracks = tracks.filter((t) => t.id !== track.id);
      toast.success(`Tonspur gelöscht: ${track.label}`);
      ondeleted();
    } catch (e) { toast.error(e.message); }
  }

  // Video oder Datei gewechselt → Spuren neu lesen
  $effect(() => { videoId; mediaKey; load(); });

  // Spuren der Fernsteuerung bekannt machen (stores/videoSession.svelte.js)
  $effect(() => {
    videoSession.setTracks(tracks.map((t) => ({ id: t.id, label: t.label, language: t.language })), activeId,
                           (id) => choose(tracks.find((t) => t.id === id) || null));
    return () => videoSession.clearTracks();
  });

  // Gleichlauf an- und abkoppeln, sobald Spur, Player und Audio-Element stehen
  $effect(() => {
    if (!activeTrack || !videoEl || !audioEl) return;
    sync = followVideo(videoEl, audioEl);
    return () => { sync?.stop(); sync = null; };
  });
</script>

{#if tracks.length > 0}
  <div class="tracks" role="group" aria-label="Tonspur">
    <i class="fa-solid fa-volume-high tracks-icon" title="Tonspur"></i>
    <button class="track" class:on={activeId === null} onclick={() => choose(null)}>{originalLabel}</button>
    {#each tracks as track (track.id)}
      <button class="track" class:on={activeId === track.id} onclick={() => choose(track)}
              title={track.voice ? `Nachvertonung, Stimme: ${track.voice}` : 'Zusätzliche Tonspur'}>
        {track.label}
      </button>
    {/each}
    {#if activeTrack}
      <button class="track weg" onclick={() => remove(activeTrack)} title={`Tonspur "${activeTrack.label}" löschen`}
              aria-label="Tonspur löschen"><i class="fa-solid fa-trash-can"></i></button>
    {/if}
  </div>
  {#if activeTrack}
    <audio bind:this={audioEl} src={api.audioTrackUrl(videoId, activeTrack.id)} preload="auto"></audio>
  {/if}
{/if}

<style>
  .tracks {
    margin: 2px 0 10px;
    display: inline-flex; align-items: center; gap: 2px; padding: 3px;
    background: var(--bg-secondary); border: 1px solid var(--border-primary); border-radius: 9px;
  }
  .tracks-icon { color: var(--text-tertiary); font-size: 0.78rem; padding: 0 8px 0 6px; }
  .track {
    min-height: var(--tv-hoehe-klein); padding: 0 12px; border: none; border-radius: var(--tv-ecke); background: none;
    color: var(--text-secondary); font-size: 0.8rem; font-weight: 600; cursor: pointer;
  }
  .track:hover { color: var(--text-primary); }
  .track.weg:hover { color: var(--status-error); }
  .track.on { background: var(--accent-primary); color: var(--accent-text); }
</style>
