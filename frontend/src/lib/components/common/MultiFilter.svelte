<!--
  TubeVault - Filter einer Videoliste: Suche, Art, Kanal, Kategorie, Schlagwörter,
  Sprache, Dauer, Sehstand. Jeder Filter ist ein Knopf mit seiner Wahl (ChoiceMenu);
  gesetzt wird die Reihe von der Seite (.tv-leiste), die Leiste selbst hat keine Fläche.
  children: weitere Knöpfe vor dem Zurücksetzen (Schlagwörter der Bibliothek).
  © HalloWelt42 – Private Nutzung
-->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../api/client.js';
  import { settings } from '../../stores/settings.js';
  import { parseLanguageList } from '../../utils/language.js';
  import { sameTag, tagKey } from '../../utils/tagKey.js';
  import { DURATION_RANGES, durationBounds, durationChoice, durationText } from '../../utils/durationRanges.js';
  import { WATCH_STATES, parseWatchStates } from '../../utils/watchStates.js';
  import ChoiceMenu from './ChoiceMenu.svelte';
  import LanguageMenu from './LanguageMenu.svelte';

  // Props
  let {
    showTypes = true,
    showChannels = true,
    showCategories = false,
    showTags = false,
    showSearch = false,
    showDuration = false,
    showWatchStates = false,    // Sehstand: ungesehen, angefangen, gesehen
    showMusic = false,
    // Sprache: Zähler je Sprache liefert die Seite ([{ code, count }], vom
    // Backend passend zu allen übrigen Filtern), die Auswahl kommt als
    // "languages" (kommagetrennt) zurück
    showLanguages = false,
    languageCounts = [],
    feedTab = 'active',
    // Startauswahl im Format von onchange ({ types, channels, categories,
    // keywords, search, durationMin, durationMax, watchStates, is_music,
    // languages }). Damit zeigt die Leiste von Anfang an genau das, was die
    // Seite filtert (z.B. gespeicherte Auswahl, Verweis).
    initial = null,
    onchange = () => {},
    children,
  } = $props();

  const fromList = (v) => (v ? String(v).split(',').filter(Boolean) : []);

  // Selektionen
  let selectedTypes = $state(fromList(initial?.types));
  let selectedChannels = $state(fromList(initial?.channels));
  let selectedCategories = $state(fromList(initial?.categories));
  let selectedTags = $state(fromList(initial?.keywords));
  let selectedLanguages = $state(parseLanguageList(initial?.languages));
  const startDuration = durationChoice(initial?.durationMin, initial?.durationMax);
  let selectedDurations = $state(startDuration.ranges);
  let selectedStates = $state(parseWatchStates(initial?.watchStates));
  let musicOnly = $state(!!initial?.is_music);
  let extraAudioOnly = $state(!!initial?.extra_audio);
  let customDurMin = $state(startDuration.from);
  let customDurMax = $state(startDuration.to);
  let customDurActive = $state(startDuration.custom);
  let searchText = $state(initial?.search || '');
  let searchTimer = null;

  // Dropdown-Daten
  let channels = $state([]);
  let categories = $state([]);
  let tags = $state([]);

  // Sind Shorts global ausgeschlossen, gibt es dafür auch keinen Filter
  const visibleTypes = $derived(
    VIDEO_TYPES.filter(t => t.id !== 'short' || $settings['shorts.exclude'] !== 'true')
  );

  const VIDEO_TYPES = [
    { id: 'video', label: 'Videos', icon: 'fa-solid fa-play' },
    { id: 'short', label: 'Shorts', icon: 'fa-solid fa-bolt' },
    { id: 'live', label: 'Live', icon: 'fa-solid fa-tower-broadcast' },
  ];

  // Einmalig laden - KEIN $effect (verhindert Reset bei Parent-Rerender)
  onMount(() => {
    loadChoices();
  });

  async function loadChoices() {
    if (showChannels) {
      try {
        // Im Feed-Modus: Kanäle aus Subscriptions/RSS, sonst aus Videos
        if (showTags) {
          channels = await api.getFeedChannels(feedTab) || [];
        } else {
          channels = await api.getVideoChannels() || [];
        }
      } catch { channels = []; }
    }
    if (showCategories) {
      try { categories = await api.getCategoriesFlat() || []; } catch { categories = []; }
    }
    if (showTags) {
      try { tags = await api.getFeedTags(feedTab) || []; } catch { tags = []; }
    }
  }

  // Tags neu laden (von aussen aufrufbar)
  export async function reloadTags(tab) {
    if (showTags) {
      try { tags = await api.getFeedTags(tab || feedTab) || []; } catch { tags = []; }
    }
  }

  // Ein geleertes Zahlenfeld liefert null, ein unberührtes ''
  const customSeconds = (v) => (v === '' || v == null || isNaN(v) ? null : Number(v) * 60);

  // Gewählte Dauer in Sekunden: eigene Werte (Minuten) oder die Spanne der Stufen
  let duration = $derived.by(() => {
    if (!customDurActive) return durationBounds(selectedDurations);
    return { durationMin: customSeconds(customDurMin), durationMax: customSeconds(customDurMax) };
  });

  function emitChange() {
    onchange({
      types: selectedTypes.length > 0 ? selectedTypes.join(',') : null,
      channels: selectedChannels.length > 0 ? selectedChannels.join(',') : null,
      categories: selectedCategories.length > 0 ? selectedCategories.join(',') : null,
      keywords: selectedTags.length > 0 ? selectedTags.join(',') : null,
      search: searchText.trim() || null,
      ...duration,
      watchStates: selectedStates.length > 0 ? selectedStates.join(',') : null,
      is_music: musicOnly || null,
      extra_audio: extraAudioOnly || null,
      languages: selectedLanguages.length > 0 ? selectedLanguages.join(',') : null,
    });
  }

  function toggleType(id) {
    selectedTypes = selectedTypes.includes(id)
      ? selectedTypes.filter(t => t !== id)
      : [...selectedTypes, id];
    emitChange();
  }

  function toggleChannel(chId) {
    selectedChannels = selectedChannels.includes(chId)
      ? selectedChannels.filter(c => c !== chId)
      : [...selectedChannels, chId];
    emitChange();
  }

  function toggleCategory(catId) {
    selectedCategories = selectedCategories.includes(catId)
      ? selectedCategories.filter(c => c !== catId)
      : [...selectedCategories, catId];
    emitChange();
  }

  // Schreibweise egal (utils/tagKey.js, Server: tag_index): "Militär" und "militär" sind ein Schlagwort
  function toggleTag(tag) {
    selectedTags = selectedTags.some(t => sameTag(t, tag))
      ? selectedTags.filter(t => !sameTag(t, tag))
      : [...selectedTags, tag];
    emitChange();
  }
  let selectedTagKeys = $derived(new Set(selectedTags.map(tagKey)));

  function chooseLanguages(list) {
    selectedLanguages = list;
    emitChange();
  }

  function toggleState(id) {
    selectedStates = selectedStates.includes(id)
      ? selectedStates.filter(s => s !== id)
      : [...selectedStates, id];
    emitChange();
  }

  function toggleDuration(id) {
    customDurActive = false;
    selectedDurations = selectedDurations.includes(id)
      ? selectedDurations.filter(d => d !== id)
      : [...selectedDurations, id];
    emitChange();
  }

  function applyCustomDuration() {
    if (customSeconds(customDurMin) == null && customSeconds(customDurMax) == null) {
      customDurActive = false;
    } else {
      customDurActive = true;
      selectedDurations = [];
    }
    emitChange();
  }

  function clearDuration() {
    selectedDurations = [];
    customDurMin = '';
    customDurMax = '';
    customDurActive = false;
    emitChange();
  }

  function clearAll() {
    selectedTypes = [];
    selectedChannels = [];
    selectedCategories = [];
    selectedTags = [];
    selectedLanguages = [];
    selectedDurations = [];
    selectedStates = [];
    customDurMin = '';
    customDurMax = '';
    customDurActive = false;
    musicOnly = false;
    extraAudioOnly = false;
    searchText = '';
    emitChange();
  }

  function onSearchInput(val) {
    searchText = val;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => emitChange(), 300);
  }

  let hasActive = $derived(
    selectedTypes.length > 0 || selectedChannels.length > 0 ||
    selectedCategories.length > 0 || selectedTags.length > 0 || selectedLanguages.length > 0 ||
    selectedDurations.length > 0 || customDurActive || searchText.trim().length > 0 ||
    selectedStates.length > 0 || musicOnly || extraAudioOnly
  );

  // Art: Videos, Shorts, Live; in der Bibliothek dazu Musik und Nachvertont
  let typeOptions = $derived([
    ...visibleTypes,
    ...(showMusic ? [{ id: 'musik', label: 'Musik', icon: 'fa-solid fa-music' },
                     { id: 'nachvertont', label: 'Nachvertont', icon: 'fa-solid fa-language', title: 'Nur Videos mit zusätzlicher Tonspur' }] : []),
  ]);
  let typeSelection = $derived([...selectedTypes, ...(musicOnly ? ['musik'] : []), ...(extraAudioOnly ? ['nachvertont'] : [])]);

  function pickType({ id }) {
    if (id === 'musik') { musicOnly = !musicOnly; emitChange(); }
    else if (id === 'nachvertont') { extraAudioOnly = !extraAudioOnly; emitChange(); }
    else toggleType(id);
  }

  let channelOptions = $derived(channels.map((c) => ({ id: c.channel_id, label: c.channel_name || c.channel_id, count: c.count ?? 0 })));
  let categoryOptions = $derived(categories.map((c) => ({ id: String(c.id), label: c.name, count: c.video_count || 0 })));
  let tagOptions = $derived(tags.map((t) => ({ id: tagKey(t.key ?? t.tag), label: t.tag, count: t.count ?? 0 })));
  // Eigene Werte (von-bis) stehen wie eine gewählte Stufe im Knopf
  let durationOptions = $derived([...DURATION_RANGES.map((r) => ({ id: r.id, label: r.label })),
                                  ...(customDurActive ? [{ id: 'eigen', label: durationText(duration) }] : [])]);
  let durationSelection = $derived(customDurActive ? ['eigen'] : selectedDurations);

  export function reset() { clearAll(); }
</script>

{#snippet customDuration()}
  <div class="dur-custom" class:active={customDurActive}>
    <input type="number" class="dur-input" placeholder="von" min="0"
           bind:value={customDurMin}
           onchange={applyCustomDuration} title="Min. Dauer (Minuten)" />
    <span class="dur-sep">-</span>
    <input type="number" class="dur-input" placeholder="bis" min="0"
           bind:value={customDurMax}
           onchange={applyCustomDuration} title="Max. Dauer (Minuten)" />
    <span class="dur-unit">Min</span>
    {#if customDurActive}
      <button class="dur-clear" onclick={clearDuration} title="Eigene Dauer löschen">
        <i class="fa-solid fa-xmark"></i>
      </button>
    {/if}
  </div>
{/snippet}

<div class="multi-filter">
  {#if showSearch}
    <label class="filter-search">
      <i class="fa-solid fa-magnifying-glass search-icon"></i>
      <input type="text" placeholder="Suchen" value={searchText} oninput={(e) => onSearchInput(e.target.value)} />
      {#if searchText}
        <button class="search-clear" onclick={() => { searchText = ''; emitChange(); }} title="Suche leeren" aria-label="Suche leeren">
          <i class="fa-solid fa-xmark"></i></button>
      {/if}
    </label>
  {/if}
  {#if showTypes}<ChoiceMenu label="Art" options={typeOptions} selected={typeSelection} multi onpick={pickType} />{/if}
  {#if showChannels && channels.length}
    <ChoiceMenu label="Kanal" options={channelOptions} selected={selectedChannels} multi onpick={(o) => toggleChannel(o.id)} />
  {/if}
  {#if showCategories && categories.length}
    <ChoiceMenu label="Kategorie" options={categoryOptions} selected={selectedCategories} multi onpick={(o) => toggleCategory(o.id)} />
  {/if}
  {#if showTags && tags.length}
    <ChoiceMenu label="Schlagwörter" options={tagOptions} selected={[...selectedTagKeys]} multi wide onpick={(o) => toggleTag(o.label)} />
  {/if}
  {@render children?.()}
  {#if showLanguages}<LanguageMenu counts={languageCounts} selected={selectedLanguages} onchange={chooseLanguages} />{/if}
  {#if showDuration}
    <ChoiceMenu label="Dauer" options={durationOptions} selected={durationSelection} multi
                onpick={(o) => o.id === 'eigen' ? clearDuration() : toggleDuration(o.id)}>{@render customDuration()}</ChoiceMenu>
  {/if}
  {#if showWatchStates}
    <ChoiceMenu label="Sehstand" options={WATCH_STATES} selected={selectedStates} multi onpick={(o) => toggleState(o.id)} />
  {/if}
  {#if hasActive}
    <button class="tv-knopf ohne symbol" onclick={clearAll} title="Alle Filter zurücksetzen" aria-label="Alle Filter zurücksetzen">
      <i class="fa-solid fa-filter-circle-xmark"></i></button>
  {/if}
</div>

<style>
  .multi-filter { display: contents; }
  .filter-search {
    flex: 0 1 220px; min-width: 150px; display: flex; align-items: center; gap: var(--tv-a2); height: var(--tv-hoehe);
    padding: 0 var(--tv-a2) 0 var(--tv-a3); cursor: text;
    background: var(--tv-karte); border: 1px solid var(--tv-rand); border-radius: var(--tv-ecke);
  }
  .filter-search:focus-within { border-color: rgba(var(--tv-akzent-rgb), 0.6); }
  .search-icon { color: var(--tv-text-3); }
  .filter-search input {
    flex: 1; min-width: 0; border: none; background: none; outline: none;
    color: var(--tv-text); font: inherit; font-size: var(--tv-gr-klein);
  }
  .filter-search input::placeholder { color: var(--tv-text-3); }
  .search-clear { background: none; border: none; color: var(--tv-text-3); cursor: pointer; padding: 2px 4px; }
  .search-clear:hover { color: var(--tv-text); }

  /* Eigene Dauer von-bis */
  .dur-custom {
    display: flex; align-items: center; gap: 4px; height: var(--tv-hoehe); margin-top: var(--tv-a1); padding: 0 var(--tv-a2);
    background: var(--tv-flaeche); border: 1px solid var(--tv-rand); border-radius: var(--tv-ecke);
  }
  .dur-custom.active { border-color: rgba(var(--tv-akzent-rgb), 0.55); }
  .dur-input {
    flex: 1; width: 52px; border: none; background: none; outline: none; text-align: center;
    color: var(--tv-text); font-family: var(--tv-schrift-zahl); font-size: var(--tv-gr-klein);
    -moz-appearance: textfield;
  }
  .dur-input::placeholder { color: var(--tv-text-3); font-family: var(--tv-schrift); }
  .dur-input::-webkit-inner-spin-button,
  .dur-input::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
  .dur-sep, .dur-unit { color: var(--tv-text-3); font-size: var(--tv-gr-klein); }
  .dur-clear { background: none; border: none; color: var(--tv-text-3); cursor: pointer; padding: 2px 4px; }
  .dur-clear:hover { color: var(--tv-gefahr); }
</style>
