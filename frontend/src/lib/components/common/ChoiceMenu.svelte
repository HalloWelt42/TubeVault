<!--
  TubeVault - Auswahl in der Filterleiste (TV-10)

  Ein Knopf mit Name und Wahl, darunter die Liste: für Filter, Zeitraum, Stand
  und Sortierung überall dasselbe. Lange Listen bekommen ein Suchfeld.

  Parameter:
    label      Name ("Kanal")
    icon       Symbol anstelle des Namens; er steht dann im Titel
    options    [{ id, label, count?, icon?, flag?, title?, hint?, style? }]
    selected   gewählte Kennungen (Liste, multi) oder eine Kennung
    multi      mehrere wählbar; die Liste bleibt dann offen
    neutral    Kennung, die "nichts gewählt" bedeutet (nur ohne multi)
    showValue  den Wert auch bei neutraler Wahl zeigen (Sortierung, Zeitraum)
    onpick     bekommt die angetippte Option
    limit      so viele zeigen, bis gesucht wird
    children   weiterer Inhalt unter der Liste
-->
<script>
  import FilterDropdown from './FilterDropdown.svelte';

  let { label, icon = '', options = [], selected = [], multi = false, neutral = undefined, showValue = false, onpick = () => {},
        limit = 60, title = undefined, wide = false, children: extra } = $props();

  const SEARCH_FROM = 9;   // ab so vielen Einträgen mit Suchfeld

  let search = $state('');

  let chosenIds = $derived(multi ? selected : selected === neutral ? [] : [selected]);
  let chosen = $derived(options.filter((o) => (multi ? selected.includes(o.id) : o.id === selected)));
  let value = $derived.by(() => {
    if (!multi) return chosenIds.length || showValue ? chosen[0]?.label || '' : '';
    if (selected.length > 1) return String(selected.length);
    return selected.length ? chosen[0]?.label || '1' : '';
  });
  let shown = $derived.by(() => {
    const needle = search.trim().toLocaleLowerCase('de');
    if (needle) return options.filter((o) => o.label.toLocaleLowerCase('de').includes(needle)).slice(0, limit);
    const first = options.slice(0, limit);
    return [...chosen.filter((o) => !first.includes(o)), ...first];   // Gewähltes bleibt sichtbar
  });

  function pick(option, close) {
    onpick(option);
    if (multi) return;
    search = '';
    close();
  }
</script>

<FilterDropdown {label} {icon} {value} active={chosenIds.length > 0} {title} {wide}>
  {#snippet children(close)}
    {#if options.length >= SEARCH_FROM}
      <input class="tv-eingabe suche" type="text" placeholder="Suchen ({options.length.toLocaleString('de-DE')})"
             aria-label="{label} suchen" bind:value={search} />
    {/if}
    <div class="liste" role="listbox" aria-label={label} aria-multiselectable={multi}>
      {#each shown as o (o.id)}
        {@const on = multi ? selected.includes(o.id) : o.id === selected}
        <button class="wahl" class:an={on} role="option" aria-selected={on} title={o.title} onclick={() => pick(o, close)}>
          <i class="marke fa-{multi ? (on ? 'solid fa-square-check' : 'regular fa-square') : 'solid fa-check'}" class:leer={!multi && !on}></i>
          {#if o.icon}<i class="symbol {o.icon}" style={o.style}></i>{:else if o.flag}<span class="symbol" aria-hidden="true">{o.flag}</span>{/if}
          <span class="name">{o.label}</span>
          {#if o.count != null}<span class="zahl">{o.count.toLocaleString('de-DE')}</span>{:else if o.hint}<span class="hinweis">{o.hint}</span>{/if}
        </button>
      {:else}
        <span class="nichts">Nichts gefunden</span>
      {/each}
      {#if !search && options.length > limit}<span class="nichts">Alle {options.length.toLocaleString('de-DE')} über die Suche</span>{/if}
    </div>
    {@render extra?.()}
  {/snippet}
</FilterDropdown>

<style>
  .suche { width: 100%; box-sizing: border-box; margin-bottom: var(--tv-a1); }
  .liste { max-height: min(400px, 55vh); overflow-y: auto; }
  .wahl { display: flex; align-items: center; gap: var(--tv-a2); width: 100%; min-height: var(--tv-hoehe); padding: 0 var(--tv-a2); border: 0;
          border-radius: var(--tv-ecke-klein); background: none; color: var(--tv-text-2); font: inherit;
          font-size: var(--tv-gr-klein); text-align: left; cursor: pointer; outline: 0; }
  .wahl:hover, .wahl:focus-visible { background: var(--tv-karte-2); color: var(--tv-text); }
  .wahl.an { color: var(--tv-akzent); font-weight: 600; }
  .marke { flex: none; width: 16px; text-align: center; }
  .marke.leer { visibility: hidden; }
  .symbol { flex: none; width: 20px; text-align: center; color: var(--medaille, inherit); }
  .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .zahl, .hinweis { flex: none; color: var(--tv-text-3); font-weight: 500; }
  .nichts { display: block; padding: var(--tv-a2); color: var(--tv-text-3); font-size: var(--tv-gr-klein); }
</style>
