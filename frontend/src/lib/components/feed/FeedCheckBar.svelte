<!--
  TubeVault - Stand der Kanalprüfung im Kopf des Feeds: was läuft, und "Jetzt
  prüfen". Zuletzt geprüfter Kanal und Ergebnis stehen beim Darüberfahren.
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
  let details = $derived.by(() => {
    if (!status?.rss_enabled) return undefined;
    const lines = [`${(status.feeds_checked_total || 0).toLocaleString('de-DE')} Kanäle geprüft`];
    if (status.last_checked_channel) lines.push(`Zuletzt: ${status.last_checked_channel}${status.last_checked_at ? `, ${formatDateRelative(status.last_checked_at)}` : ''}`);
    if (job?.status === 'done' && job.result) lines.push(job.result);
    return lines.join('\n');
  });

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
  <span class="stand" title={details}>
    {#if !status.rss_enabled}
      <span class="tv-zustand warnung"><i class="fa-solid fa-pause"></i> Prüfung aus</span>
    {:else if job?.status === 'active'}
      <span class="tv-zustand laeuft"><i class="fa-solid fa-spinner fa-spin"></i> <span class="text">{job.description}</span></span>
    {:else if status.feeds_pending > 0}
      <span class="tv-zustand wartet"><span class="zahl">{status.feeds_pending.toLocaleString('de-DE')}</span> Kanäle fällig</span>
    {:else}
      <span class="tv-zustand fertig"><i class="fa-solid fa-check"></i> Aktuell</span>
    {/if}
    <button class="tv-knopf symbol" onclick={checkNow} disabled={triggering} title="Kanäle jetzt prüfen" aria-label="Kanäle jetzt prüfen">
      <i class="fa-solid fa-rotate" class:fa-spin={triggering}></i>
    </button>
  </span>
{/if}

<style>
  .stand { display: inline-flex; align-items: center; gap: var(--tv-a2); min-width: 0; }
  .text { max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
