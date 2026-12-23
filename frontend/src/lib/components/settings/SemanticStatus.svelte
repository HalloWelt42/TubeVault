<!--
  Stand der Bedeutungssuche: ist der KI-Dienst da, wie viel ist eingebettet
  (Einstellungen, Tab KI). Ausgeschaltet erscheint nichts.
-->
<script>
  import { api } from '../../api/client.js';

  let { trigger } = $props();   // ändert sich, sobald eine KI-Einstellung gespeichert ist

  let semantic = $state(null);
  $effect(() => { trigger; api.getSemanticOverview().then((s) => semantic = s).catch(() => semantic = null); });

  const number = (n) => (n || 0).toLocaleString('de-DE');
  let open = $derived((semantic?.pending || 0) + (semantic?.passages_pending || 0));
</script>

{#if semantic?.enabled}
  <div class="stand tv-klein">
    <span class="tv-zustand {semantic.available ? 'fertig' : 'warnung'}">KI-Dienst {semantic.available ? 'erreichbar' : 'nicht erreichbar'}</span>
    <span class="tv-leise">{number(semantic.indexed)} Videos und {number(semantic.passages_indexed)} Textstellen eingebettet{open > 0 ? `, ${number(open)} offen` : ''}</span>
  </div>
{/if}

<style>
  .stand { display: flex; align-items: center; justify-content: space-between; gap: var(--tv-a3); padding: var(--tv-a3) var(--tv-a4); border-top: 1px solid var(--tv-rand); flex-wrap: wrap; }
</style>
