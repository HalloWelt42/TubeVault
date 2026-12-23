<!--
  Steuerleiste einer Sammlung (Favoriten, Playlist, Verlauf): Suche, Stand,
  Sortierung, weitere Chip-Gruppen (children), rechts Zusatzknöpfe (rechts),
  Ansicht Liste/Kacheln und Auswählen. Gruppen ohne Werte entfallen.
-->
<script>
  import ChoiceMenu from '../common/ChoiceMenu.svelte';
  import SelectButton from '../common/SelectButton.svelte';
  import SortMenu from '../common/SortMenu.svelte';

  let {
    search = $bindable(''),
    placeholder = 'Suchen',
    states = null,          // [{ key, label, count }]
    state = $bindable(''),
    sorts = null,           // [{ key, label, title? }]
    sort = $bindable(''),
    view = $bindable(null), // 'liste' | 'kacheln' | null (kein Umschalter)
    onSelect = null,        // Auswählen-Knopf
    children,
    rechts,
  } = $props();

  const asOption = ({ key, label, count, title }) => ({ id: key, label, count, title });
</script>

<div class="tv-leiste">
  <input class="tv-eingabe suche" type="search" {placeholder} bind:value={search} />

  {#if states}
    <ChoiceMenu label="Sehstand" options={states.map(asOption)} selected={state} neutral={states[0].key} onpick={(o) => state = o.id} />
  {/if}

  {@render children?.()}

  <div class="tv-rechts">
    {#if sorts}<SortMenu options={sorts.map(asOption)} selected={sort} onpick={(o) => sort = o.id} />{/if}
    {@render rechts?.()}
    {#if view}
      <div class="ansicht" role="group" aria-label="Ansicht">
        <button class:an={view === 'liste'} onclick={() => view = 'liste'} title="Liste"><i class="fa-solid fa-list"></i></button>
        <button class:an={view === 'kacheln'} onclick={() => view = 'kacheln'} title="Kacheln"><i class="fa-solid fa-table-cells-large"></i></button>
      </div>
    {/if}
    {#if onSelect}
      <SelectButton onclick={onSelect} />
    {/if}
  </div>
</div>

<style>
  .suche { flex: 0 1 220px; min-width: 150px; }
  .ansicht { display: inline-flex; background: var(--tv-karte); border: 1px solid var(--tv-rand); border-radius: var(--tv-ecke); }
  .ansicht button { width: 38px; height: calc(var(--tv-hoehe) - 2px); border: 0; background: none; color: var(--tv-text-3); cursor: pointer;
                    border-radius: var(--tv-ecke-klein); }
  .ansicht button.an { background: var(--tv-karte-3); color: var(--tv-akzent); }
</style>
