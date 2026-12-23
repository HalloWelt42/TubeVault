<!--
  VideoLinkDialog - ein Video aus der Beschreibung verknüpfen.
  Sucht die Kennung in der Bibliothek, dann bei den Abos; sonst öffnet sich die Suche.
  © HalloWelt42
-->
<script>
  import { api } from '../../api/client.js';
  import { navigate } from '../../router/router.js';
  import { toast } from '../../stores/notifications.js';
  import Dialog from '../common/Dialog.svelte';
  import VideoSearchPicker from './VideoSearchPicker.svelte';

  let { dialog = $bindable(null), parentVideoId = '', onLinked = () => {}, onVideoOpen = () => {} } = $props();

  let activeTab = $state('abos');
  let query = $state('');
  let busy = false;
  let searching = $derived(dialog?.status === 'search');

  async function lookup(videoId) {
    dialog = { videoId, status: 'loading', result: null, tab: 'auto' };
    activeTab = 'abos';
    query = videoId;

    // 1. Schon in der Bibliothek: gleich verknüpfen
    const local = await api.getVideo(videoId).catch(() => null);
    if (local?.status === 'ready') {
      try {
        if (parentVideoId) { await api.createVideoLink(parentVideoId, videoId); onLinked(); }
        dialog = { videoId, status: 'found_local', result: local, tab: 'auto' };
      } catch (e) { toast.error(`Nicht verknüpft: ${e.message}`); close(); }
      return;
    }

    // 2. Bei den Abos?
    try {
      const rss = await api.searchRss(videoId);
      if (rss.results?.length) {
        dialog = { videoId, status: 'found_rss', result: rss.results[0], tab: 'auto' };
        return;
      }
    } catch { /* nicht in RSS */ }

    // 3. Nicht gefunden → Such-Dialog
    dialog = { videoId, status: 'search', result: null, tab: 'search' };
  }

  function openVideo() {
    if (!dialog) return;
    navigate(`/watch/${dialog.videoId}`);
    dialog = null;
    onVideoOpen();
  }

  /** Verknüpfen; was noch nicht in der Bibliothek liegt, wird dazu geladen */
  async function link(videoId) {
    if (!dialog || busy) return;
    busy = true;
    try {
      if (parentVideoId) {
        await api.createVideoLink(parentVideoId, videoId);
        onLinked();
      }
      const local = await api.getVideo(videoId).catch(() => null);
      if (local?.status === 'ready') toast.success(`Verknüpft: ${local.title}`);
      else {
        await api.addDownload({ url: `https://www.youtube.com/watch?v=${videoId}` });
        toast.success('Verknüpft, das Video wird geladen');
      }
      close();
    } catch (e) { toast.error(e.message); }
    busy = false;
  }

  function close() { dialog = null; }

  export { lookup };
</script>

{#if dialog}
  <Dialog title="Video verknüpfen" icon="fa-link" size={searching ? 'gross' : 'mittel'} fixed={searching} onclose={close} foot={tasten}>
    {#if dialog.status === 'loading'}
      <div class="tv-leer sucht"><i class="fa-solid fa-spinner fa-spin"></i> Sucht das Video ...</div>
    {:else if dialog.result}
      <div class="fund">
        <img src={dialog.status === 'found_local' ? api.thumbnailUrl(dialog.videoId) : api.rssThumbUrl(dialog.videoId)} alt="" onerror={(e) => e.currentTarget.style.visibility = 'hidden'} />
        <div>
          <b>{dialog.result.title}</b>
          {#if dialog.result.channel_name}<span>{dialog.result.channel_name}</span>{/if}
          <span>{dialog.status === 'found_local' ? 'Liegt in der Bibliothek und ist jetzt verknüpft.' : 'Bei deinen Abos gefunden, noch nicht geladen.'}</span>
        </div>
      </div>
    {:else}
      <div class="tv-reiter" role="tablist">
        <button role="tab" class:aktiv={activeTab === 'abos'} aria-selected={activeTab === 'abos'} onclick={() => activeTab = 'abos'}><i class="fa-solid fa-rss"></i> Deine Abos</button>
        <button role="tab" class:aktiv={activeTab === 'quelle'} aria-selected={activeTab === 'quelle'} onclick={() => activeTab = 'quelle'}><i class="fa-solid fa-globe"></i> Bei der Quelle</button>
      </div>
      <VideoSearchPicker source={activeTab} bind:query onselect={link} />
    {/if}
  </Dialog>
{/if}

{#snippet tasten()}
  <button class="tv-knopf ohne" onclick={close}>{dialog.status === 'found_local' ? 'Schließen' : 'Abbrechen'}</button>
  {#if dialog.status === 'found_local'}
    <button class="tv-knopf haupt" onclick={openVideo}><i class="fa-solid fa-play"></i> Öffnen</button>
  {:else}
    <button class="tv-knopf" class:haupt={!searching} disabled={dialog.status === 'loading'} onclick={() => link(dialog.videoId)} title="Kennung {dialog.videoId}"><i class="fa-solid fa-download"></i> {searching ? 'Video aus der Beschreibung laden' : 'Laden und verknüpfen'}</button>
  {/if}
{/snippet}

<style>
  .sucht { min-height: 113px; padding: 0; display: flex; align-items: center; justify-content: center; gap: var(--tv-a2); }
  .fund { min-height: 113px; display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: var(--tv-a4); align-items: start; }
  .fund img { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: var(--tv-ecke-klein); background: var(--tv-mulde); }
  .fund div { display: flex; flex-direction: column; gap: var(--tv-a1); line-height: 1.4; }
  .fund span { font-size: var(--tv-gr-klein); color: var(--tv-text-2); }
  .tv-reiter { flex: none; margin-bottom: var(--tv-a2); }
  @media (max-width: 520px) { .fund { grid-template-columns: minmax(0, 1fr); } }
</style>
