<!--
  Die Einstellungen eines Tabs aus dem Schema, je Zwischentitel (group) eine
  Karte. Einen Zwischentitel, der nur die einzige Zeile wiederholte, spart sie sich.
-->
<script>
  import SettingRow from './SettingRow.svelte';

  let { defs, values, onSave, extra = null } = $props();   // extra(name): Zusatz unten in der Karte

  let groups = $derived.by(() => {
    const byName = new Map();
    for (const def of defs) {
      const name = def.group || '';
      byName.set(name, [...(byName.get(name) || []), def]);
    }
    return [...byName];
  });
</script>

{#each groups as [name, rows] (name)}
  <section class="gruppe">
    {#if name && !(rows.length === 1 && rows[0].label === name)}<h3>{name}</h3>{/if}
    {#each rows as def (def.key)}
      <SettingRow {def} value={values[def.key] ?? def.default} onSave={(v) => onSave(def.key, v)} />
    {/each}
    {@render extra?.(name)}
  </section>
{/each}

<style>
  .gruppe { background: var(--tv-flaeche); border-radius: var(--tv-ecke); margin-bottom: var(--tv-a4); }
  .gruppe h3 { margin: 0; padding: var(--tv-a3) var(--tv-a4); font-size: var(--tv-gr-text); border-bottom: 1px solid var(--tv-rand); }
</style>
