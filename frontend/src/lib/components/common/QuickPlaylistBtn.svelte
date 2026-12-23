<!--
  TubeVault – QuickPlaylistBtn v1.7.0
  One-Click Button: Video zur gepinnten Playlist hinzufügen.
  Props: videoId (required), title/channelName/channelId (optional, für Stub-Erstellung)
  Varianten: size="sm" (nutzt HoverActionBtn), size="md" (lokale Action-Bar Variante)
  © HalloWelt42 – Private Nutzung
-->
<script>
  import { tick } from 'svelte';
  import { quickPlaylist } from '../../stores/quickPlaylist.js';
  import { isInQuickPlaylist, addToQuickPlaylist, removeFromQuickPlaylist, chooseQuickPlaylist, loadPlaylistChoices } from '../../utils/quickPlaylistActions.js';
  import ActionMenu from './ActionMenu.svelte';
  import HoverActionBtn from './HoverActionBtn.svelte';

  let {
    videoId,
    title = null,
    channelName = null,
    channelId = null,
    size = 'md',
    showLabel = false,
  } = $props();

  let adding = $state(false);
  let added = $state(false);
  let choosing = $state(false);   // Auswahlmenü erst einhängen, wenn es gebraucht wird: der Knopf sitzt an jeder Kachel
  let menu = $state(null);
  let wrapRef = $state(null);

  // Prüfen ob Video schon in Quick-Playlist ist (lazy, bei Hover)
  let checked = $state(false);
  async function checkMembership() {
    if (checked || !$quickPlaylist || !videoId) return;
    checked = true;
    if (await isInQuickPlaylist(videoId)) added = true;
  }

  async function quickAdd(e) {
    e.stopPropagation();
    e.preventDefault();

    if (!$quickPlaylist) {
      // Keine Quick-Playlist gesetzt → Picker öffnen
      const anchor = wrapRef;
      const playlists = await loadPlaylistChoices();
      choosing = true;
      await tick();
      menu.open(e, 'Quick-Playlist wählen', playlists.map((pl) => ({
        icon: 'fa-list-ul', label: pl.name, hint: (pl.video_count || 0).toLocaleString('de-DE'),
        run: async () => { chooseQuickPlaylist(pl); await add(); },
      })), { anchor });
      return;
    }

    if (added) {
      if (await removeFromQuickPlaylist(videoId)) added = false;
      return;
    }

    await add();
  }

  async function add() {
    adding = true;
    added = await addToQuickPlaylist({ id: videoId, title, channel_name: channelName, channel_id: channelId });
    adding = false;
  }

  // Reset added-State wenn videoId wechselt
  $effect(() => {
    if (videoId) { added = false; checked = false; }
  });
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="qpl-wrap" class:qpl-sm={size === 'sm'} class:qpl-md={size === 'md'}
     bind:this={wrapRef} onmouseenter={checkMembership}>
  {#if size === 'sm'}
    <!-- Im Overlay: zentrale HoverActionBtn (variant 'later' = blauer Hover wie Feed) -->
    <HoverActionBtn
      variant={added ? 'accent' : 'later'}
      onclick={quickAdd}
      title={$quickPlaylist ? (added ? `Aus "${$quickPlaylist.name}" entfernen` : `Zu "${$quickPlaylist.name}" hinzufügen`) : 'Quick-Playlist wählen'}>
      {#if adding}
        <i class="fa-solid fa-spinner fa-spin"></i>
      {:else}
        <i class="fa-solid fa-bookmark"></i>
      {/if}
    </HoverActionBtn>
  {:else}
    <button
      class="qpl-btn"
      class:qpl-active={added}
      class:qpl-adding={adding}
      class:qpl-no-target={!$quickPlaylist}
      onclick={quickAdd}
      title={$quickPlaylist ? (added ? `Aus "${$quickPlaylist.name}" entfernen` : `Zu "${$quickPlaylist.name}" hinzufügen`) : 'Quick-Playlist wählen'}
    >
      {#if adding}
        <i class="fa-solid fa-spinner fa-spin"></i>
      {:else}
        <i class="fa-solid fa-bookmark"></i>
      {/if}
      {#if showLabel && $quickPlaylist}
        <span class="qpl-label">{$quickPlaylist.name}</span>
      {/if}
    </button>
  {/if}
</div>

{#if choosing}<ActionMenu bind:this={menu} />{/if}

<style>
  .qpl-wrap { position: relative; display: inline-flex; }

  .qpl-btn {
    display: flex; align-items: center; justify-content: center; gap: 6px;
    border: none; cursor: pointer; transition: all 0.15s;
    color: var(--text-secondary); background: none;
  }
  .qpl-btn:hover { color: var(--accent-primary); }

  /* Active = Video ist in Playlist */
  .qpl-btn.qpl-active { color: #f59e0b; }
  .qpl-btn.qpl-active:hover { color: #d97706; }

  /* No target = keine Quick-Playlist gesetzt */
  .qpl-btn.qpl-no-target { color: var(--text-tertiary); }
  .qpl-btn.qpl-no-target:hover { color: var(--text-secondary); }

  /* Size: sm – nutzt zentrale .hover-action-btn aus global.css
     (42px weiss-transparent, gleich wie alle anderen Overlay-Buttons). */

  /* Size: md (Action-Bar) */
  .qpl-md .qpl-btn {
    width: 34px; height: 34px; border-radius: 8px; font-size: 0.95rem;
  }
  .qpl-md .qpl-btn:hover { background: var(--bg-tertiary); }

  .qpl-label { font-size: 0.75rem; font-weight: 500; white-space: nowrap; }
</style>
