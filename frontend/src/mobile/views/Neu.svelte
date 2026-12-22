<!--
  Neu: frische Videos aus den Abos, dazu das für später Gemerkte. Geladene
  lassen sich abspielen; alles andere wird per Drücken und Halten eingereiht
  (Qualität: Kanal bzw. Einstellungen). Wischen legt ein Video auf Später oder
  blendet es aus, mit Rückgängig in der Meldung.
  Reiter und Zeiträume: lib/utils/feedView.js, wie am Rechner.
-->
<script>
  import { api } from '../../lib/api/client.js';
  import { formatDateRelative } from '../../lib/utils/format.js';
  import { getSettingNum } from '../../lib/stores/settings.js';
  import { toast } from '../../lib/stores/notifications.js';
  import { getFilter, saveFilters } from '../../lib/stores/filterPersist.js';
  import { createListLoader } from '../../lib/utils/listLoader.svelte.js';
  import { FEED_PERIODS, feedPage, feedQuery, knownPeriod, tabLabel } from '../../lib/utils/feedView.js';
  import { go } from '../router.js';
  import { say } from '../notice.js';
  import VideoRow from '../parts/VideoRow.svelte';
  import SwipeRow from '../parts/SwipeRow.svelte';
  import HoldButton from '../parts/HoldButton.svelte';
  import { nearEnd } from '../parts/nearEnd.js';

  const LATER = 'later';
  const VIEWS = [...FEED_PERIODS, { id: LATER, label: tabLabel(LATER) }];
  const ACTIONS = {
    later: { label: 'Später', icon: 'fa-solid fa-bookmark', color: 'var(--tv-info)' },
    dismissed: { label: 'Ausblenden', icon: 'fa-solid fa-eye-slash', color: 'var(--tv-warnung)' },
    active: { label: 'Zurück', icon: 'fa-solid fa-rotate-left', color: 'var(--tv-erfolg)' },
  };

  let failed = $state(false);
  let queued = $state(new Set());   // in dieser Sitzung eingereiht
  let view = $state(knownPeriod(getFilter('mobil_neu', 'view', null)));
  let scroller;
  let sinceId = null;               // Stand vor diesem Besuch, grenzt "Neu" ein

  let tab = $derived(view === LATER ? 'later' : 'active');
  let rightTo = $derived(tab === 'later' ? 'active' : 'later');   // Ziel beim Wischen nach rechts

  const list = createListLoader(async (page, after) => {
    if (!after && tab === 'active') sinceId = (await api.beginFeedVisit()).since_id;
    return feedPage(await api.getFeedVideos(feedQuery({ tab, period: view, sinceId }),
      { perPage: getSettingNum('general.videos_per_page', 24), after }));
  });

  async function reload() {
    failed = false;
    try { await list.load(true); } catch { failed = true; }
  }

  function choose(id) {
    if (id === view) return;
    view = id;
    saveFilters('mobil_neu', { view: id });
    scroller?.scrollTo({ top: 0 });
    reload();
  }

  const isLoaded = (entry) => entry.video_status === 'ready';
  const isWaiting = (entry) => !!entry.is_in_queue || queued.has(entry.video_id);

  async function load(entry) {
    try {
      await api.addDownload({ url: `https://www.youtube.com/watch?v=${entry.video_id}` });
      queued = new Set([...queued, entry.video_id]);
      say('Eingereiht: ' + (entry.title || entry.video_id), 'ok');
    } catch (e) {
      say(e.message, 'warn');
    }
  }

  async function setStatus(entry, status) {
    const from = tab;
    const shown = view;
    const index = list.items.findIndex((e) => e.id === entry.id);
    try { await api.setFeedEntryStatus(entry.id, status); } catch (e) { say(e.message, 'warn'); return; }
    list.items = list.items.filter((e) => e.id !== entry.id);
    list.total = Math.max(0, list.total - 1);
    toast.undo(`${tabLabel(status)}: ${entry.title || entry.video_id}`, async () => {
      try { await api.setFeedEntryStatus(entry.id, from); } catch (e) { say(e.message, 'warn'); return; }
      if (view !== shown || list.items.some((e) => e.id === entry.id)) return;
      list.items = [...list.items.slice(0, index), entry, ...list.items.slice(index)];
      list.total += 1;
    });
  }

  const swipeAction = (entry, status) => ({ ...ACTIONS[status], run: () => setStatus(entry, status) });

  reload();
</script>

<div class="m-view" bind:this={scroller} use:nearEnd={{ onNearEnd: list.loadMore, canLoad: list.canLoad }}>
  <header class="top">
    <h1 class="m-h1">Neu</h1>
    <div class="seg" role="tablist">
      {#each VIEWS as v (v.id)}
        <button role="tab" aria-selected={view === v.id} class:on={view === v.id} onclick={() => choose(v.id)}>{v.label}</button>
      {/each}
    </div>
    {#if !list.loading && !failed}
      <p class="count">
        <span><span class="zahl">{list.total.toLocaleString('de-DE')}</span> {list.total === 1 ? 'Video' : 'Videos'}</span>
        {#if list.total}
          <span class="hinweis"><i class="fa-solid fa-arrow-left"></i> {ACTIONS.dismissed.label}</span>
          <span><i class="fa-solid fa-arrow-right"></i> {ACTIONS[rightTo].label}</span>
        {/if}
      </p>
    {/if}
  </header>

  {#if list.loading}
    <div class="m-spin"><i class="fa-solid fa-spinner fa-spin"></i></div>
  {:else if failed}
    <div class="m-note">
      <p>Die Liste konnte nicht geladen werden.</p>
      <button class="m-btn" onclick={reload}><i class="fa-solid fa-rotate"></i> Erneut versuchen</button>
    </div>
  {:else}
    {#each list.items as entry (entry.id)}
      <SwipeRow right={swipeAction(entry, rightTo)} left={swipeAction(entry, 'dismissed')}>
        <VideoRow language={entry.language} languageSource={entry.language_source}
                  title={entry.title || entry.video_id} channel={entry.channel_name} duration={entry.duration}
                  thumb={isLoaded(entry) ? api.thumbnailUrl(entry.video_id) : api.rssThumbUrl(entry.video_id)}
                  note={formatDateRelative(entry.published)}
                  onopen={isLoaded(entry) ? () => go(`/video/${entry.video_id}`) : null}>
          {#snippet action()}
            {#if isLoaded(entry)}
              <span class="state ok" title="Geladen"><i class="fa-solid fa-circle-check"></i></span>
            {:else if isWaiting(entry)}
              <span class="state wait" title="In der Warteschlange"><i class="fa-solid fa-clock"></i></span>
            {:else}
              <HoldButton label="Laden" onfire={() => load(entry)} />
            {/if}
          {/snippet}
        </VideoRow>
      </SwipeRow>
    {:else}
      <div class="m-note">
        {tab === 'later' ? 'Nichts für später gemerkt.' : view === 'neu' ? 'Seit deinem letzten Besuch kam nichts dazu.' : 'Nichts Neues aus den Abos.'}
      </div>
    {/each}
    {#if list.loadingMore}<div class="m-spin"><i class="fa-solid fa-spinner fa-spin"></i></div>{/if}
  {/if}
</div>

<style>
  .top { padding: calc(var(--m-safe-top) + 18px) 16px 10px; border-bottom: 1px solid var(--m-line); }
  .seg { display: flex; margin-top: 12px; padding: 3px; gap: 3px; background: var(--m-surface-2); border-radius: var(--m-radius); }
  .seg button { flex: 1 1 auto; min-width: 0; min-height: 44px; padding: 0 4px; border-radius: var(--m-radius); color: var(--m-dim); font-weight: 600; white-space: nowrap; }
  .seg button.on { background: var(--m-bg); color: var(--m-text); }
  .count { display: flex; gap: 14px; margin-top: 10px; color: var(--m-faint); font-size: 0.82rem; white-space: nowrap; }
  .count .hinweis { margin-left: auto; }
  .state { width: 52px; height: 52px; display: flex; align-items: center; justify-content: center; font-size: 1.15rem; }
  .state.ok { color: var(--m-ok); }
  .state.wait { color: var(--m-warn); }
</style>
