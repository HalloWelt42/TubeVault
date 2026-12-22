<!--
  TubeVault - Gesperrte Kanäle der Suche bei der Quelle
  Knopf mit Anzahl, nur wenn einer gesperrt ist; öffnet die Liste zum Freigeben.
  Usage: <BlockedChannels bind:this={ref} onrelease={() => ...} />  ref.refresh() nach dem Sperren
  onrelease kommt beim Schließen, wenn etwas freigegeben wurde.
-->
<script>
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { formatDateRelative } from '../../utils/format.js';

  let { onrelease = () => {} } = $props();

  let channels = $state([]);
  let visible = $state(false);
  let working = $state(false);
  let released = false;
  let windowEl = $state(null);

  export async function refresh() {
    try { channels = await api.getBlockedChannels(); } catch { channels = []; }
  }

  $effect(() => { refresh(); });
  $effect(() => { windowEl?.focus(); });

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
      else windowEl?.focus();       // der gedrückte Knopf ist weg, Escape soll weiter schließen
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
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="schleier" onclick={close} onkeydown={(e) => e.key === 'Escape' && close()}>
    <!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
    <div class="fenster" role="dialog" aria-label="Gesperrte Kanäle" tabindex="-1" bind:this={windowEl} onclick={(e) => e.stopPropagation()}>
      <div class="kopf">
        <h3><i class="fa-solid fa-ban"></i> Gesperrte Kanäle</h3>
        <button class="tv-knopf symbol klein ohne" onclick={close} title="Schließen" aria-label="Schließen"><i class="fa-solid fa-xmark"></i></button>
      </div>
      <div class="liste">
        {#each channels as channel (channel.channel_id)}
          <div class="kanal">
            <span class="name" title={channel.channel_name || channel.channel_id}>{channel.channel_name || channel.channel_id}</span>
            <span class="seit">{formatDateRelative(channel.created_at)}</span>
            <button class="tv-knopf klein" onclick={() => release(channel)} disabled={working}>Freigeben</button>
          </div>
        {/each}
      </div>
    </div>
  </div>
{/if}

<style>
  .leiste { display: flex; justify-content: flex-end; margin-bottom: var(--tv-a3); }
  .schleier { position: fixed; inset: 0; z-index: 1000; display: flex; align-items: flex-start; justify-content: center;
              padding-top: 10vh; background: var(--tv-schleier); }
  .fenster { width: min(520px, calc(100vw - 32px)); max-height: 76vh; display: flex; flex-direction: column; gap: var(--tv-a3);
             padding: var(--tv-a4) var(--tv-a5) var(--tv-a5); border-radius: var(--tv-ecke); background: var(--tv-karte);
             border: 1px solid var(--tv-rand-stark); box-shadow: var(--tv-schatten); outline: 0; }
  .kopf { display: flex; align-items: center; justify-content: space-between; }
  h3 { margin: 0; font-size: var(--tv-gr-titel); display: flex; gap: var(--tv-a2); align-items: center; }
  h3 i { color: var(--tv-akzent); }
  .liste { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 2px; }
  .kanal { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: var(--tv-a3); align-items: center; padding: 6px 0; }
  .name { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .seit { font-size: var(--tv-gr-klein); color: var(--tv-text-2); white-space: nowrap; }
</style>
