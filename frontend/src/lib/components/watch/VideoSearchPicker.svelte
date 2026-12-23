<!--
  TubeVault - Video zum Verknüpfen suchen
  source: abos (Videos der abonnierten Kanäle, liegt im Haus) oder quelle (Suche bei der Quelle)
  Usage: <VideoSearchPicker source="abos" bind:query onselect={(id) => ...} />
-->
<script>
  import { untrack } from 'svelte';
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { formatDuration } from '../../utils/format.js';

  let { source, query = $bindable(''), onselect } = $props();

  const RESULTS = 12;
  const SOURCES = {
    abos: async (q) => (await api.searchRss(q)).results.map((r) => ({ ...r, id: r.video_id, here: !!r.in_library })),
    quelle: async (q) => (await api.searchYouTube(q, RESULTS)).results.map((r) => ({ ...r, here: !!r.already_downloaded })),
  };

  let results = $state([]);
  let loading = $state(false);
  let searched = $state(false);
  let run = 0;

  $effect(() => { source; untrack(search); });   // nur beim Wechsel der Quelle, nicht je Taste

  async function search() {
    const q = query.trim();
    if (q.length < 2) return;
    const mine = ++run;
    loading = true;
    try {
      const found = await SOURCES[source](q);
      if (mine === run) results = found;
    } catch (e) {
      if (mine === run) { results = []; toast.error(`Suche fehlgeschlagen: ${e.message}`); }
    }
    if (mine === run) { loading = false; searched = true; }
  }
</script>

<div class="suche">
  <input class="tv-eingabe" type="search" bind:value={query} placeholder="Titel, Kanal oder Kennung" aria-label="Suchtext"
         onkeydown={(e) => e.key === 'Enter' && search()} />
  <button class="tv-knopf" onclick={search} disabled={query.trim().length < 2}><i class="fa-solid fa-magnifying-glass"></i> Suchen</button>
</div>
<div class="treffer">
  {#if loading}
    <div class="tv-leer"><i class="fa-solid fa-spinner fa-spin"></i> Sucht ...</div>
  {:else}
    {#each results as video (video.id)}
      <div class="video">
        <img src={api.rssThumbUrl(video.id)} alt="" loading="lazy" onerror={(e) => e.currentTarget.style.visibility = 'hidden'} />
        <span class="text">
          <span class="titel" title={video.title}>{video.title}</span>
          <span class="meta">{[video.channel_name, video.duration ? formatDuration(video.duration) : ''].filter(Boolean).join(' · ')}</span>
        </span>
        <button class="tv-knopf klein" onclick={() => onselect(video.id)} title={video.here ? 'Verknüpfen, liegt schon in der Bibliothek' : 'Laden und verknüpfen'}>
          <i class="fa-solid {video.here ? 'fa-link' : 'fa-download'}"></i> <span class="wort">Verknüpfen</span></button>
      </div>
    {:else}
      <div class="tv-leer">{searched ? 'Nichts gefunden.' : 'Suchtext eingeben.'}</div>
    {/each}
  {/if}
</div>

<style>
  .suche { flex: none; display: flex; gap: var(--tv-a2); }
  .suche input { flex: 1; min-width: 0; }
  .treffer { flex: 1; min-height: 0; margin: var(--tv-a3) -8px 0; padding: 0 8px; overflow-y: auto; }
  .video { display: grid; grid-template-columns: 96px minmax(0, 1fr) auto; align-items: center; gap: var(--tv-a3); padding: 5px 0; }
  img { width: 96px; aspect-ratio: 16 / 9; object-fit: cover; border-radius: var(--tv-ecke-klein); background: var(--tv-mulde); }
  .text { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .titel { font-size: var(--tv-gr-klein); font-weight: 600; line-height: 1.3; display: -webkit-box; line-clamp: 2; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .meta { font-size: var(--tv-gr-marke); color: var(--tv-text-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  @media (max-width: 520px) { .wort { display: none; } }
</style>
