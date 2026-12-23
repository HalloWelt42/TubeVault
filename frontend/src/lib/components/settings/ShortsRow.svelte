<!--
  Shorts im Bestand mit Größe und Löschen (Einstellungen, Tab Kanäle).
  Ohne bestätigte Shorts erscheint nichts.
-->
<script>
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { countText, formatSize } from '../../utils/format.js';

  let { confirm } = $props();   // ConfirmDialog.ask

  let shorts = $state(null);
  let deleting = $state(false);
  const load = () => api.getShortsOverview().then((s) => shorts = s).catch(() => shorts = null);
  $effect(() => { load(); });

  async function removeAll() {
    const ok = await confirm(`${countText(shorts.confirmed_shorts, 'Short', 'Shorts')} löschen?`,
      'Gelöscht werden nur Videos, die die Quelle als Short bestätigt hat. Sie sind danach restlos weg.',
      { confirmLabel: 'Shorts löschen' });
    if (!ok) return;
    deleting = true;
    try { toast.success(`${(await api.deleteShorts()).deleted} Shorts gelöscht`); }
    catch (e) { toast.error(e.message); }
    deleting = false;
    load();
  }
</script>

{#if shorts?.confirmed_shorts > 0}
  <div class="shorts">
    <div class="name" title="Gelöscht werden nur Videos, die die Quelle als Short bestätigt hat.{shorts.unverified > 0 ? ` ${shorts.unverified} werden noch geprüft und bleiben.` : ''}">
      Shorts im Bestand <span class="zahl tv-leise">{shorts.confirmed_shorts.toLocaleString('de-DE')} · {formatSize(shorts.confirmed_bytes)}</span></div>
    <button class="tv-knopf klein gefahr" onclick={removeAll} disabled={deleting}>
      <i class="fa-solid {deleting ? 'fa-spinner fa-spin' : 'fa-trash-can'}"></i> Alle löschen</button>
  </div>
{/if}

<style>
  .shorts { display: flex; align-items: center; justify-content: space-between; gap: var(--tv-a3); padding: var(--tv-a3) var(--tv-a4); border-top: 1px solid var(--tv-rand); flex-wrap: wrap; }
  .name { font-weight: 600; }
</style>
