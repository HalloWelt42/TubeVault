<!--
  TubeVault - Stand der Kanalprüfung über dem Feed: was läuft, was zuletzt
  geprüft wurde, und "Jetzt prüfen".
-->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { formatDateRelative } from '../../utils/format.js';

  const REFRESH_MS = 5000;
  const AFTER_TRIGGER_MS = 3000;

  let status = $state(null);
  let triggering = $state(false);
  let job = $derived(status?.last_cron_job);

  async function load() {
    try { status = await api.getSchedulerStatus(); } catch { /* der letzte Stand bleibt stehen */ }
  }

  async function checkNow() {
    triggering = true;
    try {
      const result = await api.triggerRSSPoll();
      toast.success(`${(result.feed_count || 0).toLocaleString('de-DE')} Kanäle werden geprüft`);
      setTimeout(load, AFTER_TRIGGER_MS);
    } catch (e) { toast.error(`Prüfung nicht gestartet: ${e.message}`); }
    triggering = false;
  }

  onMount(() => {
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  });
</script>

{#if status}
  <div class="stand">
    <i class="fa-solid fa-satellite-dish"></i>
    {#if !status.rss_enabled}
      <span class="tv-zustand warnung"><i class="fa-solid fa-pause"></i> Prüfung ausgeschaltet</span>
    {:else if job?.status === 'active'}
      <span class="tv-zustand laeuft"><i class="fa-solid fa-spinner fa-spin"></i> {job.description}</span>
    {:else if status.feeds_pending > 0}
      <span class="tv-zustand wartet"><span class="zahl">{status.feeds_pending.toLocaleString('de-DE')}</span> Kanäle fällig</span>
    {:else}
      <span class="tv-zustand fertig"><i class="fa-solid fa-check"></i> Alle aktuell</span>
    {/if}
    {#if status.rss_enabled && status.last_checked_channel}
      <span class="lang">Zuletzt: {status.last_checked_channel}{#if status.last_checked_at}, {formatDateRelative(status.last_checked_at)}{/if}</span>
    {/if}
    {#if status.rss_enabled && job?.status === 'done' && job.result}
      <span class="lang" title={job.result}>{job.result}</span>
    {/if}
    <span class="gesamt"><span class="zahl">{(status.feeds_checked_total || 0).toLocaleString('de-DE')}</span> geprüft</span>
    <button class="tv-knopf klein symbol ohne" onclick={checkNow} disabled={triggering} title="Kanäle jetzt prüfen" aria-label="Kanäle jetzt prüfen">
      <i class="fa-solid fa-rotate" class:fa-spin={triggering}></i>
    </button>
  </div>
{/if}

<style>
  .stand {
    display: flex; align-items: center; gap: var(--tv-a3); min-width: 0; margin-bottom: var(--tv-a4);
    padding: var(--tv-a1) var(--tv-a2) var(--tv-a1) var(--tv-a4); background: var(--tv-flaeche); border-radius: var(--tv-ecke);
    font-size: var(--tv-gr-klein); color: var(--tv-text-2);
  }
  .stand > i { color: var(--tv-text-3); }
  .tv-zustand { flex: none; max-width: 50%; overflow: hidden; text-overflow: ellipsis; }
  .lang { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .gesamt { flex: none; margin-left: auto; color: var(--tv-text-3); }
</style>
