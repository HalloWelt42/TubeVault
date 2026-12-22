<script>
  import { api, createActivitySocket } from '../lib/api/client.js';
  import ConfirmDialog from '../lib/components/common/ConfirmDialog.svelte';
  import AudioTrackSwitch from '../lib/components/watch/AudioTrackSwitch.svelte';
  import { settings } from '../lib/stores/settings.js';
  import { dubbingEnabled } from '../lib/utils/dubbingActions.js';
  import DubDialog from '../lib/components/watch/DubDialog.svelte';
  import { keepVolume } from '../lib/utils/playerVolume.js';
  let dubRef;
  let confirmRef;
  import { route, navigate, updateParams } from '../lib/router/router.js';
  import { toast } from '../lib/stores/notifications.js';
  import { onMusicChange } from '../lib/utils/musicChanges.js';
  import { setVideoMusic } from '../lib/utils/videoMusic.js';
  import { getSettingNum, getSettingBool } from '../lib/stores/settings.js';
  import { formatDuration, formatSize, formatDate, formatViews, formatStreamSize, truncate, streamUnavailableLabel } from '../lib/utils/format.js';
  import { formatDescription, parseDescClick } from '../lib/utils/description.js';
  import { marked } from 'marked';
  import ChapterPanel from '../lib/components/watch/ChapterPanel.svelte';
  import AdMarkerPanel from '../lib/components/watch/AdMarkerPanel.svelte';
  import SubtitlePanel from '../lib/components/watch/SubtitlePanel.svelte';
  import SubtitleLiveSidebar from '../lib/components/watch/SubtitleLiveSidebar.svelte';
  import NotesSidebar from '../lib/components/watch/NotesSidebar.svelte';
  import EditPanel from '../lib/components/watch/EditPanel.svelte';
  import MetaPanel from '../lib/components/watch/MetaPanel.svelte';
  import LyricsPanel from '../lib/components/watch/LyricsPanel.svelte';
  import VideoLinkDialog from '../lib/components/watch/VideoLinkDialog.svelte';
  import LikeBar from '../lib/components/common/LikeBar.svelte';
  import AddToPlaylistDialog from '../lib/components/common/AddToPlaylistDialog.svelte';
  import { playlistQueue, nextInQueue, prevInQueue, nextItem, prevItem, hasNext, hasPrev, stopQueue, playAtIndex, startQueue, queueSource } from '../lib/stores/playlistQueue.js';
  import { watchList } from '../lib/stores/watchList.svelte.js';
  import { activateMiniPlayer, deactivateMiniPlayer, getMiniPlayerState } from '../lib/stores/miniPlayer.js';
  import QuickPlaylistBtn from '../lib/components/common/QuickPlaylistBtn.svelte';
  import { getFilter, saveFilters } from '../lib/stores/filterPersist.js';
  import { skipTarget } from '../lib/utils/adSkip.js';
  import { scrollWithin } from '../lib/utils/scrollRoot.js';
  import { untrack } from 'svelte';
  import { videoSession } from '../lib/stores/videoSession.svelte.js';
  import { playlistIdOf, removeFromPlaylist } from '../lib/utils/playlistRemoval.js';
  import DeviceButton from '../lib/components/remote/DeviceButton.svelte';
  import CompatibleNotice from '../lib/components/watch/CompatibleNotice.svelte';
  import PlayerHint from '../lib/components/watch/PlayerHint.svelte';
  import ShortcutsCard from '../lib/components/overview/ShortcutsCard.svelte';
  import { usePageKeys } from '../lib/stores/keyboard.js';
  import { playerKeys } from '../lib/utils/playerKeys.js';
  import { PlayableSource } from '../lib/utils/playableSource.svelte.js';

  marked.setOptions({ breaks: true, gfm: true });
  function renderMarkdown(text) {
    if (!text) return '';
    try { return marked.parse(text); } catch { return text; }
  }

  let video = $state(null);
  let isFav = $state(false);
  let showFullDesc = $state(false);
  let videoEl = $state(null);
  // Farb-Invertierung (für helle Vorlesungsfolien). Persistent über
  // Videos hinweg via localStorage – bei Vorlesungsserien praktisch.
  let invertColors = $state(
    (() => { try { return localStorage.getItem('player.invert') === '1'; } catch { return false; } })()
  );
  function toggleInvert() {
    invertColors = !invertColors;
    try { localStorage.setItem('player.invert', invertColors ? '1' : '0'); } catch {}
  }
  let plListEl = $state(null);
  let positionRestored = $state(false);
  let saveTimer = $state(null);
  let playRecorded = $state(false);
  let previewMode = $state(false);
  let downloadingPreview = $state(false);

  // Stream-Auswahl Dialog (Preview-Modus)
  let streamDialog = $state(null);

  // Tabs: info, chapters, ads, subtitles, meta, edit
  let activeTab = $state('info');

  // ─── Tab-Gedächtnis: zuletzt aktiver Tab pro Video (max. 300 Einträge) ───
  const TAB_MEM_KEY = 'tv-watch-tab-mem';
  function loadTabMem() {
    try { const m = JSON.parse(localStorage.getItem(TAB_MEM_KEY) || '[]'); return Array.isArray(m) ? m : []; }
    catch { return []; }
  }
  function rememberTab(videoId, tab) {
    if (!videoId) return;
    let mem = loadTabMem().filter(([vid]) => vid !== videoId);
    mem.push([videoId, tab]);
    if (mem.length > 300) mem = mem.slice(-300);
    try { localStorage.setItem(TAB_MEM_KEY, JSON.stringify(mem)); } catch {}
  }
  function recallTab(videoId) {
    return loadTabMem().find(([vid]) => vid === videoId)?.[1] || null;
  }
  function selectTab(id) {
    activeTab = id;
    rememberTab(video?.id, id);
  }

  // ─── Seiten-Panel (Lyrics/Untertitel/Notizen): EIN State statt 3 Booleans,
  //     damit die Exklusivität strukturell gilt. Einklapp-Zustand wird gemerkt.
  let activeSidePanel = $state(null);          // null | 'lyrics' | 'subtitles' | 'notes'
  let sidePanelCollapsed = $state(getFilter('watch', 'sidePanelCollapsed', false));
  let plCollapsed = $state(getFilter('watch', 'plCollapsed', false));
  let lyricsManualClose = $state(false);
  let lyricsLocked = $state(false);

  const SIDE_PANELS = {
    lyrics: { icon: 'fa-solid fa-music', label: 'Lyrics' },
    subtitles: { icon: 'fa-solid fa-closed-captioning', label: 'Untertitel' },
    notes: { icon: 'fa-solid fa-note-sticky', label: 'Notizen' },
  };

  function setSidePanelCollapsed(v) {
    sidePanelCollapsed = v;
    saveFilters('watch', { sidePanelCollapsed: v });
  }
  function setPlCollapsed(v) {
    plCollapsed = v;
    saveFilters('watch', { plCollapsed: v });
  }

  let videoPlaylists = $state([]);  // Playlists die dieses Video enthalten
  let plStripIdx = $state(0);  // Welche Playlist im Strip angezeigt wird
  let neighbors = $state({ prev: null, next: null });  // ohne Warteschlange: aus der Liste, aus der man kommt, sonst Bestand

  // Woher die Reihe für Vor und Zurück kommt. Eine laufende Playlist nennt die Leiste schon selbst;
  // ohne Liste steht "Bibliothek" nur, wenn sonst nichts dort stünde
  let origin = $derived.by(() => {
    const q = $playlistQueue;
    if (q.active) {
      const inStrip = q.playlistId !== null && videoPlaylists[plStripIdx]?.id === q.playlistId;
      return inStrip ? null : { icon: 'fa-list-ul', label: q.playlistName, hint: `Reihe: ${q.playlistName}` };
    }
    if (watchList.label) return { icon: 'fa-list-ul', label: watchList.label, hint: `Reihe: ${watchList.hint}` };
    if (videoPlaylists.length) return null;
    return { icon: 'fa-clock-rotate-left', label: 'Bibliothek', hint: 'Reihe: alle Videos nach Ladedatum' };
  });

  // Fernsteuerung (stores/remote.svelte.js): dieses Video ist von anderen Geräten bedienbar;
  // läuft es aus einer Playlist, nimmt das Minus es dort heraus
  const queuePlaylist = () => ($playlistQueue.active ? playlistIdOf($playlistQueue.source) : null);
  const remoteNav = {
    next: () => skipNext(),
    prev: () => skipPrev(),
    hasNext: () => ($playlistQueue.active ? hasNext() : !!neighbors.next),
    hasPrev: () => ($playlistQueue.active ? hasPrev() : !!neighbors.prev),
    queue: () => ($playlistQueue.active ? { liste: $playlistQueue.source, idx: $playlistQueue.currentIndex } : {}),
    canRemove: () => !!queuePlaylist(),
    remove: () => removeFromPlaylist(queuePlaylist(), video, skipNext),
  };
  $effect(() => {
    const el = videoEl;
    const id = video?.id;
    if (!el || !id) return;
    untrack(() => videoSession.attach(el, { id, title: video.title, channel_name: video.channel_name, duration: video.duration }, remoteNav));
    return () => videoSession.detach(el);
  });

  // Shared state (übergeben an Komponenten)
  let chapters = $state([]);
  let adMarkers = $state([]);
  let skipRanges = $state([]);   // Werbestellen, zusammengefasst (vom Backend)
  let adCheckedAt = $state(null);
  let subtitles = $state([]);
  let videoLinkDialog = $state(null);
  let videoLinks = $state({});  // { linked_video_id: { title, channel_name, thumbnail_path, ... } }

  // Like/Dislike-Daten
  let likesData = $state(null);
  let addToPlaylistVideoId = $state(null);

  async function loadLikes(videoId) {
    if (!videoId || videoId.length !== 11) { likesData = null; return; }   // nur Videos der Quelle
    try {
      likesData = await api.getVideoLikes(videoId);
    } catch { likesData = null; }
  }
  let thumbKey = $state(Date.now());  // Cache-Busting für Thumbnails
  let mediaKey = $state(0);           // wird erhöht, wenn die Videodatei ersetzt wurde
  const source = new PlayableSource();   // Original oder kompatible Fassung, je nach Gerät
  $effect(() => () => source.close());


  async function loadVideo() {
    const id = $route.id;
    if (!id) { navigate('/'); return; }
    // MiniPlayer deaktivieren wenn wir das gleiche (oder ein anderes) Video laden
    const mpState = getMiniPlayerState();
    if (mpState.active) deactivateMiniPlayer();
    positionRestored = false;
    playRecorded = false;
    previewMode = false;

    // Tab: URL-Param gewinnt, sonst zuletzt aktiver Tab dieses Videos
    const params = $route.params || {};
    activeTab = params.tab || recallTab(id) || 'info';

    try {
      const v = await api.getVideoPreview(id);
      // WICHTIG: previewMode VOR video setzen. Sonst rendert das Template
      // kurz das <video src=streamUrl> für ein nicht-heruntergeladenes
      // Video → 404 auf /api/player/<id>. Reihenfolge verhindert den Race.
      previewMode = v.preview_mode || false;
      video = v;

      if (!previewMode) {
        source.open(id);
        const favCheck = await api.checkFavorite(id);
        isFav = favCheck.is_favorite;
        loadChapters(id);
        loadAdMarkers(id);
        loadSubtitles(id);
        loadVideoLinks(id);
        loadLikes(id);
        loadVideoPlaylists(id);
        loadNeighbors(id);

        // Auto-Enrich: SponsorBlock, Kapitel, Untertitel, Thumbnail nachladen
        autoEnrichVideo(id);

        // Warteschlange aus der Adresse wiederherstellen (Playlist, Favoritenliste ...)
        const urlPl = queueSource(params.pl);
        const urlIdx = parseInt(params.idx) || 0;
        if (urlPl && !$playlistQueue.active) {
          try {
            const collection = await api.getCollection(urlPl);
            // Beim laufenden Video weitermachen, auch wenn die Reihe gemischt war
            const playable = (collection.items || []).filter(v => v.loaded !== false);
            const here = playable.findIndex(v => v.id === id);
            if (playable.length) startQueue(urlPl, collection.title, playable, here >= 0 ? here : urlIdx);
          } catch {}
        }

        // Seiten-Panel aus URL oder Lyrics-Auto-Open
        const urlLyrics = params.lyrics;
        const anotherPanelActive = (activeSidePanel && activeSidePanel !== 'lyrics') || $playlistQueue.active;
        if (urlLyrics === '1') {
          activeSidePanel = 'lyrics';
          lyricsLocked = true;
        } else if (lyricsLocked) {
          activeSidePanel = 'lyrics';
        } else if (!lyricsManualClose && !anotherPanelActive) {
          // Auto-Open nur wenn kein anderes Panel/Playlist offen ist —
          // der Platz gehört sonst dem, was der User bewusst geöffnet hat.
          try {
            const lyr = await api.getLyrics(id);
            if (lyr.is_music || lyr.has_lyrics) activeSidePanel = 'lyrics';
            else if (activeSidePanel === 'lyrics') activeSidePanel = null;
          } catch { if (activeSidePanel === 'lyrics') activeSidePanel = null; }
        }
      }
      watchForDownload();
    } catch (e) {
      toast.error('Video nicht gefunden');
      navigate('/library');
    }
  }

  async function startPreviewDownload({ itag = null, audioItag = null, mergeAudio = true, priority = 0 } = {}) {
    const id = $route.id;
    if (!id || downloadingPreview) return;
    downloadingPreview = true;
    try {
      await api.addDownload({
        url: `https://www.youtube.com/watch?v=${id}`,
        // Qualität und Nur-Audio: Kanal bzw. Einstellungen (Backend löst auf)
        itag, audio_itag: audioItag, merge_audio: mergeAudio, priority,
      });
      const label = priority >= 10 ? 'Sofort-Download gestartet' : 'In die Warteschlange gelegt';
      toast.success(label);
      streamDialog = null;
    } catch (e) { toast.error(e.message); }
    finally { downloadingPreview = false; }
  }

  async function openPreviewStreamDialog() {
    const id = $route.id;
    if (!id) return;
    streamDialog = { loading: true, streams: [], videoStreams: [], audioStreams: [], captions: [], selectedVideoItag: null, selectedAudioItag: null, mergeAudio: true };
    try {
      const info = await api.getVideoInfo(`https://www.youtube.com/watch?v=${id}`);
      const videoStreams = (info.streams || [])
        .filter(s => s.type === 'video')
        .sort((a, b) => (parseInt(b.quality) || 0) - (parseInt(a.quality) || 0));
      const audioStreams = (info.streams || [])
        .filter(s => s.type === 'audio')
        .sort((a, b) => (parseInt(b.quality) || 0) - (parseInt(a.quality) || 0));
      streamDialog = {
        ...streamDialog,
        streams: info.streams || [],
        videoStreams, audioStreams,
        captions: info.captions || [],
        title: info.title,
        loading: false,
        unavailableReason: info.unavailable_reason || null,
        alreadyDownloaded: info.already_downloaded,
        // Auto-Preselect: bestes Video + bestes Audio
        selectedVideoItag: videoStreams[0]?.itag || null,
        selectedAudioItag: videoStreams[0]?.is_progressive ? null : (audioStreams[0]?.itag || null),
      };
    } catch (e) {
      toast.error(`Stream-Info: ${e.message}`);
      streamDialog = null;
    }
  }

  function goBack() {
    // Zurück zum Feed als Standard-Rücksprung
    navigate('/feed');
  }

  // YouTube-Video-ID aus URL extrahieren
  async function loadChapters(id) {
    try {
      const res = await api.getChapters(id);
      chapters = res.chapters || [];
    } catch { chapters = []; }
  }

  async function loadAdMarkers(id) {
    try {
      const res = await api.getAdMarkers(id);
      adMarkers = res.ad_markers || [];
      skipRanges = res.skip_ranges || [];
      adCheckedAt = res.checked_at || null;
    } catch { adMarkers = []; skipRanges = []; adCheckedAt = null; }
  }

  // Zeitstring "mm:ss" oder "hh:mm:ss" oder Sekunden zu Sekunden
  function getCurrentPlayerTime() {
    return videoEl ? Math.floor(videoEl.currentTime) : 0;
  }

  // Werbestellen überspringen: bei jedem timeupdate prüfen
  function onTimeUpdate() {
    const target = videoEl ? skipTarget(videoEl.currentTime, skipRanges, videoEl.duration) : null;
    if (target != null) {
      videoEl.currentTime = target;
      toast.info('Werbung übersprungen');
    }
    maybeSyncUrl();
  }

  async function loadSubtitles(id) {
    try {
      const res = await api.getSubtitles(id);
      subtitles = res.subtitles || [];
    } catch { subtitles = []; }
  }

  async function loadVideoLinks(id) {
    try {
      // Auto-Link: verknüpfe automatisch YT-IDs aus Beschreibung die schon lokal sind
      await api.autoLinkDescription(id);
      const res = await api.getVideoLinks(id);
      const map = {};
      for (const link of (res.links || [])) {
        map[link.linked_video_id] = link;
      }
      videoLinks = map;
    } catch { videoLinks = {}; }
  }

  function onLinkedUpdate() {
    if (video?.id) loadVideoLinks(video.id);
  }

  // Position
  function onVideoLoaded() {
    if (source.rejected(videoEl)) return;
    if (!video || positionRestored) return;
    positionRestored = true;

    if (videoEl) keepVolume(videoEl);

    const lastPos = video.last_position || 0;
    const q = $playlistQueue;
    const urlTime = parseInt($route.params?.t) || 0;

    // URL-Zeitstempel hat Vorrang
    if (urlTime > 0 && videoEl) {
      videoEl.currentTime = urlTime;
    } else if (q.active && !q.resume) {
      if (videoEl) videoEl.currentTime = 0;
    } else if (lastPos > 5 && videoEl && video.duration && lastPos < video.duration - 10) {
      videoEl.currentTime = lastPos;
      toast.info(`Fortgesetzt bei ${formatDuration(lastPos)}`);
    }

    // In einer laufenden Playlist geht es von selbst weiter, ebenso nach einer Übergabe von einem anderen Gerät
    if ((q.active || $route.params?.weiter) && videoEl) {
      videoEl.play().catch(() => {});
    }

    startPositionSaving();
  }

  function startPositionSaving() {
    stopPositionSaving();
    saveTimer = setInterval(() => saveCurrentPosition(), 10000);
  }

  function stopPositionSaving() {
    if (saveTimer) { clearInterval(saveTimer); saveTimer = null; }
  }

  async function saveCurrentPosition() {
    if (!videoEl || !video) return;
    const pos = videoEl.currentTime;
    if (pos < 2) return;
    try { await api.savePosition(video.id, pos); } catch {}
  }

  function onPlay() {
    if (!playRecorded && video) {
      playRecorded = true;
      api.recordPlay(video.id, videoEl?.currentTime || 0).catch(() => {});
    }
    startPositionSaving();
  }

  function onPause() { saveCurrentPosition(); stopPositionSaving(); }

  function onEnded() {
    stopPositionSaving();
    // Bis zum Ende gesehen: Stelle ans Ende (zählt als gesehen); das Fortsetzen
    // überspringt das Ende, beim nächsten Mal beginnt das Video also vorn
    if (video) api.savePosition(video.id, Math.floor(video.duration || videoEl?.duration || 0)).catch(() => {});

    // Warteschlange: das nächste geladene Video abspielen (auch im Vollbild)
    const nextId = nextInQueue(true);
    if (nextId) navigate(`/watch/${nextId}`);
  }

  // Queue-Navigation (Fullscreen-sicher)
  function playNextInQueue() {
    const nextId = nextInQueue();
    if (nextId) navigate(`/watch/${nextId}`);
  }

  function playPrevInQueue() {
    const prevId = prevInQueue();
    if (prevId) navigate(`/watch/${prevId}`);
  }

  // Sidebar: Video an bestimmtem Index abspielen
  // ─── URL State Sync ────────────────────────────────────
  function syncUrlState() {
    const q = $playlistQueue;
    updateParams({
      t: videoEl && videoEl.currentTime > 5 ? Math.floor(videoEl.currentTime) : null,
      pl: q.active ? q.source : null,
      idx: q.active ? q.currentIndex : null,
      lyrics: activeSidePanel === 'lyrics' ? '1' : null,
    });
  }

  // Debounced URL sync on timeupdate (every 10s)
  let lastUrlSync = 0;
  function maybeSyncUrl() {
    if (!positionRestored) return;  // Warte bis Video geladen
    const now = Date.now();
    if (now - lastUrlSync > 10000) {
      lastUrlSync = now;
      syncUrlState();
    }
  }

  // ─── Playlist-Picker ─────────────────────────────────────
  async function loadVideoPlaylists(id) {
    try {
      const allPl = await api.getPlaylists();
      const withVideo = [];
      for (const pl of allPl) {
        try {
          const full = await api.getPlaylist(pl.id);
          const idx = (full.videos || []).findIndex(v => v.id === id);
          if (idx >= 0) {
            withVideo.push({ ...full, currentIdx: idx });
          }
        } catch {}
      }
      videoPlaylists = withVideo;
      // Auto-select: aktive Playlist oder erste
      const q = $playlistQueue;
      if (q.active) {
        const activeIdx = withVideo.findIndex(p => p.id === q.playlistId);
        plStripIdx = activeIdx >= 0 ? activeIdx : 0;
      } else {
        plStripIdx = 0;
      }
    } catch { videoPlaylists = []; }
  }

  async function loadNeighbors(id) {
    try {
      neighbors = await watchList.neighbors(id);
    } catch { neighbors = { prev: null, next: null }; }
  }

  async function autoEnrichVideo(id) {
    try {
      const res = await api.autoEnrich(id);
      const e = res.enriched || {};
      let reloaded = false;
      if (e.chapters > 0) { await loadChapters(id); reloaded = true; }
      if (e.chapter_thumbs > 0) { await loadChapters(id); }
      if (e.subtitles > 0) { await loadSubtitles(id); reloaded = true; }
      if (e.thumbnail) { thumbKey = Date.now(); }
    } catch(e) { /* Stille Fehler – kein Toast */ }
  }

  async function startPlaylistFromStrip(pl) {
    startQueue(pl.id, pl.name, pl.videos, pl.currentIdx >= 0 ? pl.currentIdx : 0);
    lyricsLocked = true;
    activeSidePanel = 'lyrics';
    syncUrlState();
  }

  // ─── Seiten-Panel Toggle (Exklusivität steckt im einen State) ───
  function toggleSidebar(which) {
    if (activeSidePanel === which) {
      activeSidePanel = null;
      if (which === 'lyrics') { lyricsManualClose = true; lyricsLocked = false; }
    } else {
      activeSidePanel = which;
      if (which !== 'lyrics') lyricsManualClose = true;
      sidePanelCollapsed = false;  // bewusstes Öffnen klappt immer aus
    }
    syncUrlState();
  }

  function skipNext() {
    // Playlist-Modus: nächstes in Queue
    if ($playlistQueue.active) {
      const id = nextInQueue();
      if (id) navigate(`/watch/${id}`);
      return;
    }
    if (neighbors.next) navigate(`/watch/${neighbors.next.id}`);
  }

  function skipPrev() {
    if ($playlistQueue.active) {
      const id = prevInQueue();
      if (id) navigate(`/watch/${id}`);
      return;
    }
    if (neighbors.prev) navigate(`/watch/${neighbors.prev.id}`);
  }

  // Tasten dieser Seite (utils/playerKeys.js); "?" zeigt sie unter dem Bild
  let hintRef = $state(null);
  let shortcutsEl = $state(null);
  let showShortcuts = $state(false);
  const keys = playerKeys({
    el: () => videoEl,
    chapters: () => chapters,
    skipRanges: () => skipRanges,
    next: () => skipNext(),
    prev: () => skipPrev(),
    hint: (icon, text) => hintRef?.show(videoEl, icon, text),
  });
  $effect(() => usePageKeys(keys));
  $effect(() => {
    const toggle = () => { showShortcuts = !showShortcuts; };
    window.addEventListener('tubevault:show-shortcuts', toggle);
    return () => window.removeEventListener('tubevault:show-shortcuts', toggle);
  });
  $effect(() => { shortcutsEl?.scrollIntoView({ block: 'nearest' }); });

  function playFromSidebar(index) {
    const id = playAtIndex(index);
    if (id) navigate(`/watch/${id}`);
  }

  // Chapter klick → seek
  function seekToChapter(startTime) {
    if (videoEl) {
      videoEl.currentTime = startTime;
      videoEl.play();
    }
  }

  // Subtitle toggle
  // Favoriten
  async function toggleFavorite() {
    if (!video) return;
    try {
      if (isFav) {
        await api.removeFavorite(video.id);
        isFav = false;
        toast.info('Aus Favoriten entfernt');
      } else {
        await api.addFavorite({ video_id: video.id, list_name: 'Standard' });
        isFav = true;
        toast.success('Zu Favoriten hinzugefügt');
      }
    } catch (e) { toast.error(e.message); }
  }

  // Musik oder nicht, von Hand (auch das Liedtext-Fenster kann es umstellen: beide folgen einander)
  async function toggleMusic() {
    if (!video) return;
    try { video.is_music = await setVideoMusic(video.id, !video.is_music); } catch (e) { toast.error(e.message); }
  }
  $effect(() => onMusicChange((change) => {
    if (video && change.music?.id === video.id) video.is_music = change.music.is_music;
  }));

  async function archiveFromWatch() {
    if (!video) return;
    try {
      if (video.is_archived) {
        await api.unarchiveVideo(video.id);
        video.is_archived = 0;
        toast.success('Dearchiviert');
      } else {
        await api.archiveVideo(video.id);
        video.is_archived = 1;
        toast.success('Archiviert');
      }
      // Listen (Library/Archives/Dashboard etc.) benachrichtigen,
      // damit sie beim Zurück-Navigieren den neuen Zustand zeigen.
      window.dispatchEvent(new CustomEvent('tubevault:video-mutated',
        { detail: { id: video.id, action: video.is_archived ? 'archived' : 'unarchived' } }));
    } catch (e) { toast.error(e.message); }
  }

  async function toggleSuggest() {
    if (!video || previewMode) return;
    let next;
    if (!video.suggest_override) next = 'exclude';
    else if (video.suggest_override === 'exclude') next = 'include';
    else next = 'reset';
    try {
      await api.updateVideoSuggest(video.id, next);
      video.suggest_override = next === 'reset' ? null : next;
      const labels = { exclude: 'Aus Vorschlägen entfernt', include: 'In Vorschläge aufgenommen', reset: 'Standard wiederhergestellt' };
      toast.success(labels[next] || 'Aktualisiert');
    } catch (e) { toast.error(e.message); }
  }

  async function deleteVideo() {
    if (!video || previewMode) return;
    const ok = await confirmRef.ask(
      'Video löschen?',
      'Das Video wird restlos entfernt: Datei, Tonspuren, Untertitel, Notizen, Verlauf und '
      + 'Playlist-Einträge. Es lässt sich später von Hand neu laden.');
    if (!ok) return;
    const backTo = video.is_archived ? '/archives' : '/library';
    try {
      await api.deleteVideo(video.id);
      toast.success('Video gelöscht');
      window.dispatchEvent(new CustomEvent('tubevault:video-mutated',
        { detail: { id: video.id, action: 'deleted' } }));
      navigate(backTo);
    } catch (e) { toast.error(e.message); }
  }

  // Phase 3: Metadata bearbeiten
  function filterByTag(tag) {
    // Der Filter reist in der URL mit. Ziel ist die Liste, in der dieses Video
    // selbst steht (Archiv oder Bibliothek) - sonst führt der Tag ins Leere.
    navigate(video?.is_archived ? '/archives' : '/library', { tags: tag });
  }

  async function setRating(r) {
    if (!video) return;
    const newRating = video.rating === r ? 0 : r;
    try {
      await api.setVideoRating(video.id, newRating);
      video = { ...video, rating: newRating };
    } catch (e) { toast.error(e.message); }
  }

  let actSocket = $state(null);
  function cleanup() {
    // Mini-Player aktivieren wenn Video lief
    if (video && videoEl && videoEl.currentTime > 1 && !videoEl.ended) {
      const ct = videoEl.currentTime;
      const dur = videoEl.duration || video.duration || 0;
      const vol = videoEl.volume;
      const playing = !videoEl.paused;
      // Watch-Video sofort stoppen (MiniPlayer öffnet eigenen Stream)
      videoEl.pause();
      activateMiniPlayer({
        videoId: video.id,
        title: video.title || video.id,
        channelName: video.channel_name || '',
        currentTime: ct,
        duration: dur,
        volume: vol,
        isPlaying: playing,
        audioOnly: video?.audio_only || false,
        thumbnailUrl: api.thumbnailUrl(video.id),
      });
    }
    saveCurrentPosition();
    stopPositionSaving();
    actSocket?.close();
    actSocket = null;
  }

  // Download-Abschluss für dieses Video erkennen → Seite neu laden.
  // Gilt für die Vorschau (Video wird erstmals geladen) UND für erneutes
  // Laden eines vorhandenen Videos: ohne Neuladen spielt der Player weiter
  // die alte Datei und zeigt die alte Qualität.
  function watchForDownload() {
    actSocket?.close();
    actSocket = createActivitySocket((msg) => {
      if (msg?.type !== 'job_update' || !msg.job) return;
      const j = msg.job;
      if (j.type !== 'download' || j.status !== 'done') return;
      const vid = j.metadata?.video_id || j.video_id || '';
      if (vid !== $route.id) return;
      toast.success(previewMode ? 'Download abgeschlossen - Seite wird aktualisiert' : 'Video wurde ersetzt');
      setTimeout(() => {
        saveCurrentPosition();
        mediaKey = Date.now();
        thumbKey = Date.now();
        loadVideo();
      }, 1000);
    });
  }

  // Delegated click handler für Beschreibungs-Links
  let videoLinkDialogRef;

  function handleDescClick(e) {
    const action = parseDescClick(e);
    if (!action) return;
    if (action.type === 'open_video') {
      navigate(`/watch/${action.value}`);
    } else if (action.type === 'youtube' && videoLinkDialogRef) {
      videoLinkDialogRef.lookup(action.value);
    } else if (action.type === 'tag') {
      filterByTag(action.value);
    } else if (action.type === 'timestamp' && videoEl) {
      videoEl.currentTime = action.value;
    }
  }

  let _lastLoadedId = null;

  $effect(() => {
    // Bei Video-Wechsel: erst alte Position speichern, dann neu laden
    const id = $route.id;
    return () => { saveCurrentPosition(); stopPositionSaving(); };
  });
  $effect(() => {
    const id = $route.id;
    if (id && id !== _lastLoadedId) {
      _lastLoadedId = id;
      lyricsManualClose = false;
      loadVideo();
    }
  });
  $effect(() => { return () => cleanup(); });
  $effect(() => {
    const h = () => saveCurrentPosition();
    window.addEventListener('beforeunload', h);
    document.addEventListener('visibilitychange', () => { if (document.hidden) saveCurrentPosition(); });
    return () => window.removeEventListener('beforeunload', h);
  });

  // Sidebar: auto-scroll zum aktuellen Video
  $effect(() => {
    const idx = $playlistQueue.currentIndex;
    if (plListEl && $playlistQueue.active) {
      const el = plListEl.children[idx];
      if (el) scrollWithin(plListEl, el, 'nearest');   // nur die Playlist-Leiste rollt
    }
  });
</script>

{#if video}
<div class="watch-page">
  <div class="watch-main">

  <!-- Player-Bereich: Thumbnail (Preview) oder Video (Normal) -->
  <div class="player-section">
    {#if previewMode}
      <div class="player-wrap">
        {#if video.thumbnail_path || video.id}
          <img class="preview-thumb" src={video.thumbnail_path ? api.thumbnailUrl(video.id) : api.rssThumbUrl(video.id)} alt=""
               onerror={(e) => e.target.style.display='none'} />
        {:else}
          <div class="preview-placeholder"><i class="fa-solid fa-film"></i></div>
        {/if}
        <div class="preview-overlay">
          <button class="preview-dl-btn" onclick={() => startPreviewDownload({ priority: 10 })} disabled={downloadingPreview}>
            {#if downloadingPreview}
              <i class="fa-solid fa-spinner fa-spin"></i>
            {:else}
              <i class="fa-solid fa-download"></i>
            {/if}
          </button>
          <div class="preview-actions-bar">
            <button class="preview-bar-btn" onclick={openPreviewStreamDialog} disabled={downloadingPreview}>
              <i class="fa-solid fa-sliders"></i> Stream wählen
            </button>
            <button class="preview-bar-btn" onclick={() => startPreviewDownload({ priority: 0 })} disabled={downloadingPreview}>
              <i class="fa-solid fa-list"></i> In die Warteschlange
            </button>
          </div>
        </div>
      </div>
    {:else}
      <div class="player-wrap">
        {#if source.blocked}
          <CompatibleNotice {source} duration={video.duration} />
        {:else}
        <!-- svelte-ignore a11y_media_has_caption -->
        <video
          bind:this={videoEl}
          class="video-player"
          class:inverted={invertColors}
          src={source.url && mediaKey ? `${source.url}?v=${mediaKey}` : source.url}
          onerror={() => source.rejected(videoEl)}
          poster={`${api.thumbnailUrl(video.id)}?v=${thumbKey}`}
          controls
          preload="metadata"
          onloadedmetadata={onVideoLoaded}
          onplay={onPlay}
          onpause={onPause}
          onended={onEnded}
          ontimeupdate={onTimeUpdate}
          crossorigin="anonymous"
        ></video>
        {/if}
        <div class="player-tools">
          <a
            class="ptool-btn"
            href={api.videoDownloadUrl(video.id)}
            download
            title="Video herunterladen (ohne Werbestellen)"
            aria-label="Video herunterladen"
          >
            <i class="fa-solid fa-film"></i>
            <i class="fa-solid fa-download ptool-dl"></i>
          </a>
          <a
            class="ptool-btn"
            href={api.audioDownloadUrl(video.id, 'mp3')}
            download
            title="Nur Audio herunterladen (MP3 ohne Werbestellen, wird erst erzeugt - kann kurz dauern)"
            aria-label="Audio herunterladen"
            onclick={() => toast.info('Audio wird extrahiert – Download startet gleich…')}
          >
            <i class="fa-solid fa-music"></i>
            <i class="fa-solid fa-download ptool-dl"></i>
          </a>
          <button
            class="ptool-btn"
            class:active={invertColors}
            onclick={toggleInvert}
            title={invertColors ? 'Farben normal' : 'Farben invertieren (helle Folien abdunkeln)'}
            aria-label="Farben invertieren"
          >
            <i class="fa-solid fa-circle-half-stroke"></i>
          </button>
        </div>
      </div>
    {/if}
  </div>

  <PlayerHint bind:this={hintRef} />
  {#if showShortcuts}
    <div bind:this={shortcutsEl}>
      <ShortcutsCard pageKeys={videoEl ? keys : keys.filter((k) => k.always)} pageTitle="Wiedergabe" onclose={() => showShortcuts = false} />
    </div>
  {/if}

  <!-- Video-Details: immer gleiche Struktur -->
  <div class="video-details">
    <h1 class="video-title">{video.title || video.id}</h1>

    {#if !previewMode}
      <AudioTrackSwitch videoId={video.id} {videoEl} originalLanguage={video.language} {mediaKey} />
    {/if}

    <div class="video-meta-row">
      <div class="meta-left">
        <button class="channel" onclick={() => { if (video.channel_id) { navigate(`/channel/${video.channel_id}`); } }}>
          {video.channel_name || 'Unbekannt'}
        </button>
        {#if video.view_count}
          <span class="dot">·</span>
          <span>{formatViews(video.view_count)} Aufrufe</span>
        {/if}
        {#if video.published || video.upload_date}
          <span class="dot">·</span>
          <span>{formatDate(video.published || video.upload_date)}</span>
        {/if}
        {#if video.duration}
          <span class="dot">·</span>
          <span>{formatDuration(video.duration)}</span>
        {/if}
        {#if !previewMode && video.play_count > 0}
          <span class="dot">·</span>
          <span class="play-count">{video.play_count}× abgespielt</span>
        {/if}
      </div>
      <div class="meta-right">
        {#if previewMode}
          <a class="yt-link" href="https://www.youtube.com/watch?v={video.id}" target="_blank" rel="noopener">
            <i class="fa-solid fa-arrow-up-right-from-square"></i> YouTube
          </a>
        {:else}
          <button class="action-btn" class:active={isFav} onclick={toggleFavorite} title="Favorit">
            <i class={isFav ? 'fa-solid fa-heart' : 'fa-regular fa-heart'} style={isFav ? 'color:var(--status-error)' : ''}></i>
          </button>
          <QuickPlaylistBtn videoId={video.id} title={video.title} channelName={video.channel_name} channelId={video.channel_id} size="md" />
          <button class="action-btn" onclick={() => addToPlaylistVideoId = video.id} title="Zur Playlist hinzufügen">
            <i class="fa-solid fa-list-ul"></i>
          </button>
          <button class="action-btn" onclick={archiveFromWatch} title={video?.is_archived ? 'Dearchivieren' : 'Archivieren'}>
            <i class="fa-solid {video?.is_archived ? 'fa-box-open' : 'fa-box-archive'}"></i>
          </button>
          <button class="action-btn"
            class:suggest-exclude={video?.suggest_override === 'exclude'}
            class:suggest-include={video?.suggest_override === 'include'}
            onclick={toggleSuggest}
            title={video?.suggest_override === 'exclude' ? 'Aus Vorschlägen ausgeschlossen' : video?.suggest_override === 'include' ? 'Explizit eingeschlossen' : 'Standard (Kanal-Einstellung)'}>
            <i class="fa-solid fa-dice"></i>
          </button>
          <button class="action-btn" class:musik={!!video?.is_music} onclick={toggleMusic}
                  title={video?.is_music ? 'Gilt als Musik - klicken: keine Musik' : 'Als Musik festlegen'}
                  aria-pressed={!!video?.is_music}>
            <i class="fa-solid fa-music"></i>
          </button>
          <button class="action-btn" class:active={activeSidePanel === 'lyrics'} onclick={() => toggleSidebar('lyrics')} title="Liedtext">
            <i class="fa-solid fa-align-left"></i>
          </button>
          <button class="action-btn" class:active={activeSidePanel === 'subtitles'} onclick={() => toggleSidebar('subtitles')} title="Untertitel">
            <i class="fa-solid fa-closed-captioning"></i>
            {#if subtitles.length > 0}<span class="btn-badge">{subtitles.length}</span>{/if}
          </button>
          <button class="action-btn" class:active={activeSidePanel === 'notes'} onclick={() => toggleSidebar('notes')} title="Notizen">
            <i class="fa-solid fa-note-sticky"></i>
            {#if video?.notes}<span class="btn-badge"><i class="fa-solid fa-pen" style="font-size:0.4rem"></i></span>{/if}
          </button>
          {#if dubbingEnabled($settings)}
            <button class="action-btn" onclick={() => dubRef.open(video)}
                    title="Nachvertonen: Stimme und Sprache wählen, Tonspur wird später umschaltbar">
              <i class="fa-solid fa-language"></i>
            </button>
          {/if}
          <DeviceButton framed />
          <button class="action-btn danger" onclick={deleteVideo} title="Löschen">
            <i class="fa-regular fa-trash-can"></i>
          </button>
        {/if}
      </div>
    </div>

    <!-- Playlist Strip + Video Skip -->
    {#if !previewMode}
      {@const before = $playlistQueue.active ? prevItem($playlistQueue) : neighbors.prev}
      {@const after = $playlistQueue.active ? nextItem($playlistQueue) : neighbors.next}
      <div class="nav-strip-area">
      <div class="nav-strip" class:double={origin && videoPlaylists.length > 0}>
        <!-- Skip Prev -->
        <button class="skip-btn" onclick={skipPrev} disabled={!before}>
          <i class="fa-solid fa-backward-step"></i>
          {#if before}
            <span class="skip-label">{before.title || before.channel_name || '?'}</span>
          {/if}
        </button>

        <!-- Herkunft der Reihe, daneben die Playlists mit diesem Video -->
        {#if origin}
          <div class="strip-main library" class:beside={videoPlaylists.length > 0} title={origin.hint}>
            <i class="fa-solid {origin.icon} strip-icon"></i>
            <span class="strip-label">{origin.label}</span>
          </div>
        {/if}
        {#if videoPlaylists.length > 0}
          {@const pl = videoPlaylists[plStripIdx]}
          {@const isActive = $playlistQueue.active && $playlistQueue.playlistId === pl?.id}
          <div class="strip-main" class:active={isActive}>
            {#if videoPlaylists.length > 1}
              <button class="strip-pager" onclick={() => plStripIdx = (plStripIdx - 1 + videoPlaylists.length) % videoPlaylists.length}>
                <i class="fa-solid fa-chevron-left"></i>
              </button>
              <span class="strip-pager-num">{plStripIdx + 1}/{videoPlaylists.length}</span>
              <button class="strip-pager" onclick={() => plStripIdx = (plStripIdx + 1) % videoPlaylists.length}>
                <i class="fa-solid fa-chevron-right"></i>
              </button>
            {/if}
            <i class="fa-solid fa-list-ul strip-icon"></i>
            <button class="strip-name" onclick={() => startPlaylistFromStrip(pl)}>{pl.name}</button>
            <span class="strip-count">{pl.videos?.length || 0}</span>
            <span class="strip-pos">#{(pl.currentIdx ?? 0) + 1}</span>
            {#if isActive}
              <i class="fa-solid fa-volume-high strip-playing"></i>
            {:else}
              <button class="strip-play" onclick={() => startPlaylistFromStrip(pl)} title="Playlist ab hier starten">
                <i class="fa-solid fa-play"></i>
              </button>
            {/if}
          </div>
        {/if}

        <!-- Skip Next -->
        <button class="skip-btn" onclick={skipNext} disabled={!after}>
          {#if after}
            <span class="skip-label">{after.title || after.channel_name || '?'}</span>
          {/if}
          <i class="fa-solid fa-forward-step"></i>
        </button>
      </div>
      </div>
    {/if}
    {#if likesData && likesData.likes + likesData.dislikes > 0}
      <LikeBar likes={likesData.likes} dislikes={likesData.dislikes} mode="bar" />
    {:else if video.like_count && video.dislike_count != null}
      <LikeBar likes={video.like_count} dislikes={video.dislike_count} mode="bar" />
    {/if}

    {#if previewMode}
      <!-- Beschreibung (Preview): einklappbar -->
      {#if video.description}
        <button class="desc-toggle" onclick={() => showFullDesc = !showFullDesc}>
          {#if showFullDesc}<i class="fa-solid fa-chevron-up"></i> Beschreibung ausblenden{:else}<i class="fa-solid fa-chevron-down"></i> Beschreibung{/if}
        </button>
        {#if showFullDesc}
          <div class="description" onclick={handleDescClick} role="presentation">{@html formatDescription(video.description, videoLinks)}</div>
        {/if}
      {/if}
    {:else}
    <div class="tabs">
      {#each [['info','<i class="fa-solid fa-circle-info"></i> Info'],['chapters','<i class="fa-solid fa-bookmark"></i> Kapitel'],['ads','<i class="fa-solid fa-forward"></i> Werbung'],['subtitles','<i class="fa-solid fa-closed-captioning"></i> Untertitel'],['meta','<i class="fa-solid fa-microchip"></i> Meta'],['edit','<i class="fa-solid fa-pen"></i> Bearbeiten']] as [id, label]}
        <button class="tab" class:active={activeTab === id} onclick={() => selectTab(id)}>
          {@html label}
          {#if id === 'chapters' && chapters.length > 0}
            <span class="tab-badge">{chapters.length}</span>
          {/if}
          {#if id === 'ads' && adMarkers.length > 0}
            <span class="tab-badge ad-badge">{adMarkers.length}{#if adMarkers.some(m => m.source === 'sponsorblock')} <i class="fa-solid fa-shield-halved" style="font-size:0.55rem"></i>{/if}</span>
          {/if}
          {#if id === 'subtitles' && subtitles.length > 0}
            <span class="tab-badge">{subtitles.length}</span>
          {/if}
        </button>
      {/each}
    </div>

    <!-- Tab: Info -->
    {#if activeTab === 'info'}
      <div class="info-cards">
        <div class="info-card"><span class="info-label">Dauer</span><span class="info-value">{formatDuration(video.duration)}</span></div>
        <div class="info-card"><span class="info-label">Dateigröße</span><span class="info-value">{formatSize(video.file_size)}</span></div>
        <div class="info-card"><span class="info-label">Wiedergaben</span><span class="info-value">{video.play_count}</span></div>
        <div class="info-card">
          <span class="info-label">Bewertung</span>
          <span class="info-value rating-stars">
            {#each [1,2,3,4,5] as r}
              <button class="star-btn" class:filled={r <= (video.rating || 0)} title="{r} Sterne" onclick={() => setRating(r)}>
                <i class={r <= (video.rating || 0) ? 'fa-solid fa-star' : 'fa-regular fa-star'}></i>
              </button>
            {/each}
          </span>
        </div>
      </div>

      {#if video.tags?.length > 0}
        <div class="tags">
          {#each video.tags.slice(0, 15) as tag}
            <button class="tag" onclick={() => filterByTag(tag)}>{tag}</button>
          {/each}
        </div>
      {/if}

      {#if video.notes}
        <div class="notes-box">
          <span class="notes-label"><i class="fa-solid fa-pen-nib"></i> Notizen</span>
          <div class="md-content">{@html renderMarkdown(video.notes)}</div>
        </div>
      {/if}

      {#if video.description}
        <div class="description" onclick={handleDescClick} role="presentation">
          <div class="desc-body">{@html formatDescription(showFullDesc ? video.description : truncate(video.description, 300), videoLinks)}</div>
          {#if video.description.length > 300}
            <button class="btn-link" onclick={() => showFullDesc = !showFullDesc}>
              {showFullDesc ? 'Weniger' : 'Mehr anzeigen'}
            </button>
          {/if}
        </div>
      {/if}

    <!-- Tab: Chapters -->
    {:else if activeTab === 'chapters'}
      <ChapterPanel
        videoId={video.id}
        bind:chapters
        getCurrentTime={getCurrentPlayerTime}
        onSeek={seekToChapter}
      />

    <!-- Tab: Ad-Markers (Werbung) -->
    {:else if activeTab === 'ads'}
      <AdMarkerPanel
        videoId={video.id}
        bind:adMarkers
        bind:skipRanges
        bind:checkedAt={adCheckedAt}
      />

    <!-- Tab: Subtitles -->
    {:else if activeTab === 'subtitles'}
      <SubtitlePanel videoId={video.id} bind:subtitles videoEl={videoEl} />

    {:else if activeTab === 'meta'}
      <MetaPanel {video} />

    {:else if activeTab === 'edit'}
      <EditPanel {video} onVideoUpdate={() => { thumbKey = Date.now(); loadVideo(); }} getCurrentTime={getCurrentPlayerTime} />
    {/if}
  {/if}
  </div>
  </div><!-- /watch-main -->

  <!-- Seiten-Panel: Lyrics / Untertitel / Notizen (EIN Rahmen, einklappbar) -->
  {#if activeSidePanel && !previewMode}
    {#if sidePanelCollapsed}
      <!-- Eingeklappt: schmale Leiste mit Panel-Symbolen -->
      <aside class="side-rail">
        <button class="rail-btn" onclick={() => setSidePanelCollapsed(false)} title="Panel ausklappen">
          <i class="fa-solid fa-angles-left"></i>
        </button>
        {#each Object.entries(SIDE_PANELS) as [key, def]}
          <button class="rail-btn" class:active={activeSidePanel === key}
                  onclick={() => { activeSidePanel = key; setSidePanelCollapsed(false); }}
                  title={def.label}>
            <i class={def.icon}></i>
          </button>
        {/each}
      </aside>
    {:else}
      <aside class="side-panel">
        <div class="side-panel-header">
          <span><i class={SIDE_PANELS[activeSidePanel].icon}></i> {SIDE_PANELS[activeSidePanel].label}</span>
          <div class="side-panel-actions">
            {#if activeSidePanel === 'lyrics'}
              <button class="sidebar-btn" class:active={lyricsLocked} onclick={() => { lyricsLocked = !lyricsLocked; syncUrlState(); }} title={lyricsLocked ? 'Lyrics lösen (schließt bei Nicht-Musik)' : 'Lyrics fixieren (bleibt offen bei Videowechsel)'}>
                <i class="fa-solid {lyricsLocked ? 'fa-lock' : 'fa-lock-open'}"></i>
              </button>
            {/if}
            <button class="sidebar-btn" onclick={() => setSidePanelCollapsed(true)} title="Einklappen">
              <i class="fa-solid fa-angles-right"></i>
            </button>
            <button class="sidebar-btn" onclick={() => toggleSidebar(activeSidePanel)} title="Schließen"><i class="fa-solid fa-xmark"></i></button>
          </div>
        </div>
        <div class="side-panel-content">
          {#if activeSidePanel === 'lyrics'}
            <LyricsPanel
              videoId={video.id}
              videoTitle={video.title}
              getCurrentTime={getCurrentPlayerTime}
              {videoEl}
              autoSearch={lyricsLocked}
            />
          {:else if activeSidePanel === 'subtitles'}
            <SubtitleLiveSidebar videoId={video.id} {videoEl} {skipRanges} bind:subtitles />
          {:else if activeSidePanel === 'notes'}
            <NotesSidebar videoId={video.id} initialNotes={video.notes || ''} onNotesChange={(n) => { video.notes = n; }} />
          {/if}
        </div>
      </aside>
    {/if}
  {/if}

  <!-- Playlist Sidebar (ganz rechts, einklappbar) -->
  {#if $playlistQueue.active && plCollapsed}
    <aside class="side-rail">
      <button class="rail-btn active" onclick={() => setPlCollapsed(false)} title="Playlist ausklappen ({$playlistQueue.currentIndex + 1}/{$playlistQueue.videos.length})">
        <i class="fa-solid fa-list-ul"></i>
      </button>
      <span class="rail-pos">{$playlistQueue.currentIndex + 1}/{$playlistQueue.videos.length}</span>
      <button class="rail-btn" onclick={playPrevInQueue} disabled={!prevItem($playlistQueue)} title="Vorheriges">
        <i class="fa-solid fa-backward-step"></i>
      </button>
      <button class="rail-btn" onclick={playNextInQueue} disabled={!nextItem($playlistQueue)} title="Nächstes">
        <i class="fa-solid fa-forward-step"></i>
      </button>
    </aside>
  {/if}
  {#if $playlistQueue.active && !plCollapsed}
  <aside class="playlist-sidebar">
    <div class="pl-header">
      <div class="pl-header-top">
        <span class="pl-name"><i class="fa-solid fa-list-ul"></i> {$playlistQueue.playlistName}</span>
        <div class="pl-header-btns">
          <button class="pl-close" onclick={() => setPlCollapsed(true)} title="Einklappen"><i class="fa-solid fa-angles-right"></i></button>
          <button class="pl-close" onclick={() => { stopQueue(); syncUrlState(); }} title="Queue beenden"><i class="fa-solid fa-xmark"></i></button>
        </div>
      </div>
      <div class="pl-info">
        <span class="pl-pos">{$playlistQueue.currentIndex + 1} / {$playlistQueue.videos.length}</span>
        <span class="pl-sep">·</span>
        <span>{formatDuration($playlistQueue.videos.reduce((s, v) => s + (v.duration || 0), 0))} gesamt</span>
      </div>
      <div class="pl-controls">
        <button class="pl-ctrl-btn" onclick={playPrevInQueue} disabled={!prevItem($playlistQueue)} title="Vorheriges">
          <i class="fa-solid fa-backward-step"></i>
        </button>
        <button class="pl-ctrl-btn" onclick={playNextInQueue} disabled={!nextItem($playlistQueue)} title="Nächstes">
          <i class="fa-solid fa-forward-step"></i>
        </button>
      </div>
    </div>
    <div class="pl-list" bind:this={plListEl}>
      {#each $playlistQueue.videos as plv, idx}
        <button
          class="pl-item"
          class:playing={idx === $playlistQueue.currentIndex}
          class:played={idx < $playlistQueue.currentIndex}
          onclick={() => playFromSidebar(idx)}
        >
          <span class="pl-index">
            {#if idx === $playlistQueue.currentIndex}
              <i class="fa-solid fa-volume-high"></i>
            {:else}
              {idx + 1}
            {/if}
          </span>
          <div class="pl-thumb">
            <img src={api.thumbnailUrl(plv.id)} alt="" loading="lazy" onerror={(e) => e.target.style.display='none'} />
            {#if plv.duration}<span class="pl-dur">{formatDuration(plv.duration)}</span>{/if}
          </div>
          <div class="pl-text">
            <span class="pl-text-title">{plv.title}</span>
            <span class="pl-text-channel">{plv.channel_name || ''}</span>
          </div>
        </button>
      {/each}
    </div>
    <div class="pl-footer">
      <span>{$playlistQueue.videos.length} Videos</span>
    </div>
  </aside>
  {/if}

</div>
{/if}

<!-- Stream-Dialog (Preview) -->
{#if video && streamDialog}
  <div class="dialog-backdrop" onclick={() => streamDialog = null} role="presentation">
    <div class="dialog" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.key === 'Escape' && (streamDialog = null)} role="dialog" tabindex="-1">
      <div class="dialog-header">
        <h2>Download-Optionen</h2>
        <button class="dialog-close" title="Schließen" onclick={() => streamDialog = null}><i class="fa-solid fa-xmark"></i></button>
      </div>

      {#if streamDialog.loading}
        <div class="dialog-loading"><i class="fa-solid fa-spinner fa-spin"></i> Streams werden geladen…</div>
      {:else if streamDialog.videoStreams.length === 0 && streamDialog.audioStreams.length === 0}
        <!-- Keine Streams abrufbar – Grund klar anzeigen statt leerer Listen + toter Buttons -->
        <div class="dialog-unavailable">
          <i class="fa-solid fa-circle-exclamation"></i>
          <div>
            <strong>{streamUnavailableLabel(streamDialog.unavailableReason)}</strong>
            <p>Dieses Video kann nicht heruntergeladen werden.</p>
          </div>
        </div>
        <div class="dialog-buttons">
          <button class="btn-cancel" onclick={() => streamDialog = null}>Schließen</button>
        </div>
      {:else}
        {#if streamDialog.alreadyDownloaded}
          <div class="dialog-warn"><i class="fa-solid fa-triangle-exclamation"></i> Bereits heruntergeladen.</div>
        {/if}

        <div class="stream-section">
          <h3><i class="fa-solid fa-video"></i> Video-Streams</h3>
          <div class="stream-list">
            {#each streamDialog.videoStreams as s}
              <label class="stream-option" class:selected={streamDialog.selectedVideoItag === s.itag}>
                <input type="radio" name="video-stream" value={s.itag}
                  checked={streamDialog.selectedVideoItag === s.itag}
                  onchange={() => {
                    streamDialog.selectedVideoItag = s.itag;
                    // Progressive Stream hat Audio dabei → Audio-Auswahl zurücksetzen
                    if (s.is_progressive) {
                      streamDialog.selectedAudioItag = null;
                    }
                  }} />
                <span class="stream-quality">{s.quality}</span>
                <span class="stream-codec">{s.codec}</span>
                <span class="stream-size">{formatStreamSize(s.file_size)}</span>
                {#if s.fps && s.fps > 30}
                  <span class="stream-fps">{s.fps}fps</span>
                {/if}
                {#if s.is_progressive}
                  <span class="stream-tag prog">V+A</span>
                {:else}
                  <span class="stream-tag adaptive">Video only</span>
                {/if}
              </label>
            {/each}
          </div>
        </div>

        {@const selVideo = streamDialog.videoStreams.find(s => s.itag === streamDialog.selectedVideoItag)}
        {@const isProgressive = selVideo?.is_progressive}

        <div class="stream-section" class:section-disabled={isProgressive}>
          <h3>
            <i class="fa-solid fa-music"></i> Audio-Streams
            {#if isProgressive}
              <span class="section-hint">– nicht nötig (Video enthält Audio)</span>
            {/if}
          </h3>
          <div class="stream-list">
            {#each streamDialog.audioStreams as s}
              <label class="stream-option" class:selected={streamDialog.selectedAudioItag === s.itag}
                     class:option-disabled={isProgressive}>
                <input type="radio" name="audio-stream" value={s.itag}
                  checked={streamDialog.selectedAudioItag === s.itag}
                  disabled={isProgressive}
                  onchange={() => streamDialog.selectedAudioItag = s.itag} />
                <span class="stream-quality">{s.quality}</span>
                <span class="stream-codec">{s.codec}</span>
                <span class="stream-size">{formatStreamSize(s.file_size)}</span>
              </label>
            {/each}
          </div>
        </div>

        <div class="dialog-options">
          {#if !isProgressive}
            <label class="option-check">
              <input type="checkbox" bind:checked={streamDialog.mergeAudio} />
              Audio einmischen (bei Video-only Streams)
            </label>
          {/if}
          {#if streamDialog.selectedVideoItag && !streamDialog.selectedAudioItag && !isProgressive}
            {#if selVideo && !selVideo.is_progressive}
              <p class="stream-hint"><i class="fa-solid fa-circle-info"></i> Video-only gewählt – wähle auch einen Audio-Stream oder aktiviere "Audio einmischen".</p>
            {/if}
          {/if}
          {#if isProgressive}
            <p class="stream-hint stream-hint-ok"><i class="fa-solid fa-circle-check"></i> Progressiver Stream gewählt – Audio ist bereits enthalten.</p>
          {/if}
        </div>

        {#if streamDialog.captions.length > 0}
          <div class="stream-section small">
            <h3><i class="fa-solid fa-closed-captioning"></i> Untertitel</h3>
            <span class="caption-list">{streamDialog.captions.map(c => c.name || c.code).join(', ')}</span>
          </div>
        {/if}

        <div class="dialog-actions">
          <!-- Auswahlzusammenfassung -->
          {#if streamDialog.selectedVideoItag}
            {@const sv = streamDialog.videoStreams.find(s => s.itag === streamDialog.selectedVideoItag)}
            {@const sa = streamDialog.audioStreams.find(s => s.itag === streamDialog.selectedAudioItag)}
            <div class="dl-summary">
              <span class="dl-sum-item">🎬 {sv?.quality} {sv?.codec}</span>
              {#if sv?.is_progressive}
                <span class="dl-sum-item dl-sum-ok">✓ Audio enthalten</span>
              {:else if sa}
                <span class="dl-sum-item">🎵 {sa.quality} {sa.codec}</span>
              {:else if streamDialog.mergeAudio}
                <span class="dl-sum-item">🎵 Auto (bestes Audio)</span>
              {:else}
                <span class="dl-sum-item dl-sum-warn">⚠ Kein Audio gewählt</span>
              {/if}
            </div>
          {/if}
          <div class="dl-buttons">
            <button class="btn-ghost" onclick={() => streamDialog = null}>Abbrechen</button>
            <button class="btn-queue-dl" onclick={() => startPreviewDownload({
              itag: streamDialog.selectedVideoItag, audioItag: streamDialog.selectedAudioItag,
              mergeAudio: streamDialog.mergeAudio, priority: 0
            })} disabled={!streamDialog.selectedVideoItag}><i class="fa-solid fa-list"></i> In die Warteschlange</button>
            <button class="btn-primary-dl" onclick={() => startPreviewDownload({
              itag: streamDialog.selectedVideoItag, audioItag: streamDialog.selectedAudioItag,
              mergeAudio: streamDialog.mergeAudio, priority: 10
            })} disabled={!streamDialog.selectedVideoItag}><i class="fa-solid fa-bolt"></i> Sofort laden</button>
          </div>
        </div>
      {/if}
    </div>
  </div>
{/if}

<!-- Video-Link-Lookup Dialog -->
<VideoLinkDialog bind:this={videoLinkDialogRef} bind:dialog={videoLinkDialog} parentVideoId={video?.id || ''} onLinked={onLinkedUpdate} onVideoOpen={loadVideo} />
<AddToPlaylistDialog bind:videoId={addToPlaylistVideoId} />

<ConfirmDialog bind:this={confirmRef} />

<DubDialog bind:this={dubRef} />

<style>
  /* ─── Layout: flexibler Flow statt fixer Sidebars + Padding-Ausgleich ───
     Sidebars sind normale Flex-Kinder: nichts überlappt, jede Breite passt
     sich an, kein hartcodiertes padding-right mehr. */
  .watch-page { padding: 12px 24px 24px; display: flex; gap: 18px; align-items: flex-start; }
  .watch-main { flex: 1; min-width: 0; }

  /* ─── Seiten-Panel + Playlist (in-flow, sticky, einklappbar) ─── */
  .side-panel, .playlist-sidebar, .side-rail {
    position: sticky; top: 12px;
    height: calc(100vh - 56px - var(--activity-panel-height, 34px) - var(--tv-spielerleiste, 0px) - 24px);
    background: var(--bg-secondary);
    border: 1px solid var(--border-primary); border-radius: 12px;
    display: flex; flex-direction: column;
    overflow: hidden; flex-shrink: 0;
  }
  .side-panel { width: clamp(300px, 26vw, 440px); }
  .playlist-sidebar { width: clamp(260px, 22vw, 350px); }

  /* Eingeklappte Leiste */
  .side-rail { width: 44px; align-items: center; padding: 8px 0; gap: 6px; }
  .rail-btn {
    width: 32px; height: 32px; border-radius: 8px; border: none;
    background: none; color: var(--text-tertiary); cursor: pointer;
    display: flex; align-items: center; justify-content: center; font-size: 0.85rem;
  }
  .rail-btn:hover:not(:disabled) { background: var(--bg-tertiary); color: var(--text-primary); }
  .rail-btn.active { color: var(--accent-primary); background: var(--accent-muted, var(--bg-tertiary)); }
  .rail-btn:disabled { opacity: 0.3; cursor: default; }
  .rail-pos { font-size: 0.62rem; color: var(--text-tertiary); font-weight: 600; }

  /* Seiten-Panel internals */
  .side-panel-header {
    display: flex; align-items: center; justify-content: space-between;
    padding: 10px 14px; border-bottom: 1px solid var(--border-primary);
    font-size: 0.85rem; font-weight: 600; color: var(--text-primary);
    flex-shrink: 0;
  }
  .side-panel-header i { margin-right: 6px; }
  .side-panel-actions { display: flex; gap: 4px; }
  .sidebar-btn {
    background: none; border: none; color: var(--text-tertiary); cursor: pointer;
    font-size: 0.82rem; padding: 4px 6px; border-radius: 4px;
  }
  .sidebar-btn:hover { color: var(--text-primary); background: var(--bg-tertiary); }
  .sidebar-btn.active { color: var(--accent-primary); }
  .side-panel-content { flex: 1; overflow: hidden; padding: 8px; display: flex; flex-direction: column; }

  .pl-header {
    padding: 12px 14px 10px;
    border-bottom: 1px solid var(--border-primary);
    flex-shrink: 0;
  }
  .pl-header-top { display: flex; align-items: center; justify-content: space-between; }
  .pl-header-btns { display: flex; gap: 2px; }
  .pl-name { font-size: 0.88rem; font-weight: 700; color: var(--text-primary); display: flex; align-items: center; gap: 8px; }
  .pl-close {
    width: 28px; height: 28px; border-radius: 6px; border: none;
    background: transparent; color: var(--text-tertiary); cursor: pointer;
    display: flex; align-items: center; justify-content: center; font-size: 0.8rem;
  }
  .pl-close:hover { background: var(--bg-hover, var(--bg-tertiary)); color: var(--text-primary); }
  .pl-info {
    display: flex; gap: 6px; align-items: center; margin-top: 6px;
    font-size: 0.72rem; color: var(--text-tertiary);
  }
  .pl-pos { color: var(--accent-primary); font-weight: 600; }
  .pl-sep { opacity: 0.4; }
  .pl-controls {
    display: flex; gap: 4px; margin-top: 8px;
  }
  .pl-ctrl-btn {
    padding: 5px 12px; border-radius: 6px; border: 1px solid var(--border-primary);
    background: var(--bg-primary); color: var(--text-secondary);
    font-size: 0.72rem; cursor: pointer; display: flex; align-items: center; gap: 4px;
  }
  .pl-ctrl-btn:hover:not(:disabled) { border-color: var(--accent-primary); color: var(--accent-primary); }
  .pl-ctrl-btn:disabled { opacity: 0.3; cursor: not-allowed; }

  .pl-list {
    flex: 1; overflow-y: auto; overflow-x: hidden;
    scrollbar-width: thin;
    scrollbar-color: var(--border-primary) transparent;
  }

  .pl-item {
    display: flex; align-items: center; gap: 8px;
    padding: 7px 10px 7px 6px;
    cursor: pointer; border: none; background: none;
    width: 100%; text-align: left;
    border-left: 3px solid transparent;
    color: var(--text-primary);
    transition: background 0.12s;
  }
  .pl-item:hover { background: var(--bg-tertiary); }
  .pl-item.playing {
    background: color-mix(in srgb, var(--accent-primary) 12%, transparent);
    border-left-color: var(--accent-primary);
  }
  .pl-item.played .pl-text-title { color: var(--text-tertiary); }

  .pl-index {
    width: 22px; flex-shrink: 0; text-align: center;
    font-size: 0.7rem; color: var(--text-tertiary); font-weight: 500;
  }
  .pl-item.playing .pl-index { color: var(--accent-primary); }

  .pl-thumb {
    width: 90px; height: 50px; flex-shrink: 0; border-radius: 5px;
    background: var(--bg-tertiary); position: relative; overflow: hidden;
  }
  .pl-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .pl-dur {
    position: absolute; bottom: 2px; right: 2px;
    background: rgba(0,0,0,0.8); color: #fff; font-size: 0.6rem;
    padding: 1px 4px; border-radius: 3px; font-weight: 500;
  }

  .pl-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
  .pl-text-title {
    font-size: 0.76rem; font-weight: 500; color: var(--text-primary);
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
    overflow: hidden; line-height: 1.3;
  }
  .pl-text-channel {
    font-size: 0.66rem; color: var(--text-tertiary);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }

  .pl-footer {
    padding: 8px 14px; border-top: 1px solid var(--border-primary);
    flex-shrink: 0; font-size: 0.72rem; color: var(--text-tertiary);
  }

  @media (max-width: 960px) {
    /* Schmal: Panels rutschen unter den Hauptbereich statt daneben */
    .watch-page { flex-wrap: wrap; }
    .side-panel, .playlist-sidebar {
      width: 100%; position: static; height: auto; max-height: 340px;
    }
    .side-rail { flex-direction: row; width: 100%; height: 44px; padding: 0 8px; position: static; }
  }

  .player-wrap {
    position: relative; background: #000; border-radius: 12px;
    overflow: hidden; aspect-ratio: 16/9; margin: 0 auto 20px;
    /* Flexibel: so breit wie möglich, aber nie höher als der Viewport
       (sonst ragt das Video auf breiten Monitoren unter den Rand). */
    width: min(100%, calc((100vh - 240px - var(--tv-spielerleiste, 0px)) * 16 / 9));
  }
  .video-player { width: 100%; height: 100%; display: block; }
  /* invert(1) dreht hell↔dunkel, hue-rotate(180) holt die Farbtöne
     zurück → weiße Folie wird dunkel, Farben bleiben halbwegs echt. */
  .video-player.inverted { filter: invert(1) hue-rotate(180deg); }

  /* Werkzeug-Leiste oben rechts: Video-DL, Audio-DL, Invertierer.
     Nur bei Hover sichtbar – auch wenn invert aktiv ist – damit nichts
     das laufende Bild dauerhaft überlagert. */
  .player-tools {
    position: absolute; top: 10px; right: 10px; z-index: 5;
    display: flex; gap: 6px;
    opacity: 0; transition: opacity 0.15s;
  }
  .player-wrap:hover .player-tools { opacity: 0.85; }
  .player-tools:hover { opacity: 1; }
  .ptool-btn {
    position: relative;
    width: 36px; height: 36px; border-radius: 8px;
    background: rgba(0,0,0,0.55); color: #fff;
    border: 1px solid rgba(255,255,255,0.18);
    cursor: pointer; display: flex; align-items: center; justify-content: center;
    font-size: 0.95rem; text-decoration: none;
    transition: background 0.15s;
  }
  .ptool-btn:hover { background: rgba(0,0,0,0.85); }
  .ptool-btn.active {
    background: var(--accent-primary);
    border-color: var(--accent-primary);
  }
  /* kleines Download-Pfeil-Overlay unten rechts am Icon */
  .ptool-dl {
    position: absolute; bottom: 2px; right: 2px;
    font-size: 0.5rem; color: #fff;
    background: rgba(0,0,0,0.6); border-radius: 50%;
    padding: 1px; line-height: 1;
  }

  /* Suggestion Overlay */
  /* Preview Mode */
  .preview-thumb { width: 100%; aspect-ratio: 16/9; object-fit: cover; display: block; border-radius: 12px; }
  .preview-placeholder { width: 100%; aspect-ratio: 16/9; background: var(--bg-tertiary); display: flex; align-items: center; justify-content: center; font-size: 4rem; border-radius: 12px; color: var(--text-tertiary); }
  .preview-overlay {
    position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 16px;
    background: rgba(0,0,0,0.5); border-radius: 12px;
  }
  .preview-dl-btn {
    width: 64px; height: 64px; border-radius: 50%;
    background: var(--accent-primary); color: var(--accent-text); border: none;
    display: flex; align-items: center; justify-content: center;
    font-size: 1.4rem; cursor: pointer;
    transition: transform 0.15s, background 0.15s;
    box-shadow: 0 4px 20px rgba(0,0,0,0.4);
  }
  .preview-dl-btn:hover:not(:disabled) { transform: scale(1.1); background: var(--accent-hover); }
  .preview-dl-btn:disabled { opacity: 0.6; }
  .preview-actions-bar {
    display: flex; gap: 8px;
  }
  .preview-bar-btn {
    display: flex; align-items: center; gap: 6px;
    padding: 8px 16px; background: rgba(0,0,0,0.6); color: #fff;
    border: 1px solid rgba(255,255,255,0.2); border-radius: 8px;
    font-size: 0.78rem; font-weight: 600; cursor: pointer;
    transition: all 0.15s; backdrop-filter: blur(4px);
  }
  .preview-bar-btn:hover:not(:disabled) { background: rgba(0,0,0,0.8); border-color: rgba(255,255,255,0.4); }
  .meta-right { display: flex; align-items: center; gap: 8px; }
  .desc-toggle {
    background: none; border: none; color: var(--accent-primary);
    font-size: 0.82rem; cursor: pointer; padding: 4px 0; margin-bottom: 4px;
    display: flex; align-items: center; gap: 6px;
  }
  .desc-toggle:hover { text-decoration: underline; }
  .yt-link { display: inline-flex; align-items: center; gap: 6px; padding: 7px 14px; background: var(--bg-secondary); border: 1px solid var(--border-primary); border-radius: 8px; color: var(--text-secondary); font-size: 0.82rem; text-decoration: none; }
  .yt-link:hover { border-color: var(--accent-primary); color: var(--accent-primary); }

  .video-title { font-size: 1.3rem; font-weight: 700; color: var(--text-primary); margin: 0 0 12px; line-height: 1.3; }

  .video-meta-row { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-bottom: 16px; }
  .meta-left { display: flex; align-items: center; gap: 6px; font-size: 0.88rem; color: var(--text-secondary); }
  .channel { font-weight: 600; color: var(--text-primary); cursor: pointer; background: none; border: none; padding: 0; font-size: inherit; }
  .channel:hover { color: var(--accent-primary); }
  .dot { color: var(--text-tertiary); }
  .play-count { color: var(--accent-primary); font-weight: 500; }
  .meta-right { display: flex; gap: 6px; }

  .action-btn {
    display: flex; align-items: center; justify-content: center;
    width: 40px; height: 40px; background: var(--bg-secondary);
    border: 1px solid var(--border-primary); border-radius: 10px;
    color: var(--text-secondary); cursor: pointer; transition: all 0.15s;
    position: relative;
  }
  .action-btn:hover { border-color: var(--accent-primary); color: var(--text-primary); }
  .action-btn.active { border-color: var(--status-error); }
  .action-btn.danger:hover { border-color: var(--status-error); color: var(--status-error); }
  .action-btn.musik { border-color: var(--tv-art-musik); color: var(--tv-art-musik); }
  .action-btn.suggest-exclude { text-decoration: line-through; opacity: 0.5; border-color: var(--status-warning); color: var(--status-warning); }
  .action-btn.suggest-include { border-color: var(--status-success); color: var(--status-success); }
  .btn-badge { position: absolute; top: -4px; right: -4px; font-size: 0.55rem; background: var(--accent-primary); color: var(--accent-text); padding: 0 4px; border-radius: 6px; line-height: 1.4; pointer-events: none; }

  /* Playlist Picker */
  /* ─── Nav Strip (Playlist + Skip) ─── */
  .nav-strip {
    display: flex; align-items: center; gap: 6px; margin: 8px 0 5px;
  }
  .skip-btn {
    display: flex; align-items: center; gap: 5px;
    padding: 4px 8px; min-height: 32px; border-radius: 6px; border: 1px solid var(--border-secondary);
    background: none; color: var(--text-secondary); cursor: pointer; font-size: 0.78rem;
    flex-shrink: 1; min-width: 0; max-width: 200px; overflow: hidden;
  }
  .skip-btn:hover:not(:disabled) { border-color: var(--accent-primary); color: var(--accent-primary); }
  .skip-btn:disabled { opacity: 0.25; cursor: default; }
  .skip-btn i { flex-shrink: 0; }
  .skip-label {
    font-size: 0.68rem; color: var(--text-tertiary); white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis;
  }
  .skip-btn:hover:not(:disabled) .skip-label { color: var(--accent-primary); }

  .strip-main {
    flex: 1; display: flex; align-items: center; gap: 8px;
    padding: 5px 10px; background: var(--bg-tertiary); border-radius: 7px;
    border: 1px solid var(--border-primary); font-size: 0.78rem; min-width: 0;
  }
  .strip-main.active { border-color: var(--accent-primary); background: rgba(0,188,212,0.06); }
  .strip-main.library { color: var(--text-tertiary); }
  .strip-main.beside { flex: 0 1 auto; }

  .strip-icon { color: var(--accent-primary); font-size: 0.68rem; flex-shrink: 0; }
  .strip-label {
    color: var(--text-tertiary); font-size: 0.75rem;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }

  .strip-pager {
    background: none; border: none; color: var(--text-tertiary); cursor: pointer;
    width: 20px; height: 20px; font-size: 0.58rem; border-radius: 4px;
    display: flex; align-items: center; justify-content: center;
  }
  .strip-pager:hover { color: var(--text-primary); background: var(--bg-secondary); }
  .strip-pager-num { font-size: 0.62rem; color: var(--text-tertiary); font-variant-numeric: tabular-nums; }

  .strip-name {
    font-weight: 500; color: var(--text-primary); white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis; cursor: pointer;
    background: none; border: none; font: inherit; padding: 0; text-align: left;
  }
  .strip-name:hover { color: var(--accent-primary); }

  .strip-count {
    font-size: 0.65rem; color: var(--text-tertiary); background: var(--bg-secondary);
    padding: 1px 5px; border-radius: 4px; flex-shrink: 0;
  }
  .strip-pos {
    font-size: 0.65rem; color: var(--accent-primary); font-weight: 600;
    font-variant-numeric: tabular-nums; flex-shrink: 0;
  }
  /* Schmale Spalte mit Herkunft und Playlist: beide in eine eigene Zeile unter Vor und Zurück */
  .nav-strip-area { container-type: inline-size; }
  @container (max-width: 680px) {
    .nav-strip.double { flex-wrap: wrap; }
    .nav-strip.double .skip-btn { flex: 1 1 40%; max-width: none; }
    .nav-strip.double .skip-btn:last-child { justify-content: flex-end; }
    .nav-strip.double .strip-main { order: 1; }
    .nav-strip.double .strip-main.beside { max-width: 45%; }
  }
  .strip-playing { color: var(--accent-primary); font-size: 0.65rem; flex-shrink: 0; }
  .strip-play {
    background: none; border: 1px solid var(--border-secondary); color: var(--text-tertiary);
    cursor: pointer; width: 24px; height: 24px; border-radius: 5px; font-size: 0.6rem;
    display: flex; align-items: center; justify-content: center; flex-shrink: 0; margin-left: auto;
  }
  .strip-play:hover { color: var(--accent-primary); border-color: var(--accent-primary); }

  /* Tabs */
  .tabs { display: flex; flex-wrap: wrap; gap: 2px; row-gap: 4px; margin-bottom: 16px; border-bottom: 1px solid var(--border-primary); padding-bottom: 0; }
  .tab {
    display: flex; align-items: center; gap: 4px;
    padding: 8px 14px; background: none; border: none; border-bottom: 2px solid transparent;
    color: var(--text-secondary); font-size: 0.82rem; cursor: pointer; transition: all 0.12s;
  }
  .tab:hover { color: var(--text-primary); }
  .tab.active { color: var(--accent-primary); border-bottom-color: var(--accent-primary); font-weight: 600; }
  .tab-badge { font-size: 0.65rem; background: var(--accent-muted); color: var(--accent-primary); padding: 0 5px; border-radius: 8px; }

  .info-cards { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; }
  .info-card { background: var(--bg-secondary); border: 1px solid var(--border-primary); border-radius: 8px; padding: 10px 16px; display: flex; flex-direction: column; gap: 2px; }
  .info-label { font-size: 0.72rem; color: var(--text-tertiary); text-transform: uppercase; letter-spacing: 0.04em; }
  .info-value { font-size: 0.95rem; font-weight: 600; color: var(--text-primary); }

  .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 16px; }
  .tag { padding: 3px 10px; background: var(--accent-muted); color: var(--accent-primary); border-radius: 12px; font-size: 0.76rem; font-weight: 500; cursor: pointer; border: 1px solid transparent; transition: all 0.15s; }
  .tag:hover { border-color: var(--accent-primary); background: var(--accent-primary); color: var(--accent-text); }

  .notes-box { background: var(--bg-secondary); border: 1px solid var(--border-primary); border-radius: 10px; padding: 12px 16px; margin-bottom: 16px; }
  .notes-label { font-size: 0.72rem; color: var(--text-tertiary); text-transform: uppercase; display: flex; align-items: center; gap: 4px; margin-bottom: 8px; }
  .md-content, .md-preview { font-size: 0.88rem; color: var(--text-secondary); line-height: 1.6; }
  :global(.md-content h1, .md-preview h1) { font-size: 1.2rem; margin: 0 0 8px; color: var(--text-primary); }
  :global(.md-content h2, .md-preview h2) { font-size: 1.05rem; margin: 0 0 6px; color: var(--text-primary); }
  :global(.md-content h3, .md-preview h3) { font-size: 0.95rem; margin: 0 0 4px; color: var(--text-primary); }
  :global(.md-content p, .md-preview p) { margin: 0 0 8px; }
  :global(.md-content ul, .md-preview ul, .md-content ol, .md-preview ol) { margin: 0 0 8px; padding-left: 20px; }
  :global(.md-content li, .md-preview li) { margin: 2px 0; }
  :global(.md-content a, .md-preview a) { color: var(--accent-primary); text-decoration: none; }
  :global(.md-content a:hover, .md-preview a:hover) { text-decoration: underline; }
  :global(.md-content code, .md-preview code) { background: var(--bg-tertiary); padding: 1px 5px; border-radius: 3px; font-size: 0.82rem; }
  :global(.md-content pre, .md-preview pre) { background: var(--bg-tertiary); padding: 10px; border-radius: 6px; overflow-x: auto; margin: 0 0 8px; }
  :global(.md-content blockquote, .md-preview blockquote) { border-left: 3px solid var(--accent-primary); padding-left: 12px; margin: 0 0 8px; color: var(--text-tertiary); }
  :global(.md-content strong, .md-preview strong) { color: var(--text-primary); }
  :global(.md-content img, .md-preview img) { max-width: 100%; border-radius: 6px; }

  .description { background: var(--bg-secondary); border: 1px solid var(--border-primary); border-radius: 10px; padding: 16px; }
  .description p, .desc-body { margin: 0; font-size: 0.88rem; color: var(--text-secondary); line-height: 1.6; white-space: pre-line; word-break: break-word; }

  .btn-link { background: none; border: none; color: var(--accent-primary); cursor: pointer; font-size: 0.85rem; padding: 8px 0 0; }


  /* Ad-Markers (Werbung) */
  .ad-badge { background: rgba(239,83,80,0.15) !important; color: #EF5350 !important; }


  /* Edit */
  .rating-stars { display: flex; gap: 2px; }
  .star-btn { background: none; border: none; font-size: 1.2rem; cursor: pointer; color: var(--text-tertiary); transition: color 0.1s, transform 0.1s; padding: 1px; line-height: 1; }
  .star-btn.filled { color: #f59e0b; }
  .star-btn:hover { color: #f59e0b; transform: scale(1.15); }


  /* Watch-spezifische Stream-Dialog Styles */
  .stream-section.small h3 { font-size: 0.75rem; }
  .stream-tag.prog { background: var(--status-success); color: #fff; }
  .stream-tag.adaptive { background: var(--bg-tertiary); color: var(--text-tertiary); }
  .option-check { display: flex; align-items: center; gap: 8px; font-size: 0.82rem; color: var(--text-secondary); cursor: pointer; }
  .option-check input { accent-color: var(--accent-primary); }
  .stream-hint { font-size: 0.76rem; color: var(--status-warning); margin-top: 6px; display: flex; align-items: center; gap: 6px; }
  .stream-hint-ok { color: var(--status-success); }
  .section-disabled { opacity: 0.4; pointer-events: none; }
  .section-hint { font-size: 0.72rem; font-weight: 400; color: var(--text-tertiary); }
  .option-disabled { opacity: 0.4; cursor: not-allowed; }
  .caption-list { font-size: 0.78rem; color: var(--text-tertiary); }
  .dl-summary {
    display: flex; gap: 10px; align-items: center; margin-bottom: 10px;
    padding: 6px 10px; background: var(--bg-secondary); border-radius: 8px;
    font-size: 0.78rem; color: var(--text-secondary);
  }
  .dl-sum-ok { color: var(--status-success); }
  .dl-sum-warn { color: var(--status-warning); }
  .dl-buttons { display: flex; gap: 8px; justify-content: flex-end; }
  .btn-queue-dl { padding: 8px 18px; background: var(--bg-tertiary); border: 1px solid var(--border-primary); border-radius: 8px; color: var(--text-primary); font-size: 0.85rem; font-weight: 600; cursor: pointer; display: flex; align-items: center; gap: 6px; }
  .btn-queue-dl:hover { border-color: var(--accent-primary); }
  .btn-primary-dl { display: flex; align-items: center; gap: 6px; padding: 8px 18px; background: var(--accent-primary); color: var(--accent-text); border: none; border-radius: 8px; font-size: 0.85rem; font-weight: 600; cursor: pointer; }
  .btn-primary-dl:hover { background: var(--accent-hover); }
</style>
