<!--
  Bereiche der Suche mit Zahl der Treffer: Alles und jeder Bereich, der
  etwas gefunden hat (Videos ist immer da), rechts "Bei der Quelle suchen".
-->
<script>
  import { SECTIONS, SOURCE_SECTION } from '../../constants/searchChoices.js';

  /** sections: Overview.sections (Bereich -> { total, more }); active: Bereich oder null (Alles) */
  let { sections = {}, active = null, onchoose } = $props();

  let shown = $derived(SECTIONS.filter((s) => s.id === 'videos' || sections[s.id]?.total || s.id === active));
  const count = (id) => sections[id]?.total || 0;
</script>

<div class="tv-reiter bereiche" role="tablist">
  <button role="tab" aria-selected={!active} class:aktiv={!active} onclick={() => onchoose(null)}>
    <i class="fa-solid fa-layer-group"></i> Alles</button>
  {#each shown as section (section.id)}
    <button role="tab" aria-selected={active === section.id} class:aktiv={active === section.id}
            onclick={() => onchoose(section.id)} title={section.hint}>
      <i class="fa-solid {section.icon}"></i> {section.label}
      <span class="tv-zaehler">{count(section.id).toLocaleString('de-DE')}{sections[section.id]?.more ? '+' : ''}</span>
    </button>
  {/each}
  <button role="tab" aria-selected={active === SOURCE_SECTION.id} class="quelle" class:aktiv={active === SOURCE_SECTION.id}
          onclick={() => onchoose(SOURCE_SECTION.id)} title={SOURCE_SECTION.hint}>
    <i class="fa-solid {SOURCE_SECTION.icon}"></i> Bei der Quelle suchen</button>
</div>

<style>
  .bereiche { margin-bottom: var(--tv-a2); }
  .bereiche .quelle { margin-left: auto; color: var(--tv-akzent); }
</style>
