<script>
  /**
   * TubeVault – Kachel eines Videos aus dem Bestand (Aufbau und Gestaltung: VideoTile)
   *
   * Auf dem Bild nur Abweichendes: Art (Short, Live), Sprache (außer der
   * Hauptsprache), zusätzliche Tonspuren, Dauer und wie weit schon gesehen. Beim Überfahren: in Playlist,
   * als Musik bzw. keine Musik (leuchtet, wenn es Musik ist), archivieren.
   * © HalloWelt42 – Private Nutzung
   */
  import { api } from '../../api/client.js';
  import { navigate } from '../../router/router.js';
  import { toast } from '../../stores/notifications.js';
  import { formatDate, formatViews } from '../../utils/format.js';
  import LikeBar from '../common/LikeBar.svelte';
  import QuickPlaylistBtn from '../common/QuickPlaylistBtn.svelte';
  import HoverActionBtn from '../common/HoverActionBtn.svelte';
  import LanguageLabel from '../common/LanguageLabel.svelte';
  import VideoTile from './VideoTile.svelte';
  import { setVideoMusic } from '../../utils/videoMusic.js';

  // onPlay: statt einfach zu öffnen, z.B. in einer Warteschlange abspielen.
  // archived: die Liste weiß, welchen Teil des Bestands sie zeigt (ihre Einträge tragen is_archived nicht mit)
  let { video, showArchiveBtn = true, onUpdate = null, onPlay = null, archived = undefined } = $props();
  let hidden = $state(false);
  let isArchived = $derived(archived ?? !!video.is_archived);
  let musicChoice = $state(null);  // hier umgeschaltet; sonst gilt, was das Video mitbringt
  let isMusic = $derived(musicChoice ?? !!video.is_music);

  // Gesehener Anteil: erst ab ein paar Sekunden, damit Antippen nicht zählt
  const SEEN_FROM_SECONDS = 5;
  let seen = $derived(
    video.duration && video.last_position > SEEN_FROM_SECONDS
      ? Math.min(1, video.last_position / video.duration) : 0);

  function play() {
    if (onPlay) onPlay(video);
    else navigate(`/watch/${video.id}`);
  }

  // Archivieren und Dearchivieren: die Kachel verschwindet aus der Liste, in der sie stand
  async function toggleArchive(e) {
    e.stopPropagation();
    const war = isArchived;
    try {
      await (war ? api.unarchiveVideo(video.id) : api.archiveVideo(video.id));
      hidden = true;
      toast.success(war ? 'Dearchiviert' : 'Archiviert');
      onUpdate?.(video.id);   // der Aufrufer nimmt sie aus seiner Liste
    } catch (err) { toast.error(err.message); }
  }

  async function toggleMusic() {
    try { musicChoice = await setVideoMusic(video.id, !isMusic); } catch (err) { toast.error(err.message); }
  }

  function openChannel(e) {
    e.stopPropagation();
    if (video.channel_id) navigate(`/channel/${video.channel_id}`);
  }
</script>

{#if !hidden}
<VideoTile image={api.thumbnailUrl(video.id)} title={video.title} duration={video.duration ?? 0} {seen} onopen={play}>
  {#snippet marks()}
    {#if video.status !== 'ready'}
      <span class="art status-{video.status}">{video.status}</span>
    {/if}
    {#if video.video_type === 'short'}
      <span class="art short"><i class="fa-solid fa-mobile-screen"></i> Short</span>
    {:else if video.video_type === 'live'}
      <span class="art live"><i class="fa-solid fa-tower-broadcast"></i> Live</span>
    {/if}
    <LanguageLabel code={video.language} source={video.language_source} art="bild" />
    {#each video.extra_audio || [] as track}
      {#if track === 'neu'}
        <span class="art vertont" title="In der Originalsprache mit anderer Stimme neu gesprochen - in der Wiedergabe umschaltbar">
          <i class="fa-solid fa-microphone-lines"></i> neu gesprochen
        </span>
      {:else}
        <span class="art vertont" title="Übersetzte Tonspur ({track.toUpperCase()}) - in der Wiedergabe umschaltbar">
          <i class="fa-solid fa-language"></i> {track.toUpperCase()}
        </span>
      {/if}
    {/each}
  {/snippet}

  {#snippet actions()}
    <QuickPlaylistBtn videoId={video.id} title={video.title}
                      channelName={video.channel_name} channelId={video.channel_id} size="sm" />
    <HoverActionBtn variant={isMusic ? 'accent' : null} onclick={toggleMusic} title={isMusic ? 'Keine Musik' : 'Als Musik'}>
      <i class="fa-solid fa-music"></i>
    </HoverActionBtn>
    {#if showArchiveBtn}
      <HoverActionBtn variant="warn" onclick={toggleArchive} title={isArchived ? 'Dearchivieren' : 'Archivieren'}>
        <i class="fa-solid {isArchived ? 'fa-box-open' : 'fa-box-archive'}"></i>
      </HoverActionBtn>
    {/if}
  {/snippet}

  {#snippet meta()}
    {#if video.channel_id}
      <button class="kanal" onclick={openChannel} title="Zum Kanal">{video.channel_name || 'Unbekannt'}</button>
    {:else}
      <span class="kanal">{video.channel_name || 'Unbekannt'}</span>
    {/if}
    {#if video.view_count}<span class="zahl">{formatViews(video.view_count)} Aufrufe</span>{/if}
    {#if video.upload_date}<span class="zahl">{formatDate(video.upload_date)}</span>{/if}
    {#if video.like_count && video.dislike_count != null}
      <LikeBar likes={video.like_count} dislikes={video.dislike_count} mode="compact" />
    {/if}
  {/snippet}
</VideoTile>
{/if}
