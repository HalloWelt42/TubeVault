<!--
  Hinweis über der ganzen App, wenn etwas Grundlegendes fehlt: Server, Datenbank oder eine Platte.
  Kommt die Datenbank zurück, lädt die Seite neu; vorher konnte sie nichts anzeigen.
  poll: selbst nachfragen (Telefon); am Rechner liefert die Seitenleiste den Stand mit.
-->
<script>
  import { api } from '../../api/client.js';
  import { outage, setStorageProblem } from '../../stores/outage.js';

  let { poll = false } = $props();

  let waited = false;
  $effect(() => {
    if ($outage.database) waited = true;
    else if (waited && !$outage.offline) location.reload();
  });

  $effect(() => {
    if (!poll) return;
    const ask = () => api.getBadges().then((b) => setStorageProblem(b.storage_problem)).catch(() => {});
    ask();
    const timer = setInterval(ask, 15000);
    return () => clearInterval(timer);
  });

  let shown = $derived.by(() => {
    if ($outage.database) return { icon: 'fa-database', kind: 'gefahr', title: 'TubeVault wartet auf die Datenbank.', text: $outage.database };
    if ($outage.offline) return { icon: 'fa-plug-circle-xmark', kind: 'gefahr', title: 'TubeVault antwortet nicht.',
      text: 'Läuft der Rechner, auf dem es installiert ist? Die Verbindung kommt von selbst zurück.' };
    if ($outage.storage) return { icon: 'fa-hard-drive', kind: 'warnung', title: `${$outage.storage}.`,
      text: 'Downloads warten und laufen danach von selbst weiter.' };
    return null;
  });
</script>

{#if shown}
  <div class="stoerung {shown.kind}" role="alert">
    <i class="fa-solid {shown.icon}"></i>
    <span><b>{shown.title}</b> {shown.text}</span>
  </div>
{/if}

<style>
  .stoerung { display: flex; align-items: flex-start; gap: var(--tv-a2); padding: var(--tv-a2) var(--tv-a4); flex: none;
              font-size: var(--tv-gr-klein); line-height: 1.45; color: var(--tv-text); overflow-wrap: anywhere; }
  .stoerung i { margin-top: 0.25em; }
  .gefahr { background: color-mix(in srgb, var(--tv-gefahr) 24%, var(--tv-grund)); }
  .warnung { background: color-mix(in srgb, var(--tv-warnung) 22%, var(--tv-grund)); }
</style>
