<!--
  TubeVault – MultiFilter v1.5.52
  Wiederverwendbare Filter-Leiste: Typ, Kanal, Kategorie, Tags (Mehrfachauswahl)
  © HalloWelt42 – Private Nutzung
-->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../api/client.js';
  import { settings } from '../../stores/settings.js';
  import { languageCatalog, languageChoices, languageInfo, loadLanguages, parseLanguageList } from '../../utils/language.js';
  import { sameTag, tagKey } from '../../utils/tagKey.js';
  import { DURATION_RANGES, durationBounds, durationChoice, durationText } from '../../utils/durationRanges.js';
  import { WATCH_STATES, parseWatchStates } from '../../utils/watchStates.js';
  import FilterDropdown from './FilterDropdown.svelte';

  // Props
  let {
    showTypes = true,
    showChannels = true,
    showCategories = false,
    showTags = false,
    showSearch = false,
    showDuration = false,
    durationAsMenu = false,     // Dauer als Aufklappliste statt als Reihe von Knöpfen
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

  // Suchfelder in Dropdowns
  let channelSearch = $state('');
  let categorySearch = $state('');
  let tagSearch = $state('');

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
    if (showLanguages) loadLanguages();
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

  function toggleLanguage(code) {
    selectedLanguages = selectedLanguages.includes(code)
      ? selectedLanguages.filter(l => l !== code)
      : [...selectedLanguages, code];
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
    channelSearch = '';
    categorySearch = '';
    tagSearch = '';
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

  let filteredChannels = $derived(
    channelSearch
      ? channels.filter(c => (c.channel_name || c.channel_id).toLowerCase().includes(channelSearch.toLowerCase()))
      : channels
  );

  let filteredCategories = $derived(
    categorySearch
      ? categories.filter(c => c.name.toLowerCase().includes(categorySearch.toLowerCase()))
      : categories
  );

  // Tags: Suche durchsucht ALLE Tags, ohne Suche Top 50
  let filteredTags = $derived(
    tagSearch
      ? tags.filter(t => t.tag.toLowerCase().includes(tagSearch.toLowerCase()))
      : tags.slice(0, 50)
  );

  // Sprachen mit Zählern (gewählte bleiben sichtbar, auch ohne Treffer)
  let languageOptions = $derived(languageChoices($languageCatalog, languageCounts, selectedLanguages));

  const stateLabels = (ids) => WATCH_STATES.filter((s) => ids.includes(s.id)).map((s) => s.label).join(', ');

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
    <div class="filter-search">
      <i class="fa-solid fa-magnifying-glass search-icon"></i>
      <input type="text" placeholder="Suchen…" value={searchText}
             oninput={(e) => onSearchInput(e.target.value)} />
      {#if searchText}
        <button class="search-clear" onclick={() => { searchText = ''; emitChange(); }}>
          <i class="fa-solid fa-xmark"></i>
        </button>
      {/if}
    </div>
  {/if}

  <!-- Typ-Chips -->
  {#if showTypes}
    <div class="filter-group">
      <span class="filter-label">Art</span>
      <div class="chip-row">
        {#each visibleTypes as vt}
          <button class="filter-chip" class:active={selectedTypes.includes(vt.id)}
                  onclick={() => toggleType(vt.id)}>
            <i class={vt.icon}></i> {vt.label}
          </button>
        {/each}
        {#if showMusic}
          <button class="filter-chip music-chip" class:active={musicOnly}
                  onclick={() => { musicOnly = !musicOnly; emitChange(); }}>
            <i class="fa-solid fa-music"></i> Musik
          </button>
          <button class="filter-chip music-chip" class:active={extraAudioOnly}
                  title="Nur Videos mit zusätzlicher Tonspur (nachvertont)"
                  onclick={() => { extraAudioOnly = !extraAudioOnly; emitChange(); }}>
            <i class="fa-solid fa-language"></i> Nachvertont
          </button>
        {/if}
      </div>
    </div>
  {/if}

  <!-- Dauer: Reihe von Knöpfen -->
  {#if showDuration && !durationAsMenu}
    <div class="filter-group dur-group">
      <span class="filter-label">Dauer</span>
      <div class="chip-row">
        {#each DURATION_RANGES as dr}
          <button class="filter-chip" class:active={!customDurActive && selectedDurations.includes(dr.id)}
                  onclick={() => toggleDuration(dr.id)}>
            <i class="fa-solid fa-clock"></i> {dr.label}
          </button>
        {/each}
      </div>
      {@render customDuration()}
    </div>
  {/if}

  <!-- Kanal-Dropdown -->
  {#if showChannels && channels.length > 0}
    <div class="filter-group">
      <span class="filter-label">Kanal</span>
      <FilterDropdown text={selectedChannels.length === 0 ? 'Alle Kanäle' : `${selectedChannels.length} ausgewählt`}>
        {#if channels.length > 6}
          <input class="dd-search" type="text" placeholder="Kanal suchen…"
                 value={channelSearch} oninput={(e) => channelSearch = e.target.value} />
        {/if}
        <div class="dd-list">
          {#each filteredChannels as ch (ch.channel_id)}
            <div class="dd-option" class:selected={selectedChannels.includes(ch.channel_id)}
                 onclick={() => toggleChannel(ch.channel_id)} role="option" tabindex="-1">
              <input type="checkbox" checked={selectedChannels.includes(ch.channel_id)} tabindex="-1" />
              <span class="dd-name">{ch.channel_name || ch.channel_id}</span>
              <span class="dd-count">{(ch.count ?? 0).toLocaleString('de-DE')}</span>
            </div>
          {/each}
          {#if filteredChannels.length === 0}
            <span class="dd-empty">Kein Kanal gefunden</span>
          {/if}
        </div>
      </FilterDropdown>
    </div>
  {/if}

  <!-- Kategorie-Dropdown -->
  {#if showCategories && categories.length > 0}
    <div class="filter-group">
      <span class="filter-label">Kategorie</span>
      <FilterDropdown text={selectedCategories.length === 0 ? 'Alle Kategorien' : `${selectedCategories.length} ausgewählt`}>
        {#if categories.length > 6}
          <input class="dd-search" type="text" placeholder="Kategorie suchen…"
                 value={categorySearch} oninput={(e) => categorySearch = e.target.value} />
        {/if}
        <div class="dd-list">
          {#each filteredCategories as cat (cat.id)}
            <div class="dd-option" class:selected={selectedCategories.includes(String(cat.id))}
                 onclick={() => toggleCategory(String(cat.id))} role="option" tabindex="-1">
              <input type="checkbox" checked={selectedCategories.includes(String(cat.id))} tabindex="-1" />
              <span class="dd-name">{cat.name}</span>
              {#if cat.video_count}<span class="dd-count">{cat.video_count}</span>{/if}
            </div>
          {/each}
          {#if filteredCategories.length === 0}
            <span class="dd-empty">Keine Kategorie gefunden</span>
          {/if}
        </div>
      </FilterDropdown>
    </div>
  {/if}

  <!-- Tag-Dropdown (Mehrfachauswahl, durchsuchbar) -->
  {#if showTags && tags.length > 0}
    <div class="filter-group">
      <span class="filter-label">Schlagwörter</span>
      <FilterDropdown text={selectedTags.length === 0 ? 'Alle Tags' : `${selectedTags.length} ausgewählt`} wide={true}>
        <input class="dd-search" type="text" placeholder="Tag suchen… ({tags.length} gesamt)"
               value={tagSearch} oninput={(e) => tagSearch = e.target.value} />
        <div class="dd-list">
          {#each filteredTags as t (t.key ?? t.tag)}
            <div class="dd-option" class:selected={selectedTagKeys.has(tagKey(t.key ?? t.tag))}
                 onclick={() => toggleTag(t.tag)} role="option" tabindex="-1">
              <input type="checkbox" checked={selectedTagKeys.has(tagKey(t.key ?? t.tag))} tabindex="-1" />
              <span class="dd-name">{t.tag}</span>
              <span class="dd-count">{(t.count ?? 0).toLocaleString('de-DE')}</span>
            </div>
          {/each}
          {#if filteredTags.length === 0}
            <span class="dd-empty">Kein Tag gefunden</span>
          {/if}
          {#if !tagSearch && tags.length > 50}
            <span class="dd-hint">Suche zeigt alle {tags.length} Tags</span>
          {/if}
        </div>
      </FilterDropdown>
    </div>
  {/if}

  <!-- Sprach-Dropdown (Mehrfachauswahl, mit Zählern) -->
  {#if showLanguages && languageOptions.length > 0}
    <div class="filter-group">
      <span class="filter-label">Sprache</span>
      <FilterDropdown text={selectedLanguages.length === 0 ? 'Alle Sprachen' : selectedLanguages.length === 1 ? languageInfo($languageCatalog, selectedLanguages[0]).name : `${selectedLanguages.length} ausgewählt`}>
        <div class="dd-list">
          {#each languageOptions as lang (lang.code)}
            <div class="dd-option" class:selected={selectedLanguages.includes(lang.code)}
                 onclick={() => toggleLanguage(lang.code)} role="option" tabindex="-1">
              <input type="checkbox" checked={selectedLanguages.includes(lang.code)} tabindex="-1" />
              <span class="dd-flagge" aria-hidden="true">{lang.flag || ''}</span>
              <span class="dd-name">{lang.name}</span>
              <span class="dd-count">{(lang.count ?? 0).toLocaleString('de-DE')}</span>
            </div>
          {/each}
        </div>
      </FilterDropdown>
    </div>
  {/if}

  <!-- Dauer: Aufklappliste -->
  {#if showDuration && durationAsMenu}
    <div class="filter-group">
      <span class="filter-label">Dauer</span>
      <FilterDropdown text={durationText(duration) || 'Jede Dauer'}>
        <div class="dd-list">
          {#each DURATION_RANGES as dr}
            {@const chosen = !customDurActive && selectedDurations.includes(dr.id)}
            <div class="dd-option" class:selected={chosen} onclick={() => toggleDuration(dr.id)} role="option" tabindex="-1">
              <input type="checkbox" checked={chosen} tabindex="-1" />
              <span class="dd-name">{dr.label}</span>
            </div>
          {/each}
        </div>
        {@render customDuration()}
      </FilterDropdown>
    </div>
  {/if}

  <!-- Sehstand -->
  {#if showWatchStates}
    <div class="filter-group">
      <span class="filter-label">Sehstand</span>
      <FilterDropdown text={selectedStates.length === 0 ? 'Alle' : stateLabels(selectedStates)}>
        <div class="dd-list">
          {#each WATCH_STATES as ws}
            <div class="dd-option" class:selected={selectedStates.includes(ws.id)}
                 onclick={() => toggleState(ws.id)} role="option" tabindex="-1">
              <input type="checkbox" checked={selectedStates.includes(ws.id)} tabindex="-1" />
              <span class="dd-name">{ws.label}</span>
            </div>
          {/each}
        </div>
      </FilterDropdown>
    </div>
  {/if}

  {#if hasActive}
    <button class="filter-reset" onclick={clearAll}>
      <i class="fa-solid fa-xmark"></i> Zurücksetzen
    </button>
  {/if}
</div>

<!-- Aktive Filter-Chips mit x zum Entfernen -->
{#if hasActive}
  <div class="active-badges">
    {#each selectedTypes as t}
      <button class="fbadge type" onclick={() => toggleType(t)}>
        {VIDEO_TYPES.find(v => v.id === t)?.label || t} <i class="fa-solid fa-xmark"></i>
      </button>
    {/each}
    {#each selectedChannels as chId}
      <button class="fbadge channel" onclick={() => toggleChannel(chId)}>
        {channels.find(c => c.channel_id === chId)?.channel_name || chId} <i class="fa-solid fa-xmark"></i>
      </button>
    {/each}
    {#each selectedCategories as catId}
      <button class="fbadge category" onclick={() => toggleCategory(catId)}>
        {categories.find(c => String(c.id) === catId)?.name || catId} <i class="fa-solid fa-xmark"></i>
      </button>
    {/each}
    {#each selectedTags as tag}
      <button class="fbadge tag" onclick={() => toggleTag(tag)}>
        <i class="fa-solid fa-tag"></i> {tag} <i class="fa-solid fa-xmark"></i>
      </button>
    {/each}
    {#if durationAsMenu && durationText(duration)}
      <button class="fbadge neutral" onclick={clearDuration}>
        {durationText(duration)} <i class="fa-solid fa-xmark"></i>
      </button>
    {/if}
    {#each selectedStates as id}
      <button class="fbadge neutral" onclick={() => toggleState(id)}>
        {stateLabels([id])} <i class="fa-solid fa-xmark"></i>
      </button>
    {/each}
    {#each selectedLanguages as code}
      {@const lang = languageInfo($languageCatalog, code)}
      <button class="fbadge neutral" onclick={() => toggleLanguage(code)}>
        {#if lang.flag}<span aria-hidden="true">{lang.flag}</span>{/if} {lang.name} <i class="fa-solid fa-xmark"></i>
      </button>
    {/each}
  </div>
{/if}

<style>
  /* Gestaltung nach mockups/stil.css: .filter, .chip, .eingabe */
  .multi-filter {
    display: flex; align-items: center; gap: var(--tv-a2) var(--tv-a4); flex-wrap: wrap;
    padding: var(--tv-a3) var(--tv-a4); background: var(--tv-flaeche);
    border-radius: var(--tv-ecke); margin-bottom: var(--tv-a3);
  }
  .filter-group { display: flex; align-items: center; gap: var(--tv-a2); flex-wrap: wrap; }
  .filter-label {
    font-size: var(--tv-gr-marke); font-weight: 700; letter-spacing: 0.1em;
    text-transform: uppercase; color: var(--tv-text-3); white-space: nowrap;
  }

  .filter-search {
    display: flex; align-items: center; gap: var(--tv-a2); height: 40px; width: 260px;
    padding: 0 var(--tv-a2) 0 var(--tv-a3);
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

  .chip-row { display: flex; flex-wrap: wrap; gap: var(--tv-a2); }
  .filter-chip {
    display: inline-flex; align-items: center; gap: 7px; height: 34px; padding: 0 var(--tv-a3);
    background: var(--tv-karte); border: 1px solid var(--tv-rand); border-radius: var(--tv-ecke);
    color: var(--tv-text-2); font: inherit; font-size: var(--tv-gr-klein); font-weight: 500;
    cursor: pointer; white-space: nowrap;
    transition: color var(--tv-schnell), border-color var(--tv-schnell), background var(--tv-schnell);
  }
  .filter-chip:hover { color: var(--tv-text); border-color: var(--tv-rand-stark); }
  .filter-chip.active {
    background: rgba(var(--tv-akzent-rgb), 0.12); border-color: rgba(var(--tv-akzent-rgb), 0.55); color: var(--tv-akzent);
  }
  .filter-chip.music-chip:first-of-type { margin-left: var(--tv-a2); }

  /* Inhalt der Aufklapplisten (Knopf und Fläche: FilterDropdown) */
  .dd-search {
    width: 100%; height: 36px; padding: 0 var(--tv-a3); margin-bottom: var(--tv-a1);
    background: var(--tv-flaeche); border: 1px solid var(--tv-rand); border-radius: var(--tv-ecke);
    color: var(--tv-text); font: inherit; font-size: var(--tv-gr-klein); outline: none;
  }
  .dd-search:focus { border-color: rgba(var(--tv-akzent-rgb), 0.6); }
  .dd-list { max-height: 300px; overflow-y: auto; display: flex; flex-direction: column; gap: 1px; }
  .dd-option {
    display: flex; align-items: center; gap: var(--tv-a2); padding: 7px var(--tv-a2);
    border-radius: var(--tv-ecke-klein); cursor: pointer; user-select: none;
    font-size: var(--tv-gr-klein); color: var(--tv-text-2);
  }
  .dd-option:hover { background: var(--tv-karte-2); color: var(--tv-text); }
  .dd-option.selected { background: rgba(var(--tv-akzent-rgb), 0.12); color: var(--tv-akzent); font-weight: 600; }
  .dd-option input[type="checkbox"] { accent-color: var(--tv-akzent); width: 15px; height: 15px; flex-shrink: 0; pointer-events: none; }
  .dd-name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .dd-count {
    min-width: 22px; height: 20px; padding: 0 6px; display: inline-grid; place-items: center; flex-shrink: 0;
    font-family: var(--tv-schrift-zahl); font-size: var(--tv-gr-marke); font-weight: 600;
    background: var(--tv-karte-2); color: var(--tv-text-2); border-radius: var(--tv-ecke-klein);
  }
  .dd-empty, .dd-hint { display: block; padding: var(--tv-a3); text-align: center; color: var(--tv-text-3); font-size: var(--tv-gr-klein); }

  .filter-reset {
    margin-left: auto; height: 34px; padding: 0 var(--tv-a3);
    background: none; border: 1px solid transparent; border-radius: var(--tv-ecke);
    color: var(--tv-text-2); font: inherit; font-size: var(--tv-gr-klein); cursor: pointer;
  }
  .filter-reset:hover { color: var(--tv-gefahr); background: rgba(var(--tv-gefahr-rgb), 0.08); }

  /* Gewählte Filter einzeln entfernbar */
  .active-badges { display: flex; gap: var(--tv-a2); flex-wrap: wrap; margin-bottom: var(--tv-a3); }
  .fbadge {
    display: inline-flex; align-items: center; gap: 6px; height: 30px; padding: 0 var(--tv-a3);
    border: 1px solid transparent; border-radius: var(--tv-ecke);
    font: inherit; font-size: var(--tv-gr-klein); font-weight: 600; cursor: pointer;
  }
  .fbadge.type { background: rgba(var(--tv-akzent-rgb), 0.12); color: var(--tv-akzent); }
  .fbadge.channel { background: rgba(192, 132, 252, 0.14); color: var(--tv-art-musik); }
  .fbadge.category { background: rgba(var(--tv-warnung-rgb), 0.14); color: var(--tv-warnung); }
  .fbadge.tag { background: rgba(var(--tv-erfolg-rgb), 0.14); color: var(--tv-erfolg); }
  .fbadge.neutral { background: var(--tv-karte-2); color: var(--tv-text); }
  .dd-flagge { width: 20px; flex-shrink: 0; text-align: center; font-size: 15px; }
  .fbadge:hover { border-color: currentColor; }

  /* Eigene Dauer von-bis */
  .dur-custom {
    display: flex; align-items: center; gap: 4px; height: 34px; padding: 0 var(--tv-a2);
    background: var(--tv-karte); border: 1px solid var(--tv-rand); border-radius: var(--tv-ecke);
  }
  .dur-custom.active { border-color: rgba(var(--tv-akzent-rgb), 0.55); }
  .dd-list + .dur-custom { margin-top: var(--tv-a2); }
  .dur-input {
    width: 52px; border: none; background: none; outline: none; text-align: center;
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
