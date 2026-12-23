<!--
  Ressourcen (Einstellungen): woran TubeVault hängt, ob es da ist, was es bedeutet und wie man es einrichtet.
  Alle Texte und Zustände liefert das Backend (services/resources.py).
-->
<script>
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { resourceSpace, resourceSummary } from '../../utils/resources.js';

  let { onOpenTab } = $props();

  const STATES = {
    ok: { icon: 'fa-circle-check', kind: 'fertig' },
    warnung: { icon: 'fa-triangle-exclamation', kind: 'warnung' },
    fehlt: { icon: 'fa-circle-xmark', kind: 'fehler' },
    aus: { icon: 'fa-circle-minus', kind: '' },
  };
  const ICONS = { datenbank: 'fa-database', schnell: 'fa-bolt', gross: 'fa-hard-drive', sicherungen: 'fa-floppy-disk', logs: 'fa-file-lines',
    sammlung: 'fa-photo-film', musik: 'fa-music', token: 'fa-key', ki: 'fa-wand-magic-sparkles', leitstelle: 'fa-tower-broadcast',
    nachvertoner: 'fa-language' };
  const TABS = { sicherung: 'Zur Sicherung', wartung: 'Zur Wartung', ki: 'Zum Tab KI', dienste: 'Zum Tab Dienste' };

  let data = $state(null);
  let loading = $state(false);

  async function load() {
    loading = true;
    try { data = await api.getResources(); } catch (e) { toast.error(e.message); }
    loading = false;
  }
  $effect(() => { load(); });

  let groups = $derived(data ? [['Speicher', data.storage], ['Dienste', data.services]] : []);
  let summary = $derived(data ? resourceSummary([...data.storage, ...data.services]) : null);
</script>

{#if !data}
  <div class="tv-leer"><i class="fa-solid fa-spinner fa-spin"></i> Prüft Ordner und Dienste ...</div>
{:else}
  <div class="kopf">
    <span class="tv-zustand {summary.ok ? 'fertig' : 'warnung'}">
      <i class="fa-solid {summary.ok ? 'fa-circle-check' : 'fa-triangle-exclamation'}"></i> {summary.text}</span>
    <button class="tv-knopf klein" onclick={load} disabled={loading}>
      <i class="fa-solid fa-rotate {loading ? 'fa-spin' : ''}"></i> Neu prüfen</button>
  </div>

  {#each groups as [title, rows] (title)}
    <section class="gruppe">
      <h3>{title}</h3>
      {#each rows as r (r.id)}
        {@const state = STATES[r.state]}
        {@const space = resourceSpace(r)}
        <details>
          <summary>
            <i class="fa-solid {ICONS[r.id]} symbol"></i>
            <span class="name">{r.name}{#if !r.required}<small class="tv-schwach">wahlweise</small>{/if}</span>
            <span class="zustand"><span class="tv-zustand {state.kind}"><i class="fa-solid {state.icon}"></i> {r.state_text}</span></span>
            <span class="platz zahl tv-klein tv-leise">{space}</span>
            <i class="fa-solid fa-chevron-down pfeil"></i>
          </summary>
          <dl>
            {#if r.place}<dt>Ort</dt><dd><code>{r.place}</code></dd>{/if}
            <dt>Wofür</dt><dd>{r.purpose}</dd>
            <dt>Wenn es fehlt</dt><dd>{r.without}</dd>
            <dt>Einrichten</dt>
            <dd>
              <ol>{#each r.setup as step}<li>{step}</li>{/each}</ol>
              <div class="knoepfe">
                {#if r.tab}<button class="tv-knopf klein" onclick={() => onOpenTab(r.tab)}><i class="fa-solid fa-arrow-right"></i> {TABS[r.tab]}</button>{/if}
                {#if r.id === 'logs'}<a class="tv-knopf klein" href={api.errorLogUrl()} download><i class="fa-solid fa-download"></i> Fehler herunterladen</a>{/if}
              </div>
            </dd>
          </dl>
        </details>
      {/each}
    </section>
  {/each}
{/if}

<style>
  .kopf { display: flex; align-items: center; justify-content: space-between; gap: var(--tv-a3); margin-bottom: var(--tv-a3); }
  .gruppe { background: var(--tv-flaeche); border-radius: var(--tv-ecke); margin-bottom: var(--tv-a4); }
  h3 { margin: 0; padding: var(--tv-a3) var(--tv-a4); font-size: var(--tv-gr-text); }
  details { border-top: 1px solid var(--tv-rand); }
  summary { display: grid; grid-template-columns: 20px minmax(150px, 210px) minmax(0, 1fr) 190px 14px; align-items: center;
            gap: var(--tv-a3); min-height: 44px; padding: 0 var(--tv-a4); cursor: pointer; list-style: none; }
  summary::-webkit-details-marker { display: none; }
  summary:hover { background: var(--tv-karte); }
  .symbol { color: var(--tv-text-2); text-align: center; }
  .name { font-weight: 600; }
  .name small { margin-left: var(--tv-a2); font-weight: 400; }
  .zustand { min-width: 0; }
  .zustand .tv-zustand { max-width: 100%; height: auto; min-height: var(--tv-hoehe-klein); white-space: normal; }
  .platz { text-align: right; white-space: nowrap; }
  .pfeil { color: var(--tv-text-3); font-size: 0.8em; transition: transform var(--tv-schnell); }
  details[open] .pfeil { transform: rotate(180deg); }
  dl { display: grid; grid-template-columns: 105px minmax(0, 1fr); gap: var(--tv-a2) var(--tv-a3); margin: 0;
       padding: var(--tv-a2) var(--tv-a4) var(--tv-a4) calc(var(--tv-a4) + 20px + var(--tv-a3)); font-size: var(--tv-gr-klein); line-height: 1.5; }
  dt { color: var(--tv-text-3); }
  dd { margin: 0; }
  code { overflow-wrap: anywhere; }
  ol { margin: 0; padding-left: 1.3em; }
  .knoepfe { display: flex; flex-wrap: wrap; gap: var(--tv-a2); }
  .knoepfe:not(:empty) { margin-top: var(--tv-a2); }
  @media (max-width: 760px) {
    summary { grid-template-columns: 20px minmax(0, 1fr) auto 14px; padding-block: var(--tv-a2); row-gap: 4px; }
    .zustand { grid-column: 2 / 4; grid-row: 2; }
    dl { grid-template-columns: 1fr; padding-left: var(--tv-a4); row-gap: 2px; }
    dd { margin-bottom: var(--tv-a2); }
  }
</style>
