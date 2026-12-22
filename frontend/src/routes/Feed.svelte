<!--
  TubeVault - Feed: neue Videos der Abos

  Reiter (Aktiv, Später, Weggelegt, Ausgeblendet), im Reiter Aktiv dazu ein
  Zeitraum (utils/feedView.js). Jedes Verschieben lässt sich zurücknehmen,
  auch "Alle ausblenden", das genau die gezeigte Auswahl trifft. Kommt etwas
  Neues dazu, bleibt die Liste stehen und ein Knopf bietet es an.

  Reiter und Zeitraum merkt sich der Browser; alle Filter stehen in der
  Adresse, nach der Rückkehr von einem Video gilt also dieselbe Auswahl.
-->
<script>
  import { get } from 'svelte/store';
  import { onMount } from 'svelte';
  import { api } from '../lib/api/client.js';
  import { toast } from '../lib/stores/notifications.js';
  import { route, navigate, updateParams } from '../lib/router/router.js';
  import { feedVersion } from '../lib/stores/app.js';
  import { getFilter, saveFilters } from '../lib/stores/filterPersist.js';
  import { getSettingNum } from '../lib/stores/settings.js';
  import { startQueue } from '../lib/stores/playlistQueue.js';
  import { infiniteScroll } from '../lib/utils/infiniteScroll.js';
  import { createListLoader } from '../lib/utils/listLoader.svelte.js';
  import { FEED_PERIODS, FEED_TABS, dateGroup, feedPage, feedQuery, isFeedTab, knownPeriod, tabLabel } from '../lib/utils/feedView.js';
  import FeedCard from '../lib/components/feed/FeedCard.svelte';
  import FeedCheckBar from '../lib/components/feed/FeedCheckBar.svelte';
  import BatchToolbar from '../lib/components/common/BatchToolbar.svelte';
  import MultiFilter from '../lib/components/common/MultiFilter.svelte';
  import PageHeader from '../lib/components/common/PageHeader.svelte';
  import StreamDialog from '../lib/components/common/StreamDialog.svelte';
  import SelectableTile from '../lib/components/video/SelectableTile.svelte';

  const VIDEO_TYPES = [
    { id: 'video', label: 'Video', icon: 'fa-solid fa-play' },
    { id: 'short', label: 'Short', icon: 'fa-solid fa-mobile-screen' },
    { id: 'live', label: 'Live', icon: 'fa-solid fa-tower-broadcast' },
  ];
  const EMPTY = {
    later: { icon: 'fa-solid fa-bookmark', title: 'Nichts für später gemerkt', text: 'Das Lesezeichen an einer Kachel legt ein Video hierher.' },
    archived: { icon: 'fa-solid fa-folder', title: 'Nichts weggelegt', text: 'Hier landet, was du ohne Laden zur Seite legst.' },
    dismissed: { icon: 'fa-solid fa-eye-slash', title: 'Nichts ausgeblendet', text: 'Ausgeblendete Videos lassen sich hier wiederherstellen.' },
  };

  const UNDO_ALL_MS = 20000;        // mehr Bedenkzeit als bei einem einzelnen Video

  // ─── Auswahl: Reiter, Zeitraum, Filter ───────────────
  const start = get(route).params || {};
  let tab = $state(isFeedTab(start.tab) ? start.tab : getFilter('feed', 'feedTab', 'active'));
  let period = $state(knownPeriod(start.zeitraum || getFilter('feed', 'period', null)));
  let filter = $state({
    types: start.types || null, channels: start.channels || null, keywords: start.tags || null, languages: start.sprache || null,
    durationMin: start.dmin ? Number(start.dmin) : null, durationMax: start.dmax ? Number(start.dmax) : null,
  });
  let hasFilter = $derived(Object.values(filter).some((v) => v !== null));
  let filterRef = $state(null);
  let sinceId = null;               // Stand vor diesem Besuch, grenzt "Neu" ein

  let tabCounts = $state({ active: 0, later: 0, archived: 0, dismissed: 0 });
  let languageCounts = $state([]);
  let newestId = null;              // jüngster Eintrag beim Laden: später Dazugekommenes bleibt beim Verschieben liegen
  let arrived = $state(0);          // seit dem Laden dazugekommen

  const query = () => feedQuery({ tab, period, sinceId, filter });

  const list = createListLoader(async (page, after) => {
    try {
      // Der Besuch beginnt, sobald das Neue zu sehen ist; der Zähler der Seitenleiste fängt dann von vorn an
      if (!after && tab === 'active') sinceId = (await api.beginFeedVisit()).since_id;
      const data = await api.getFeedVideos(query(), { perPage: getSettingNum('general.videos_per_page', 24), after });
      if (!after) {
        tabCounts = data.tab_counts;
        languageCounts = data.language_counts;
        newestId = data.newest_id;
        arrived = 0;
      }
      return feedPage(data);
    } catch (e) {
      toast.error('Der Feed konnte nicht geladen werden: ' + e.message);
      if (after) throw e;           // Nachladen: die Liste bleibt, der nächste Anstoß versucht es noch einmal
      return { items: [], total: 0 };
    }
  });

  function reload() {
    selected = new Set();
    list.load(true);
  }

  function chooseTab(id) {
    tab = id;
    saveFilters('feed', { feedTab: id });
    updateParams({ tab: id !== 'active' ? id : null });
    reload();
  }

  function choosePeriod(id) {
    period = id;
    saveFilters('feed', { period: id });
    updateParams({ zeitraum: id });
    reload();
  }

  function chooseFilter({ types, channels, keywords, durationMin, durationMax, languages }) {
    filter = { types, channels, keywords, durationMin, durationMax, languages };
    updateParams({ types, channels, tags: keywords, dmin: durationMin, dmax: durationMax, sprache: languages });
    reload();
  }

  // ─── Neues, während die Seite offen ist ──────────────
  async function checkArrived() {
    if (tab !== 'active' || list.loading) return;
    try { arrived = (await api.getBadges()).new_feed || 0; } catch { return; }
    if (arrived && !list.items.length) list.load(true);
  }

  onMount(() => {
    list.load(true);
    let known = get(feedVersion);
    return feedVersion.subscribe((version) => {
      if (version !== known) checkArrived();
      known = version;
    });
  });

  // ─── Zur Seite legen und zurück ──────────────────────
  function shiftCounts(from, to) {
    tabCounts = { ...tabCounts, [from]: Math.max(0, tabCounts[from] - 1), [to]: tabCounts[to] + 1 };
  }

  async function setStatus(entry, status) {
    const from = tab;
    const index = list.items.findIndex((e) => e.id === entry.id);
    const shown = JSON.stringify(query());
    try { await api.setFeedEntryStatus(entry.id, status); } catch (e) { toast.error(e.message); return; }
    list.items = list.items.filter((e) => e.id !== entry.id);
    list.total = Math.max(0, list.total - 1);
    if (selected.has(entry.id)) toggleSelect(entry.id);
    shiftCounts(from, status);
    toast.undo(`${tabLabel(status)}: ${(entry.title || entry.video_id).slice(0, 40)}`, async () => {
      try { await api.setFeedEntryStatus(entry.id, from); } catch (e) { toast.error(e.message); return; }
      shiftCounts(status, from);
      // An die alte Stelle, solange noch dieselbe Liste zu sehen ist
      if (JSON.stringify(query()) !== shown || list.items.some((e) => e.id === entry.id)) return;
      list.items = list.items.toSpliced(Math.min(index, list.items.length), 0, entry);
      list.total += 1;
    });
  }

  let moving = $state(false);
  async function moveShown(to) {
    moving = true;
    try {
      const { move_id, count } = await api.moveFeed({ ...query(), until_id: newestId }, to);
      const text = `${count.toLocaleString('de-DE')} ${count === 1 ? 'Video' : 'Videos'} ${to === 'active' ? 'wiederhergestellt' : 'ausgeblendet'}`;
      toast.undo(text, async () => {
        try { await api.undoFeedMove(move_id); } catch (e) { toast.error(e.message); }
        reload();
      }, UNDO_ALL_MS);
      reload();
    } catch (e) { toast.error(e.message); }
    moving = false;
  }

  // ─── Mehrere wählen: Art ändern ─────────────────────────────
  let selecting = $state(false);
  let selected = $state(new Set());

  function toggleSelect(id) {
    const next = new Set(selected);
    if (!next.delete(id)) next.add(id);
    selected = next;
  }

  function stopSelecting() {
    selecting = false;
    selected = new Set();
  }

  async function setType(type) {
    try { await api.setFeedBulkType([...selected], type.id); } catch (e) { toast.error(e.message); return; }
    list.items = list.items.map((e) => (selected.has(e.id) ? { ...e, video_type: type.id, video_type_safe: type.id } : e));
    toast.success(`${selected.size.toLocaleString('de-DE')} als ${type.label} eingeordnet`);
    selected = new Set();
  }

  // ─── Laden und Abspielen ─────────────────────────────
  let sending = $state(new Set());
  let streamDialog = $state(null);

  const byQuality = (a, b) => (parseInt(b.quality) || 0) - (parseInt(a.quality) || 0);
  const watchUrl = (entry) => `https://www.youtube.com/watch?v=${entry.video_id}`;

  async function openStreams(entry) {
    streamDialog = { entry, streams: [], captions: [], loading: true, selectedVideoItag: null, selectedAudioItag: null, mergeAudio: true };
    try {
      const info = await api.getVideoInfo(watchUrl(entry));
      const streams = info.streams || [];
      const videoStreams = streams.filter((s) => s.type === 'video').sort(byQuality);
      const audioStreams = streams.filter((s) => s.type === 'audio').sort(byQuality);
      const needsAudio = entry.audio_only || !videoStreams[0]?.is_progressive;
      streamDialog = {
        ...streamDialog, streams, videoStreams, audioStreams,
        captions: info.captions || [], title: info.title, loading: false, alreadyDownloaded: info.already_downloaded,
        selectedVideoItag: entry.audio_only ? null : videoStreams[0]?.itag || null,
        selectedAudioItag: needsAudio ? audioStreams[0]?.itag || null : null,
      };
    } catch (e) {
      toast.error(`Streams nicht abrufbar: ${e.message}`);
      streamDialog = null;
    }
  }

  // Nur senden, was hier ausdrücklich gewählt wurde: Qualität und "nur Ton" des
  // Kanals löst das Backend auf (Auftrag > Kanal > Einstellungen)
  async function load(entry, { itag = null, audioItag = null, mergeAudio = true, audioOnly = false, priority = 0 } = {}) {
    const onlyAudio = audioOnly || !!entry.audio_only;
    sending = new Set([...sending, entry.video_id]);
    try {
      await api.addDownload({
        url: watchUrl(entry), itag: onlyAudio ? null : itag, audio_itag: audioItag,
        merge_audio: onlyAudio ? false : mergeAudio, priority, ...(onlyAudio ? { audio_only: true } : {}),
      });
      toast.success(`${priority >= 10 ? 'Lädt sofort' : 'In der Warteschlange'}: ${entry.title || entry.video_id}`);
      streamDialog = null;
      list.items = list.items.map((e) => (e.id === entry.id ? { ...e, is_in_queue: 1, queue_status: 'queued' } : e));
    } catch (e) { toast.error(e.message); }
    sending = new Set([...sending].filter((id) => id !== entry.video_id));
  }

  function open(entry) {
    if (selecting) { toggleSelect(entry.id); return; }
    // Die gezeigten Einträge als Reihe; Vor und Zurück überspringen, was nicht geladen ist
    const queue = list.items.map((e) => ({
      id: e.video_id, title: e.title || e.video_id, channel_name: e.channel_name || '', duration: e.duration || 0,
      loaded: e.video_status === 'ready',
    }));
    if (queue.length > 1) startQueue(null, 'Feed', queue, list.items.indexOf(entry));
    navigate(`/watch/${entry.video_id}`);
  }
</script>

<div class="tv-seite">
 <div class="tv-seitenkopf">
  <FeedCheckBar />

  <PageHeader title="Feed" icon="fa-solid fa-rss" count={list.loading && !list.total ? null : list.total}
              {hasFilter} onClearFilter={() => filterRef?.reset()}>
    <button class="tv-knopf" onclick={() => navigate('/subscriptions')}><i class="fa-solid fa-tv"></i> Kanäle</button>
    <button class="tv-knopf" class:aktiv={selecting} onclick={() => selecting ? stopSelecting() : selecting = true}>
      <i class="fa-{selecting ? 'solid fa-xmark' : 'regular fa-square-check'}"></i> {selecting ? 'Abbrechen' : 'Auswählen'}
    </button>
    <button class="tv-knopf" onclick={() => moveShown(tab === 'active' ? 'dismissed' : 'active')}
            disabled={moving || list.loading || !list.total}
            title="Betrifft alle {list.total.toLocaleString('de-DE')} Videos dieser Auswahl, lässt sich rückgängig machen">
      <i class="fa-solid {moving ? 'fa-spinner fa-spin' : tab === 'active' ? 'fa-eye-slash' : 'fa-rotate-left'}"></i>
      {tab === 'active' ? 'Alle ausblenden' : 'Alle wiederherstellen'}
      <span class="zahl">({list.total.toLocaleString('de-DE')})</span>
    </button>
  </PageHeader>

  <div class="ansicht">
    <div class="tv-reiter">
      {#each FEED_TABS as t (t.id)}
        <button class:aktiv={tab === t.id} onclick={() => chooseTab(t.id)}>
          <i class={t.icon}></i> {t.label}
          {#if tabCounts[t.id]}<span class="tv-zaehler">{tabCounts[t.id].toLocaleString('de-DE')}</span>{/if}
        </button>
      {/each}
    </div>
    {#if tab === 'active'}
      <div class="zeitraum" role="group" aria-label="Zeitraum">
        {#if arrived}
          <button class="tv-knopf klein haupt" onclick={reload}>
            <i class="fa-solid fa-arrow-up"></i> <span class="zahl">{arrived.toLocaleString('de-DE')}</span> {arrived === 1 ? 'neues' : 'neue'} anzeigen
          </button>
        {/if}
        <span class="tv-etikett">Zeitraum</span>
        {#each FEED_PERIODS as p (p.id)}
          <button class="tv-chip" class:aktiv={period === p.id} title={p.title} onclick={() => choosePeriod(p.id)}>{p.label}</button>
        {/each}
      </div>
    {/if}
  </div>

  <MultiFilter bind:this={filterRef} showTags={true} showDuration={true} showLanguages={true} {languageCounts}
               feedTab={tab} initial={filter} onchange={chooseFilter} />

  {#if selecting}
    <BatchToolbar selectedCount={selected.size} totalCount={list.items.length} onDone={stopSelecting}
                  onSelectAll={() => selected = new Set(list.items.map((e) => e.id))}>
      <span class="tv-etikett">Art ändern</span>
      {#each VIDEO_TYPES as t (t.id)}
        <button class="tv-knopf klein" onclick={() => setType(t)}><i class={t.icon}></i> {t.label}</button>
      {/each}
    </BatchToolbar>
  {/if}
 </div>

 <!-- Nur die Liste rollt -->
 <div class="tv-rollfeld" data-scroll-root>
  {#if list.loading}
    <div class="tv-leer"><i class="fa-solid fa-spinner fa-spin"></i> Lädt ...</div>
  {:else if list.items.length}
    <div class="tv-raster">
      {#each list.items as entry, i (entry.id)}
        {#if tab === 'active'}
          {@const group = dateGroup(entry.published)}
          {#if i === 0 || group !== dateGroup(list.items[i - 1].published)}<h2 class="gruppe tv-etikett">{group}</h2>{/if}
        {/if}
        <SelectableTile {selecting} selected={selected.has(entry.id)} ontoggle={() => toggleSelect(entry.id)}>
          <FeedCard {entry} active={tab === 'active'} busy={sending.has(entry.video_id)} onopen={() => open(entry)}
                    onstreams={() => openStreams(entry)} onload={() => load(entry)} onstatus={(status) => setStatus(entry, status)} />
        </SelectableTile>
      {/each}
    </div>
    <div class="nachlade-marke" use:infiniteScroll={{ onLoadMore: list.loadMore, canLoad: list.canLoad, rootMargin: '200px' }}></div>
    {#if list.loadingMore}<div class="tv-leer"><i class="fa-solid fa-spinner fa-spin"></i> Lädt weitere ...</div>{/if}
  {:else}
    <div class="tv-leer">
      {#if hasFilter}
        <p>Keine Videos für diesen Filter.</p>
        <button class="tv-knopf" onclick={() => filterRef?.reset()}>Filter zurücksetzen</button>
      {:else if tab !== 'active'}
        <i class="{EMPTY[tab].icon} gross"></i>
        <h3>{EMPTY[tab].title}</h3>
        <p>{EMPTY[tab].text}</p>
      {:else if period !== 'alles'}
        <p>{period === 'neu' ? 'Seit deinem letzten Besuch kam nichts dazu.' : 'In diesem Zeitraum liegt nichts Neues.'}</p>
        <button class="tv-knopf" onclick={() => choosePeriod(period === 'neu' ? '30' : 'alles')}>
          {period === 'neu' ? 'Letzte 30 Tage zeigen' : 'Alles zeigen'}</button>
      {:else}
        <p>Sobald deine Kanäle neue Videos veröffentlichen, erscheinen sie hier.</p>
        <button class="tv-knopf" onclick={() => navigate('/subscriptions')}>Kanäle verwalten</button>
      {/if}
    </div>
  {/if}
 </div>
</div>

<StreamDialog dialog={streamDialog} showAudioOnly={true} forceAudioOnly={!!streamDialog?.entry?.audio_only}
              ondownload={(choice) => load(streamDialog.entry, choice)} onclose={() => streamDialog = null} />

<style>
  .ansicht { display: flex; flex-wrap: wrap; align-items: center; gap: var(--tv-a2) var(--tv-a4); margin-bottom: var(--tv-a3); }
  .zeitraum { margin-left: auto; display: flex; flex-wrap: wrap; align-items: center; gap: var(--tv-a2); }

  .tv-raster { margin-top: var(--tv-a2); }
  .gruppe { grid-column: 1 / -1; margin: 0; }
  .gruppe:not(:first-child) { margin-top: var(--tv-a2); }
  .nachlade-marke { height: 1px; }
  .tv-leer h3 { margin: var(--tv-a3) 0 var(--tv-a1); color: var(--tv-text-2); }
  .tv-leer .tv-knopf { margin-top: var(--tv-a3); }
  .gross { font-size: 40px; }
</style>
