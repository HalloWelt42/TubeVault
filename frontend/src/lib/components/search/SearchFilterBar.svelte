<!--
  Filter der Suche: Sprachen (mit Zählern), Länge, Zeitraum, Ort, Stand,
  rechts Ordnung und Sinngemäß (Genauigkeit der Bedeutungssuche). Jeder Filter
  ist ein Menüknopf mit seiner Wahl; Gewähltes ist hervorgehoben.
  Angaben im Suchtext (länge:>20 ...) gehen vor - die Suche meldet sie in
  effective zurück, dann steht hier, was wirkt.
-->
<script>
  import { settings } from '../../stores/settings.js';
  import { LENGTHS, LOCATIONS, ORDERS, PERIODS, PRECISIONS, STATES } from '../../constants/searchChoices.js';
  import ChoiceMenu from '../common/ChoiceMenu.svelte';
  import LanguageMenu from '../common/LanguageMenu.svelte';

  /** filters: searchState-Filter; effective: wirksame Filter vom Backend (SearchFilters) */
  let { filters, effective = null, languageCounts = [], onchange } = $props();

  const FROM_TEXT = 'suchtext';
  let meaningAvailable = $derived($settings['ai.enabled'] === 'true');
  let defaultPrecision = $derived($settings['ai.precision'] || 'ausgewogen');

  // Angaben aus dem Suchtext, die ein Feld der Seite überdecken
  let fromText = $derived({
    laenge: effective && (effective.min_seconds != null || effective.max_seconds != null),
    zeitraum: effective && (effective.year_from != null || effective.year_to != null),
    ort: effective && effective.location && effective.location !== filters.ort,
  });

  const DEFS = [
    { key: 'laenge', label: 'Länge', list: LENGTHS, none: 'alle' },
    { key: 'zeitraum', label: 'Zeitraum', list: PERIODS, none: 'jederzeit' },
    { key: 'ort', label: 'Ort', list: LOCATIONS, none: 'alle' },
    { key: 'stand', label: 'Stand', list: STATES, none: 'alle' },
  ];

  function set(key, value) {
    onchange({ ...filters, [key]: value });
  }

  const asOption = ({ id, label, hint }) => ({ id, label, hint });
  const optionsOf = (def) => [{ id: null, label: def.none.charAt(0).toUpperCase() + def.none.slice(1) }, ...def.list.map(asOption),
                              ...(fromText[def.key] ? [{ id: FROM_TEXT, label: 'aus dem Suchtext' }] : [])];
</script>

<div class="tv-leiste">
  <LanguageMenu counts={languageCounts} selected={filters.sprache} onchange={(list) => set('sprache', list)} />
  {#each DEFS as def (def.key)}
    <ChoiceMenu label={def.label} options={optionsOf(def)} selected={fromText[def.key] ? FROM_TEXT : filters[def.key] ?? null} neutral={null}
                onpick={(o) => { if (o.id !== FROM_TEXT) set(def.key, o.id); }} />
  {/each}
  <div class="tv-rechts">
    <ChoiceMenu label="Ordnung" options={ORDERS.map(asOption)} selected={filters.ordnung} neutral="passend" showValue onpick={(o) => set('ordnung', o.id)} />
    {#if meaningAvailable}
      <ChoiceMenu label="Sinngemäß" title="Findet auch Verwandtes ohne das Wort" options={PRECISIONS.map(asOption)} selected={filters.genau || defaultPrecision}
                  neutral={filters.genau ? undefined : defaultPrecision} showValue onpick={(o) => set('genau', o.id === defaultPrecision ? null : o.id)} />
    {/if}
  </div>
</div>
