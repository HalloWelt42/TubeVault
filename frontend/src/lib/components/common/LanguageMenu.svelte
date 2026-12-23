<!--
  TubeVault - Sprachfilter (Suche, Kanäle): je Sprache Flagge, Name und Zähler,
  Mehrfachauswahl. Erscheint erst, wenn es etwas zu wählen gibt (mindestens zwei
  Sprachen oder eine Auswahl).
  counts: [{ code, count }] vom Backend, passend zu den übrigen Filtern.
-->
<script>
  import { languageCatalog, languageChoices, loadLanguages } from '../../utils/language.js';
  import ChoiceMenu from './ChoiceMenu.svelte';

  let { counts = [], selected = [], onchange } = $props();

  loadLanguages();
  let options = $derived(languageChoices($languageCatalog, counts, selected)
    .map((l) => ({ id: l.code, label: l.name, flag: l.flag, count: l.count ?? 0 })));

  const toggle = ({ id }) => onchange(selected.includes(id) ? selected.filter((c) => c !== id) : [...selected, id]);
</script>

{#if options.length > 1 || selected.length}
  <ChoiceMenu label="Sprache" {options} {selected} multi onpick={toggle} />
{/if}
