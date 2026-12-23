<!--
  TubeVault – AddToPlaylistDialog v1.5.91
  Dialog zum Hinzufügen eines Videos zu einer oder mehreren Playlists.
  Aufruf: <AddToPlaylistDialog bind:videoId={selectedVideoId} onchange={(videoId) => ...} />
  onchange meldet jedes Hineinlegen und Herausnehmen.
  © HalloWelt42 – Private Nutzung
-->
<script>
  import Dialog from './Dialog.svelte';
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';

  let { videoId = $bindable(null), onchange = () => {} } = $props();

  let playlists = $state([]);
  let loading = $state(false);
  let creating = $state(false);
  let newName = $state('');
  let videoPlaylists = $state(new Set()); // Playlists in denen Video schon ist

  let open = $derived(!!videoId);
  let wanted = $derived(newName.trim());
  let shown = $derived(playlists.filter((p) => p.name.toLowerCase().includes(wanted.toLowerCase())));
  let exists = $derived(playlists.some((p) => p.name.toLowerCase() === wanted.toLowerCase()));

  // Enter wählt den einzigen Treffer oder legt an, was es noch nicht gibt
  function onEnter(e) {
    if (e.key !== 'Enter' || !wanted || creating) return;
    if (shown.length === 1) togglePlaylist(shown[0].id);
    else if (!shown.length) createAndAdd();
  }

  $effect(() => {
    if (videoId) loadData();
  });

  async function loadData() {
    const id = videoId;
    loading = true;
    try {
      const [all, containing] = await Promise.all([api.getPlaylists(), api.getPlaylistsWithVideo(id)]);
      if (videoId !== id) return;   // inzwischen geschlossen oder für ein anderes Video geöffnet
      playlists = all.playlists || all || [];
      videoPlaylists = new Set(containing.map((p) => p.id));
    } catch (e) { toast.error(e.message); }
    loading = false;
  }

  async function togglePlaylist(plId) {
    if (videoPlaylists.has(plId)) {
      // Entfernen
      try {
        await api.removeFromPlaylist(plId, videoId);
        videoPlaylists.delete(plId);
        videoPlaylists = new Set(videoPlaylists);
        toast.info('Aus Playlist entfernt');
        onchange(videoId);
      } catch (e) { toast.error(e.message); }
    } else {
      // Hinzufügen
      try {
        await api.addToPlaylist(plId, videoId);
        videoPlaylists.add(plId);
        videoPlaylists = new Set(videoPlaylists);
        toast.success('Zur Playlist hinzugefügt');
        onchange(videoId);
      } catch (e) {
        if (e.message?.includes('bereits')) toast.info('Bereits in Playlist');
        else toast.error(e.message);
      }
    }
  }

  async function createAndAdd() {
    if (!wanted || exists) return;
    creating = true;
    try {
      const res = await api.createPlaylist({ name: newName.trim() });
      const newId = res.id;
      await api.addToPlaylist(newId, videoId);
      toast.success(`"${wanted}" angelegt, Video liegt darin`);
      newName = '';
      onchange(videoId);
      await loadData();
    } catch (e) { toast.error(e.message); }
    creating = false;
  }

  function close() { videoId = null; newName = ''; }
</script>

{#if open}
  <Dialog title="Zur Playlist" icon="fa-list-ul" size="klein" fixed onclose={close}>
    <div class="suche">
      <input type="text" class="tv-eingabe" placeholder="Playlist suchen oder neu anlegen" aria-label="Playlist suchen oder neu anlegen"
             maxlength="120" bind:value={newName} onkeydown={onEnter} />
      <button class="tv-knopf" onclick={createAndAdd} disabled={!wanted || exists || creating}><i class="fa-solid fa-plus"></i> Anlegen</button>
    </div>
    <div class="auswahl">
      {#if loading}
        <div class="tv-leer"><i class="fa-solid fa-spinner fa-spin"></i> Lädt ...</div>
      {:else}
        {#each shown as pl (pl.id)}
          {@const inside = videoPlaylists.has(pl.id)}
          <button class="eintrag" class:an={inside} aria-pressed={inside} onclick={() => togglePlaylist(pl.id)}>
            <i class={inside ? 'fa-solid fa-square-check' : 'fa-regular fa-square'}></i>
            <span class="name" title={pl.name}>{pl.name}</span>
            <span class="anzahl">{(pl.video_count || 0).toLocaleString('de-DE')}</span>
          </button>
        {:else}
          <div class="tv-leer">{playlists.length ? 'Keine Playlist mit diesem Namen' : 'Noch keine Playlist'}</div>
        {/each}
      {/if}
    </div>
  </Dialog>
{/if}

<style>
  .suche { flex: none; display: flex; gap: var(--tv-a2); }
  .suche input { flex: 1; min-width: 0; }
  .auswahl { flex: 1; min-height: 0; margin-top: var(--tv-a3); overflow-y: auto; display: flex; flex-direction: column; gap: 2px; }
  .eintrag { flex: none; display: grid; grid-template-columns: 20px minmax(0, 1fr) auto; align-items: center; gap: var(--tv-a3); min-height: var(--tv-hoehe);
             padding: 0 var(--tv-a3); border: 0; border-radius: var(--tv-ecke); background: none; color: var(--tv-text); font: inherit;
             font-size: var(--tv-gr-klein); text-align: left; cursor: pointer; }
  .eintrag:hover { background: rgba(var(--tv-akzent-rgb), 0.08); }
  .eintrag.an { background: rgba(var(--tv-akzent-rgb), 0.18); }
  .eintrag i { color: var(--tv-text-3); }
  .eintrag.an i { color: var(--tv-akzent); }
  .eintrag.an .anzahl { color: var(--tv-text); }
  .name { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .anzahl { font-family: var(--tv-schrift-zahl); font-variant-numeric: tabular-nums; color: var(--tv-text-2); }
</style>
