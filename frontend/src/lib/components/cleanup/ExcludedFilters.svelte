<!--
  TubeVault - Filter für ausgeschlossene Videos: Grund und Kanal (TV-4)

  Parameter:
    kind, channelId   gewählter Grund und Kanal (null = alle)
    offer             Angebot vom Backend: { kinds, channels } mit Zahlen
    onchange          ({ kind, channelId }) nach jeder Wahl
-->
<script>
  import FilterDropdown from '../common/FilterDropdown.svelte';
  import { exclusionLabel } from '../../utils/exclusionKinds.js';

  let { kind = null, channelId = null, offer, onchange } = $props();

  let search = $state('');

  const nameOf = (channel) => channel.channel_name || channel.channel_id;
  let current = $derived(offer.channels.find(c => c.channel_id === channelId));
  let matches = $derived.by(() => {
    const needle = search.trim().toLowerCase();
    return needle ? offer.channels.filter(c => nameOf(c).toLowerCase().includes(needle)) : offer.channels;
  });
  // Die Wahl bleibt sichtbar, auch wenn der andere Filter nichts davon übrig lässt
  let kinds = $derived(!kind || offer.kinds.some(k => k.kind === kind)
    ? offer.kinds : [...offer.kinds, { kind, videos: 0 }]);
</script>

{#snippet option(label, count, chosen, choose)}
  <button class="wahl" class:gewaehlt={chosen} aria-pressed={chosen} onclick={choose}>
    <span class="name">{label}</span>
    {#if count !== null}<span class="zahl">{count.toLocaleString('de-DE')}</span>{/if}</button>
{/snippet}

<div class="filter">
  <FilterDropdown text={kind ? exclusionLabel(kind) : 'Alle Gründe'}>
    {#snippet children(close)}
      {@const choose = (value) => { close(); onchange({ kind: value, channelId }); }}
      <div class="liste">
        {@render option('Alle Gründe', null, !kind, () => choose(null))}
        {#each kinds as k (k.kind)}
          {@render option(exclusionLabel(k.kind), k.videos, k.kind === kind, () => choose(k.kind))}
        {/each}
      </div>
    {/snippet}
  </FilterDropdown>
  <FilterDropdown text={channelId ? (current ? nameOf(current) : 'Kanal gewählt') : 'Alle Kanäle'}>
    {#snippet children(close)}
      {@const choose = (value) => { close(); search = ''; onchange({ kind, channelId: value }); }}
      <input class="tv-eingabe suche" type="text" placeholder="Kanal suchen" aria-label="Kanal suchen" bind:value={search} />
      <div class="liste">
        {@render option('Alle Kanäle', null, !channelId, () => choose(null))}
        {#each matches as c (c.channel_id)}
          {@render option(nameOf(c), c.videos, c.channel_id === channelId, () => choose(c.channel_id))}
        {/each}
      </div>
    {/snippet}
  </FilterDropdown>
</div>

<style>
  .filter { display: flex; flex-wrap: wrap; gap: var(--tv-a2); margin-bottom: var(--tv-a3); }
  .suche { width: 100%; box-sizing: border-box; margin-bottom: var(--tv-a2); }
  .liste { max-height: min(440px, 55vh); overflow-y: auto; }
  .wahl { display: flex; align-items: center; gap: var(--tv-a3); width: 100%; padding: 7px var(--tv-a2); border: 0;
          border-radius: var(--tv-ecke-klein); background: none; color: var(--tv-text-2); font: inherit;
          font-size: var(--tv-gr-klein); text-align: left; cursor: pointer; outline: 0; }
  .wahl:hover, .wahl:focus-visible { background: var(--tv-karte-2); color: var(--tv-text); }
  .wahl.gewaehlt { color: var(--tv-akzent); font-weight: 600; }
  .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
