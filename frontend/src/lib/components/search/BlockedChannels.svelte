<!--
  TubeVault - Gesperrte Kanäle der Suche bei der Quelle
  Knopf mit Anzahl, nur wenn einer gesperrt ist; öffnet die Liste zum Freigeben.
  Usage: <BlockedChannels bind:this={ref} onrelease={() => ...} />  ref.refresh() nach dem Sperren
  onrelease kommt beim Schließen, wenn etwas freigegeben wurde.
-->
<script>
  import Dialog from '../common/Dialog.svelte';
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { formatDateRelative } from '../../utils/format.js';

  let { onrelease = () => {} } = $props();

  let channels = $state([]);
  let visible = $state(false);
  let working = $state(false);
  let released = false;

  export async function refresh() {
    try { channels = await api.getBlockedChannels(); } catch { channels = []; }
  }

  $effect(() => { refresh(); });

  function close() {
    visible = false;
    if (released) { released = false; onrelease(); }
  }

  async function release(channel) {
    working = true;
    try {
      await api.unblockChannel(channel.channel_id);
      channels = channels.filter((c) => c.channel_id !== channel.channel_id);
      released = true;
      toast.success(`Freigegeben: ${channel.channel_name || channel.channel_id}`);
      if (!channels.length) close();
    } catch (e) { toast.error(e.message); }
    working = false;
  }
</script>

{#if channels.length}
  <div class="leiste">
    <button class="tv-knopf klein" onclick={() => visible = true} title="Gesperrte Kanäle ansehen und freigeben">
      <i class="fa-solid fa-ban"></i> Gesperrte Kanäle <span class="tv-zaehler">{channels.length.toLocaleString('de-DE')}</span>
    </button>
  </div>
{/if}

{#if visible}
  <Dialog title="Gesperrte Kanäle" icon="fa-ban" onclose={close}>
    {#each channels as channel (channel.channel_id)}
      <div class="kanal">
        <span class="name" title={channel.channel_name || channel.channel_id}>{channel.channel_name || channel.channel_id}</span>
        <span class="seit">{formatDateRelative(channel.created_at)}</span>
        <button class="tv-knopf klein" onclick={() => release(channel)} disabled={working}>Freigeben</button>
      </div>
    {/each}
  </Dialog>
{/if}

<style>
  .leiste { display: flex; justify-content: flex-end; margin-bottom: var(--tv-a3); }
  .kanal { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: var(--tv-a3); align-items: center; padding: 6px 0; }
  .name { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .seit { font-size: var(--tv-gr-klein); color: var(--tv-text-2); white-space: nowrap; }
</style>
