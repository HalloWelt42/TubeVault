<!--
  TubeVault - Einstellungen und Statistik
  Je Thema ein eigener Tab; gezeigt und geladen wird nur der offene. Die Regler
  kommen aus dem Einstellungs-Schema des Backends (Art, Grenzen, Auswahl,
  Erklärung) - eine Stelle für Datenbank, Prüfung und Oberfläche.
  © HalloWelt42 - Private Nutzung
-->
<script>
  import { api } from '../lib/api/client.js';
  import { SETTINGS_TABS, tabFrom } from '../lib/config/settingsTabs.js';
  import { navigate, route } from '../lib/router/router.js';
  import { toast } from '../lib/stores/notifications.js';
  import { settings as globalSettings, reloadSettings } from '../lib/stores/settings.js';
  import ConfirmDialog from '../lib/components/common/ConfirmDialog.svelte';
  import ApiEndpoints from '../lib/components/settings/ApiEndpoints.svelte';
  import BackupCard from '../lib/components/settings/BackupCard.svelte';
  import ChannelCheckStatus from '../lib/components/settings/ChannelCheckStatus.svelte';
  import ExportCard from '../lib/components/settings/ExportCard.svelte';
  import LookPicker from '../lib/components/settings/LookPicker.svelte';
  import MaintenanceCard from '../lib/components/settings/MaintenanceCard.svelte';
  import ResourcesTab from '../lib/components/settings/ResourcesTab.svelte';
  import RestoreCard from '../lib/components/settings/RestoreCard.svelte';
  import SemanticStatus from '../lib/components/settings/SemanticStatus.svelte';
  import SettingsGroups from '../lib/components/settings/SettingsGroups.svelte';
  import ShortsRow from '../lib/components/settings/ShortsRow.svelte';
  import SourceLoginCard from '../lib/components/settings/SourceLoginCard.svelte';
  import StatisticsTab from '../lib/components/settings/StatisticsTab.svelte';

  let confirmRef;
  const confirm = (...args) => confirmRef.ask(...args);

  // Der offene Tab steht in der Adresse; /stats ist die ältere Adresse der Statistik
  let tab = $derived(tabFrom($route.page === 'stats' ? 'statistik' : $route.params?.tab));
  $effect(() => { if ($route.page === 'stats') navigate('/settings', { tab: 'statistik' }, true); });
  const open = (id) => navigate('/settings', { tab: id }, true);

  let schema = $state([]);
  let values = $state({});
  let loading = $state(true);
  let scheduler = $state(null);
  let saved = $state(0);   // zählt Speicherungen; Statuszeilen laden danach neu

  async function load() {
    loading = true;
    try {
      const [groups, defs] = await Promise.all([api.getSettings(), api.getSettingsSchema()]);
      schema = defs;
      values = Object.fromEntries(groups.flatMap((g) => g.settings.map((s) => [s.key, s.value])));
    } catch (e) { toast.error(e.message); }
    loading = false;
  }
  $effect(() => { load(); });

  const loadScheduler = () => api.getSchedulerStatus().then((s) => scheduler = s).catch(() => {});
  $effect(() => {
    if (tab.id !== 'kanaele') return;
    loadScheduler();
    const timer = setInterval(loadScheduler, 5000);
    return () => clearInterval(timer);
  });

  async function save(key, value) {
    const before = values[key];
    values[key] = String(value);
    try {
      const res = await api.updateSetting(key, String(value));   // das Backend prüft und liefert den Wert
      values[key] = res.value;
      globalSettings.update((s) => ({ ...s, [key]: res.value }));
      saved += 1;
      if (key.startsWith('rss.')) loadScheduler();
      toast.success('Gespeichert');
    } catch (e) {
      values[key] = before;
      toast.error(e.message);
    }
  }

  async function reloadAll() { await load(); await reloadSettings(); }

  let defs = $derived(tab.section ? schema.filter((d) => d.section === tab.section) : []);
</script>

{#snippet extra(name)}
  {#if tab.id === 'kanaele'}
    <ShortsRow {confirm} />
    <ChannelCheckStatus {scheduler} />
  {:else if name === 'Bedeutungssuche'}
    <SemanticStatus trigger={saved} />
  {/if}
{/snippet}

<div class="tv-seite">
  <div class="tv-seitenkopf">
    <h1>Einstellungen</h1>
    <div class="tv-reiter" role="tablist">
      {#each SETTINGS_TABS as t (t.id)}
        <button role="tab" aria-selected={tab.id === t.id} class:aktiv={tab.id === t.id} onclick={() => open(t.id)}>
          <i class="fa-solid {t.icon}"></i> {t.label}</button>
      {/each}
    </div>
  </div>

  {#key tab.id}
    <div class="tv-rollfeld" data-scroll-root role="tabpanel">
      <div class="inhalt">
        {#if tab.id === 'layout'}<div class="abstand"><LookPicker /></div>{/if}

        {#if loading && tab.section}
          <div class="tv-leer"><i class="fa-solid fa-spinner fa-spin"></i> Lädt ...</div>
        {:else}
          {#if tab.id === 'musik'}
            <p class="tv-klein tv-leise">Nennt ein Titel mehrere Interpreten ("50 Cent, Nate Dogg", "feat."), zählt er bei jedem. Getrennt wird
              von selbst, wenn ein Teil auch allein vorkommt; die Listen legen es fest.</p>
          {/if}
          <SettingsGroups {defs} {values} onSave={save} {extra} />
        {/if}

        {#if tab.id === 'ressourcen'}
          <ResourcesTab onOpenTab={open} />
        {:else if tab.id === 'statistik'}
          <StatisticsTab />
        {:else if tab.id === 'downloads'}
          <p class="tv-klein tv-leise">Drosselung und Pause zwischen Downloads stehen auf der
            <button class="verweis" onclick={() => navigate('/downloads')}>Downloads-Seite</button>.</p>
          <SourceLoginCard {confirm} />
        {:else if tab.id === 'dienste'}
          <details class="tv-karte">
            <summary><i class="fa-solid fa-code"></i> Schnittstellen</summary>
            <ApiEndpoints />
          </details>
        {:else if tab.id === 'sicherung'}
          <BackupCard onRestored={reloadAll} />
          <RestoreCard {confirm} />
          <ExportCard />
        {:else if tab.id === 'wartung'}
          <MaintenanceCard {confirm} onReset={reloadAll} />
        {/if}
      </div>
    </div>
  {/key}
</div>

<ConfirmDialog bind:this={confirmRef} />

<style>
  h1 { margin: 0 0 var(--tv-a1); font-size: var(--tv-gr-seite); }
  .inhalt { max-width: 1000px; }
  .abstand { margin-bottom: var(--tv-a4); }
  p { margin: 0 0 var(--tv-a4); }
  .verweis { padding: 0; border: 0; background: none; color: var(--tv-akzent); font: inherit; cursor: pointer; }
  summary { cursor: pointer; font-weight: 600; display: flex; align-items: center; gap: var(--tv-a2); }
  summary i { color: var(--tv-akzent); }
</style>
