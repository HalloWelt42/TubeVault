<!--
  TubeVault - Kachel eines Feed-Eintrags (Aufbau und Gestaltung: VideoTile)

  Das Video ist meist noch nicht geladen: Aktionen sind Laden, Später,
  Weglegen, Ausblenden, außerhalb des Reiters Aktiv Wiederherstellen.
-->
<script>
  import { api } from '../../api/client.js';
  import { navigate } from '../../router/router.js';
  import { formatDateRelative } from '../../utils/format.js';
  import VideoTile from '../video/VideoTile.svelte';
  import HoverActionBtn from '../common/HoverActionBtn.svelte';
  import LanguageLabel from '../common/LanguageLabel.svelte';

  let {
    entry,
    active = true,          // Reiter Aktiv: zur Seite legen; sonst wiederherstellen
    busy = false,           // Auftrag wird gerade abgeschickt
    onopen,
    onstreams,              // Stream wählen und laden
    onload,                 // sofort mit den Vorgaben des Kanals laden
    onstatus,               // (status) in einen anderen Reiter legen
  } = $props();

  const QUEUE = {
    active: { label: 'Lädt', icon: 'fa-spinner fa-spin', title: 'Wird gerade geladen' },
    retry_wait: { label: 'Wartet', icon: 'fa-hourglass-half', title: 'Wartet auf einen neuen Versuch' },
    queued: { label: 'Wartet', icon: 'fa-clock', title: 'In der Warteschlange' },
  };
  let loaded = $derived(entry.video_status === 'ready');
  let queue = $derived(!loaded && entry.is_in_queue ? QUEUE[entry.queue_status] || QUEUE.queued : null);
  let type = $derived(entry.video_type_safe || entry.video_type);

  function openChannel(e) {
    e.stopPropagation();
    navigate(`/channel/${entry.channel_id}`);
  }
</script>

<VideoTile image={api.rssThumbUrl(entry.video_id)} title={entry.title || entry.video_id}
           duration={entry.duration || null} {onopen}>
  {#snippet marks()}
    {#if queue}<span class="art info" title={queue.title}><i class="fa-solid {queue.icon}"></i> {queue.label}</span>{/if}
    {#if loaded}<span class="art erfolg"><i class="fa-solid fa-check"></i> Geladen</span>{/if}
    {#if entry.audio_only}
      <span class="art vertont" title="Von diesem Kanal wird nur der Ton geladen"><i class="fa-solid fa-podcast"></i> Nur Ton</span>
    {:else if type === 'short'}
      <span class="art short"><i class="fa-solid fa-mobile-screen"></i> Short</span>
    {:else if type === 'live'}
      <span class="art live"><i class="fa-solid fa-tower-broadcast"></i> Live</span>
    {/if}
    <LanguageLabel code={entry.language} source={entry.language_source} art="bild" />
  {/snippet}

  {#snippet actions()}
    {#if loaded}
      <HoverActionBtn variant="success" onclick={onopen} title="Abspielen"><i class="fa-solid fa-play"></i></HoverActionBtn>
    {:else if queue}
      <HoverActionBtn variant="accent" disabled title={queue.title}><i class="fa-solid {queue.icon}"></i></HoverActionBtn>
    {:else}
      <HoverActionBtn variant="accent" onclick={onstreams} disabled={busy} title="Stream wählen und laden">
        <i class="fa-solid fa-download"></i>
      </HoverActionBtn>
      <HoverActionBtn variant="flash" onclick={onload} disabled={busy} title={entry.audio_only ? 'Ton sofort laden' : 'Sofort laden'}>
        <i class="fa-solid fa-bolt"></i>
      </HoverActionBtn>
    {/if}
    {#if active}
      <HoverActionBtn variant="later" onclick={() => onstatus('later')} title="Später"><i class="fa-solid fa-bookmark"></i></HoverActionBtn>
      <HoverActionBtn variant="warn" onclick={() => onstatus('archived')} title="Weglegen"><i class="fa-solid fa-folder"></i></HoverActionBtn>
      <HoverActionBtn variant="danger" onclick={() => onstatus('dismissed')} title="Ausblenden"><i class="fa-solid fa-eye-slash"></i></HoverActionBtn>
    {:else}
      <HoverActionBtn variant="restore" onclick={() => onstatus('active')} title="Wiederherstellen"><i class="fa-solid fa-rotate-left"></i></HoverActionBtn>
    {/if}
  {/snippet}

  {#snippet meta()}
    <button class="kanal" onclick={openChannel} title="Zum Kanal">{entry.channel_name || entry.channel_id}</button>
    <span class="zahl">{formatDateRelative(entry.published)}</span>
  {/snippet}
</VideoTile>
