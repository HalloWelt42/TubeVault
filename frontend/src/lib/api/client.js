/**
 * TubeVault – API Client v1.5.91
 * © HalloWelt42 – Private Nutzung
 */

// Wird zum Build-Zeitpunkt aus package.json gesetzt (siehe vite.config.js → define).
// Fallback falls Build-Step den Wert nicht ersetzt (z.B. im Dev-Modus ohne Define).
export const FE_VERSION = typeof __APP_VERSION__ !== 'undefined' ? __APP_VERSION__ : 'dev';

// Die Oberfläche spricht das Backend immer über den eigenen Ursprung an:
// im Betrieb leitet Nginx /api weiter, in der Entwicklung der Vite-Proxy.
// Damit funktioniert jeder Frontend-Port (auch ein per
// TUBEVAULT_FRONTEND_PORT umgestellter). Nur wer die Oberfläche bewusst von
// einem anderen Ursprung ausliefert, setzt VITE_API_BASE beim Build.
const API_BASE = import.meta.env?.VITE_API_BASE || '';

/** Basis-Adresse für WebSockets (ws/wss passend zum Ursprung bzw. zu API_BASE). */
export function wsBaseUrl() {
  if (API_BASE) return API_BASE.replace(/^http/, 'ws');
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
  return `${proto}://${window.location.host}`;
}

// Verbindungsstatus (für Offline-Banner)
let _connectionOk = true;
let _connectionListeners = [];

export function onConnectionChange(fn) {
  _connectionListeners.push(fn);
  return () => { _connectionListeners = _connectionListeners.filter(f => f !== fn); };
}

function setConnectionStatus(ok) {
  if (ok !== _connectionOk) {
    _connectionOk = ok;
    _connectionListeners.forEach(fn => fn(ok));
  }
}

async function request(path, options = {}) {
  const url = `${API_BASE}${path}`;
  // Bei FormData KEIN Content-Type setzen (Browser setzt multipart-Boundary selbst)
  const isFormData = options.body instanceof FormData;
  const defaultHeaders = isFormData ? {} : { 'Content-Type': 'application/json' };
  const config = {
    ...options,
    headers: { ...defaultHeaders, ...options.headers },
  };
  // Auto-stringify body if it's an object (aber nicht FormData)
  if (config.body && typeof config.body === 'object' && !isFormData) {
    config.body = JSON.stringify(config.body);
  }

  try {
    const res = await fetch(url, config);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    setConnectionStatus(true);
    return await res.json();
  } catch (e) {
    if (e.name === 'TypeError') {
      setConnectionStatus(false);
      throw new Error('Backend nicht erreichbar');
    }
    throw e;
  }
}

function excludedQuery({ kind = null, channelId = null } = {}, more = {}) {
  const query = new URLSearchParams(more);
  if (kind) query.set('kind', kind);
  if (channelId) query.set('channel_id', channelId);
  return query;
}

export const api = {
  baseUrl: API_BASE,
  request,
  // Videos
  getVideos: (params = {}) => {
    const q = new URLSearchParams(params).toString();
    return request(`/api/videos${q ? '?' + q : ''}`);
  },
  getVideo: (id) => request(`/api/videos/${id}`),
  getVideoNeighbors: (id) => request(`/api/videos/${id}/neighbors`),
  getVideoLinks: (id) => request(`/api/videos/${id}/links`),
  createVideoLink: (videoId, linkedVideoId, sourceUrl) => request(`/api/videos/${videoId}/links`, {
    method: 'POST', body: JSON.stringify({ linked_video_id: linkedVideoId, source_url: sourceUrl })
  }),
  autoLinkDescription: (videoId) => request(`/api/videos/${videoId}/auto-link`, { method: 'POST' }),
  getVideoMetadata: (videoId) => request(`/api/videos/${videoId}/metadata`),
  upgradeVideo: (videoId, quality = 'best') =>
    request(`/api/videos/${videoId}/upgrade?quality=${quality}`, { method: 'POST' }),
  getVideoPreview: (id) => request(`/api/videos/preview/${id}`),
  getVideoInfo: (url) => request(`/api/videos/info?url=${encodeURIComponent(url)}`),
  updateVideo: (id, data) => request(`/api/videos/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  setVideoRating: (id, rating) => request(`/api/videos/${id}/rating?rating=${rating}`, { method: 'PATCH' }),
  deleteVideo: (id) => request(`/api/videos/${id}`, { method: 'DELETE' }),
  archiveVideo: (id) => request(`/api/videos/${id}/archive`, { method: 'POST' }),
  unarchiveVideo: (id) => request(`/api/videos/${id}/unarchive`, { method: 'POST' }),
  archiveBatch: (videoIds, unarchive = false) => request(`/api/videos/archive/batch?unarchive=${unarchive}`, { method: 'POST', body: JSON.stringify(videoIds) }),
  cleanupVideos: (view, { channelId = null, offset = 0, limit = 60 } = {}) =>
    request(`/api/cleanup/videos?view=${view}&offset=${offset}&limit=${limit}${channelId ? `&channel_id=${encodeURIComponent(channelId)}` : ''}`),
  cleanupIds: (view, channelId = null) =>
    request(`/api/cleanup/ids?view=${view}${channelId ? `&channel_id=${encodeURIComponent(channelId)}` : ''}`),
  cleanupChannels: () => request('/api/cleanup/channels'),
  cleanupExemptChannels: () => request('/api/cleanup/exempt-channels'),
  setShortAllowed: (channelId, allowed) =>
    request(`/api/subscriptions/channel/${encodeURIComponent(channelId)}/short-allowed`, { method: 'PUT', body: JSON.stringify({ allowed }) }),
  setShortExempt: (channelId, exempt) =>
    request(`/api/subscriptions/channel/${encodeURIComponent(channelId)}/short-exempt`, { method: 'PUT', body: JSON.stringify({ exempt }) }),
  setMusicChannel: (channelId, music) =>
    request(`/api/subscriptions/channel/${encodeURIComponent(channelId)}/music`, { method: 'PUT', body: JSON.stringify({ music }) }),
  cleanupDelete: (videoIds) => request('/api/cleanup/delete', { method: 'POST', body: JSON.stringify({ video_ids: videoIds }) }),
  setTypeBatch: (videoIds, videoType) => request('/api/videos/type/batch', { method: 'POST', body: JSON.stringify({ video_ids: videoIds, video_type: videoType }) }),
  setMusicBatch: (videoIds, isMusic) => request('/api/videos/music/batch', { method: 'POST', body: JSON.stringify({ video_ids: videoIds, is_music: isMusic }) }),
  // Hörbuch/Hörspiel von Hand festlegen (die Automatik ändert das nie mehr)
  setAudiobookBatch: (videoIds, isAudiobook) =>
    request('/api/videos/audiobook/batch', { method: 'POST', body: JSON.stringify({ video_ids: videoIds, is_audiobook: isAudiobook }) }),
  // Sprache: Katalog (Namen, Flaggen, Herkünfte) und von Hand festlegen (language null = wieder automatisch)
  getLanguages: () => request('/api/languages'),
  setLanguageBatch: (videoIds, language) =>
    request('/api/videos/language/batch', { method: 'POST', body: JSON.stringify({ video_ids: videoIds, language }) }),

  // Downloads
  addDownload: (data) => request('/api/downloads', { method: 'POST', body: JSON.stringify(data) }),
  addBatchDownload: (data) => request('/api/downloads/batch', { method: 'POST', body: JSON.stringify(data) }),
  getQueue: () => request('/api/downloads'),
  cancelDownload: (id) => request(`/api/downloads/${id}`, { method: 'DELETE' }),
  retryDownload: (id) => request(`/api/downloads/${id}/retry`, { method: 'POST' }),
  retryWithDelay: (id, minutes = 5) => request(`/api/downloads/${id}/retry-delay?minutes=${minutes}`, { method: 'POST' }),
  retryAllFailed: () => request('/api/downloads/retry-all', { method: 'POST' }),
  clearCompleted: () => request('/api/downloads/completed/clear', { method: 'DELETE' }),
  fixStaleDownloads: () => request('/api/downloads/fix-stale', { method: 'POST' }),
  clearAllDownloads: () => request('/api/downloads/clear-all', { method: 'DELETE' }),
  workerHealth: () => request('/api/downloads/worker/health'),
  restartWorker: () => request('/api/downloads/worker/restart', { method: 'POST' }),
  setDownloadCooldown: (seconds) => request(`/api/downloads/cooldown?seconds=${seconds}`, { method: 'PUT' }),
  setDownloadThrottle: (kbps, realtime = false) =>
    request(`/api/downloads/throttle?kbps=${kbps}&realtime=${realtime}`, { method: 'PUT' }),

  // Player
  streamUrl: (videoId) => `${API_BASE}/api/player/${videoId}`,
  // Abspielbare Fassung je Gerät (HELF-242): Angaben der Datei, kompatible Fassung bestellen
  getPlaybackMedia: (videoId) => request(`/api/player/${encodeURIComponent(videoId)}/media`),
  makeCompatible: (videoId) => request(`/api/player/${encodeURIComponent(videoId)}/compatible`, { method: 'POST' }),
  getRepackPreview: () => request('/api/player/compatible/repack'),
  repackAll: () => request('/api/player/compatible/repack', { method: 'POST' }),
  mediaUrl: (path) => `${API_BASE}${path}`,
  thumbnailUrl: (videoId) => `${API_BASE}/api/player/${videoId}/thumbnail`,
  videoDownloadUrl: (videoId) => `${API_BASE}/api/player/${videoId}/download`,
  audioDownloadUrl: (videoId, format = 'mp3') => `${API_BASE}/api/player/${videoId}/audio/download?format=${format}`,

  // Heruntergeladene Streams eines Videos (DB) – für Qualität-Anzeige im Edit-Tab
  getStreams: (videoId) => request(`/api/videos/${videoId}/streams`),

  // Audio-Fix (falsche Tonspur korrigieren)
  audioFixTracks: (id) => request(`/api/player/${id}/audiofix/tracks`),
  audioFixStatus: (id) => request(`/api/player/${id}/audiofix/status`),
  audioFixFetch: (id) => request(`/api/player/${id}/audiofix/fetch`, { method: 'POST' }),
  audioFixAudioUrl: (id) => `${API_BASE}/api/player/${id}/audiofix/audio`,
  audioFixBuild: (id) => request(`/api/player/${id}/audiofix/build`, { method: 'POST' }),
  audioFixPreviewUrl: (id) => `${API_BASE}/api/player/${id}/audiofix/preview`,
  audioFixCommit: (id) => request(`/api/player/${id}/audiofix/commit`, { method: 'POST' }),
  audioFixDiscard: (id) => request(`/api/player/${id}/audiofix/discard`, { method: 'POST' }),
  savePosition: (id, pos) => request(`/api/videos/${id}/position?position=${Math.floor(pos)}`, { method: 'POST' }),
  recordPlay: (id, pos = 0) => request(`/api/videos/${id}/play?position=${Math.floor(pos)}`, { method: 'POST' }),

  // Watch History
  getHistory: (params = {}) => {
    const q = new URLSearchParams(params).toString();
    return request(`/api/videos/history${q ? '?' + q : ''}`);
  },
  // Verlauf leeren: ganz oder nur Einträge älter als olderThanDays (gemerkte Stellen bleiben)
  clearHistory: (olderThanDays = null) =>
    request(`/api/videos/history${olderThanDays ? `?older_than_days=${olderThanDays}` : ''}`, { method: 'DELETE' }),
  removeFromHistory: (videoId) => request(`/api/videos/history/${videoId}`, { method: 'DELETE' }),
  // entries: die beim Entfernen gelieferten Einträge (Rückgängig)
  restoreHistory: (videoId, entries) =>
    request(`/api/videos/history/${videoId}/restore`, { method: 'POST', body: JSON.stringify(entries) }),

  // Sammlungen (favorites:<Liste>, playlist:<id>) mit Stand je Video
  getCollection: (source) => request(`/api/collections?source=${encodeURIComponent(source)}`),
  setWatched: (videoIds, watched) =>
    request('/api/collections/watched', { method: 'POST', body: JSON.stringify({ video_ids: videoIds, watched }) }),

  // Tags
  getAllTags: (filters = {}) => {
    const p = new URLSearchParams();
    if (filters.video_type) p.set('video_type', filters.video_type);
    if (filters.video_types) p.set('video_types', filters.video_types);
    if (filters.channel_ids) p.set('channel_ids', filters.channel_ids);
    if (filters.category_ids) p.set('category_ids', filters.category_ids);
    if (filters.language) p.set('language', filters.language);   // kommagetrennt, "und" = ohne Sprache
    if (filters.search) p.set('search', filters.search);
    if (filters.is_music) p.set('is_music', 'true');
    if (filters.has_extra_audio) p.set('has_extra_audio', 'true');
    if (filters.duration_min) p.set('duration_min', filters.duration_min);
    if (filters.duration_max) p.set('duration_max', filters.duration_max);
    if (filters.watch_states) p.set('watch_states', filters.watch_states);
    if (filters.archived) p.set('archived', 'true');
    const qs = p.toString();
    return request(`/api/videos/tags${qs ? '?' + qs : ''}`);
  },
  getVideoChannels: () => request('/api/videos/channels'),

  // YouTube Search
  searchYouTube: (q, maxResults = 15) => request(`/api/search/youtube?q=${encodeURIComponent(q)}&max_results=${maxResults}`),
  searchYouTubePaged: (q, page = 1, perPage = 20) => request(`/api/search/youtube/full?q=${encodeURIComponent(q)}&page=${page}&per_page=${perPage}`),
  resolveUrl: (url) => request('/api/search/resolve-url', { method: 'POST', body: JSON.stringify({ url }) }),
  // Suche über alles (Backend: services/search). params: Filter für die API (searchState.apiParams)
  search: (q, params = {}) => request(`/api/search?${new URLSearchParams({ q, ...params })}`),
  searchSection: (section, q, params = {}) =>
    request(`/api/search/section/${section}?${new URLSearchParams({ q, ...params })}`),
  searchVideoIds: (q, params = {}) => request(`/api/search/video-ids?${new URLSearchParams({ q, ...params })}`),
  searchSpots: (videoId, q) => request(`/api/search/spots/${encodeURIComponent(videoId)}?q=${encodeURIComponent(q)}`),
  searchComplete: (q) => request(`/api/search/complete?q=${encodeURIComponent(q)}`),
  savedSearches: () => request('/api/search/saved'),
  saveSearch: (body) => request('/api/search/saved', { method: 'POST', body: JSON.stringify(body) }),
  renameSavedSearch: (id, name) => request(`/api/search/saved/${id}`, { method: 'PUT', body: JSON.stringify({ name }) }),
  seenSavedSearch: (id) => request(`/api/search/saved/${id}/seen`, { method: 'POST' }),
  deleteSavedSearch: (id) => request(`/api/search/saved/${id}`, { method: 'DELETE' }),

  // Playlists
  getPlaylists: () => request('/api/playlists'),
  getPlaylistsWithVideo: (videoId) => request(`/api/playlists/with-video/${videoId}`),   // [{ id, name, video_count, index }]
  getPlaylist: (id) => request(`/api/playlists/${id}`),
  createPlaylist: (data) => request('/api/playlists', { method: 'POST', body: JSON.stringify(data) }),
  updatePlaylist: (id, data) => request(`/api/playlists/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deletePlaylist: (id) => request(`/api/playlists/${id}`, { method: 'DELETE' }),
  addToPlaylist: (id, videoId, meta = {}) => request(`/api/playlists/${id}/videos`, { method: 'POST', body: JSON.stringify({ video_id: videoId, ...meta }) }),
  removeFromPlaylist: (id, videoId) => request(`/api/playlists/${id}/videos/${videoId}`, { method: 'DELETE' }),
  // Alle Einträge in Reihenfolge, auch Dateien und noch nicht geladene ({ ids })
  playlistEntries: (id) => request(`/api/playlists/${id}/entries`),
  reorderPlaylist: (id, videoIds) => request(`/api/playlists/${id}/reorder`, { method: 'PUT', body: JSON.stringify({ video_ids: videoIds }) }),
  copyPlaylist: (id) => request(`/api/playlists/${id}/copy`, { method: 'POST' }),
  // Fehlende (vorgemerkte) Videos jetzt laden, wahlweise nur die nächsten limit
  loadPlaylistPending: (id, limit = null) =>
    request(`/api/playlists/${id}/load-pending${limit ? `?limit=${limit}` : ''}`, { method: 'POST' }),

  // Import

  // Lyrics
  getLyrics: (videoId) => request(`/api/lyrics/${videoId}`),
  suggestMusicNames: (videoId) => request(`/api/lyrics/${videoId}/suggest`),
  searchLyrics: (videoId, provider = 'auto') => request(`/api/lyrics/${videoId}/search`, { method: 'POST', body: JSON.stringify({ provider }) }),
  searchLyricsAll: (videoId) => request(`/api/lyrics/${videoId}/search-all`, { method: 'POST' }),
  pickLyrics: (videoId, data) => request(`/api/lyrics/${videoId}/pick`, { method: 'POST', body: JSON.stringify(data) }),
  saveMusicInfo: (videoId, data) => request(`/api/lyrics/${videoId}/music-info`, { method: 'POST', body: JSON.stringify(data) }),
  saveLyricsManual: (videoId, data) => request(`/api/lyrics/${videoId}/save`, { method: 'POST', body: JSON.stringify(data) }),
  deleteLyrics: (videoId) => request(`/api/lyrics/${videoId}`, { method: 'DELETE' }),
  // Lyrics (Einzelvideo — Batch entfernt v1.8.91)
  uploadLrc: (videoId, data) => request(`/api/lyrics/${videoId}/upload-lrc`, { method: 'POST', body: JSON.stringify(data) }),
  saveLyricsOffset: (videoId, offset) => request(`/api/lyrics/${videoId}/offset`, { method: 'POST', body: JSON.stringify({ offset }) }),
  lyricsFromSubtitle: (videoId, code) => request(`/api/lyrics/${videoId}/from-subtitle`, { method: 'POST', body: JSON.stringify({ subtitle_code: code }) }),

  // Chapters
  getChapters: (videoId) => request(`/api/chapters/${videoId}`),
  fetchYTChapters: (videoId) => request(`/api/chapters/${videoId}/fetch`, { method: 'POST' }),
  generateChapterThumbnails: (videoId) => request(`/api/chapters/${videoId}/generate-thumbnails`, { method: 'POST' }),
  addChapter: (videoId, data) => request(`/api/chapters/${videoId}`, { method: 'POST', body: JSON.stringify(data) }),
  deleteChapter: (chapterId) => request(`/api/chapters/${chapterId}`, { method: 'DELETE' }),

  // Ad-Markers (Werbemarken)
  getAdMarkers: (videoId) => request(`/api/ad-markers/${videoId}`),
  addAdMarker: (videoId, data) => request(`/api/ad-markers/${videoId}`, { method: 'POST', body: JSON.stringify(data) }),
  deleteAdMarker: (markerId) => request(`/api/ad-markers/${markerId}`, { method: 'DELETE' }),
  refreshAdMarkers: (videoId) => request(`/api/ad-markers/${videoId}/refresh`, { method: 'POST' }),

  // Subtitles
  getSubtitles: (videoId) => request(`/api/player/${videoId}/subtitles`),
  subtitleUrl: (videoId, filename) => `${API_BASE}/api/player/${videoId}/subtitle/${filename}`,
  downloadSubtitles: (videoId, lang = 'de') => request(`/api/player/${videoId}/subtitles/download?lang=${lang}`, { method: 'POST' }),

  // Audio

  // Exports
  getExports: () => request('/api/exports'),
  deleteExport: (filename) => request(`/api/exports/${encodeURIComponent(filename)}`, { method: 'DELETE' }),
  cleanupTemp: () => request('/api/system/cleanup-temp', { method: 'POST' }),
  resetRateLimit: (category) => request(`/api/system/rate-limit/reset${category ? '?category=' + category : ''}`, { method: 'POST' }),
  toggleRateLimit: () => request('/api/system/rate-limit/toggle', { method: 'POST' }),
  cleanupGhosts: () => request('/api/system/cleanup-ghosts', { method: 'POST' }),
  cleanupFull: () => request('/api/system/cleanup-safe', { method: 'POST' }),
  getLogStats: () => request('/api/system/logs/stats'),
  getDockerLogs: (service = 'backend', n = 200) => request(`/api/system/logs/docker?service=${service}&n=${n}`),
  getMountpoints: () => request('/api/system/mountpoints'),
  // Neue Version des Projekts erschienen? (Backend prüft selbst, abschaltbar)
  getUpdateStatus: () => request('/api/system/update'),

  // Favorites
  getFavorites: (listName) => {
    const q = listName ? `?list_name=${encodeURIComponent(listName)}` : '';
    return request(`/api/favorites${q}`);
  },
  getFavoriteLists: () => request('/api/favorites/lists'),
  addFavorite: (data) => request('/api/favorites', { method: 'POST', body: JSON.stringify(data) }),
  // Ohne Liste: aus allen Favoritenlisten
  removeFavorite: (videoId, listName = null) =>
    request(`/api/favorites/video/${videoId}${listName ? `?list_name=${encodeURIComponent(listName)}` : ''}`, { method: 'DELETE' }),
  reorderFavorites: (listName, videoIds) =>
    request(`/api/favorites/reorder?list_name=${encodeURIComponent(listName)}`, { method: 'PUT', body: JSON.stringify(videoIds) }),
  moveFavorites: (videoIds, fromList, toList) =>
    request('/api/favorites/move', { method: 'PUT', body: JSON.stringify({ video_ids: videoIds, from_list: fromList, to_list: toList }) }),
  checkFavorite: (videoId) => request(`/api/favorites/check/${videoId}`),

  // Kategorien (Videos einer Kategorie: getCollection('category:<id>'))
  getCategories: () => request('/api/categories'),
  getCategoriesFlat: () => request('/api/categories/flat'),
  getCategoryOverview: () => request('/api/categories/overview'),
  createCategory: (data) => request('/api/categories', { method: 'POST', body: JSON.stringify(data) }),
  updateCategory: (id, data) => request(`/api/categories/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteCategory: (id) => request(`/api/categories/${id}`, { method: 'DELETE' }),
  saveCategoryRules: (id, rules) => request(`/api/categories/${id}/rules`, { method: 'PUT', body: JSON.stringify({ rules }) }),
  // categoryId leer: Entwurf einer neuen Kategorie
  previewCategoryRules: (categoryId, rules) =>
    request('/api/categories/preview', { method: 'POST', body: JSON.stringify({ category_id: categoryId ?? null, rules }) }),
  addToCategory: (id, videoIds) => request(`/api/categories/${id}/videos`, { method: 'POST', body: JSON.stringify({ video_ids: videoIds }) }),
  // Antwort: die entfernten Einträge, für restoreToCategory (Rückgängig)
  removeFromCategory: (id, videoIds) =>
    request(`/api/categories/${id}/videos/remove`, { method: 'POST', body: JSON.stringify({ video_ids: videoIds }) }),
  restoreToCategory: (id, entries) => request(`/api/categories/${id}/videos/restore`, { method: 'POST', body: JSON.stringify({ entries }) }),
  reorderCategory: (id, videoIds) => request(`/api/categories/${id}/order`, { method: 'PUT', body: JSON.stringify({ video_ids: videoIds }) }),
  getCategoryChannels: (q = '') => request(`/api/categories/channels?q=${encodeURIComponent(q)}`),
  getCategoryTopics: () => request('/api/categories/topics'),
  startCategoryTopics: () => request('/api/categories/topics', { method: 'POST' }),
  acceptCategoryTopic: (id, changes = {}) => request(`/api/categories/topics/${id}/accept`, { method: 'POST', body: JSON.stringify(changes) }),
  dismissCategoryTopic: (id) => request(`/api/categories/topics/${id}`, { method: 'DELETE' }),
  assignVideoCategories: (videoId, catIds) => request(`/api/categories/videos/${videoId}`, { method: 'POST', body: JSON.stringify(catIds) }),
  getVideoCategories: (videoId) => request(`/api/categories/videos/${videoId}`),

  // Settings
  getSettings: () => request('/api/settings'),
  getSettingsSchema: () => request('/api/settings/schema'),
  getBackgroundWork: () => request('/api/system/background'),
  getSeriesProposals: (minEpisodes = 3) => request(`/api/playlists/series-proposals?min_episodes=${minEpisodes}`),
  createPlaylistFromSeries: (key) => request('/api/playlists/from-series', { method: 'POST', body: JSON.stringify({ key }) }),
  createPlaylistFromVideos: (name, videoIds) => request('/api/playlists/from-videos', { method: 'POST', body: JSON.stringify({ name, video_ids: videoIds }) }),
  getShortsOverview: () => request('/api/system/shorts'),
  getSemanticOverview: () => request('/api/system/semantic'),
  deleteShorts: () => request('/api/system/shorts/delete', { method: 'POST' }),

  // Tonspuren und Nachvertonung
  getAudioTracks: (videoId) => request(`/api/videos/${videoId}/audio-tracks`),
  audioTrackUrl: (videoId, trackId) => `${API_BASE}/api/player/${videoId}/track/${trackId}`,
  deleteAudioTrack: (videoId, trackId) => request(`/api/videos/${videoId}/audio-tracks/${trackId}`, { method: 'DELETE' }),
  enqueueDubbing: (order) => request('/api/dubbing/requests', { method: 'POST', body: JSON.stringify(order) }),
  getDubbingVoices: () => request('/api/dubbing/voices'),
  getDubbingOverview: () => request('/api/dubbing/overview'),
  // Reiter: all | working | queued | done | error
  getDubbingRequests: (tab = 'all', offset = 0, limit = 50) =>
    request(`/api/dubbing/requests?tab=${tab}&offset=${offset}&limit=${limit}`),
  retryDubbing: (id) => request(`/api/dubbing/requests/${id}/retry`, { method: 'POST' }),
  revoiceDubbing: (id, voice) => request(`/api/dubbing/requests/${id}/revoice`, { method: 'POST', body: JSON.stringify({ voice }) }),
  // withTrack: die fertige Tonspur mit löschen (sonst bleibt sie am Video)
  removeDubbing: (id, withTrack = false) =>
    request(`/api/dubbing/requests/${id}${withTrack ? '?with_track=true' : ''}`, { method: 'DELETE' }),
  cancelDubbing: (id) => request(`/api/dubbing/requests/${id}/cancel`, { method: 'POST' }),
  getSetting: (key) => request(`/api/settings/${encodeURIComponent(key)}`),
  updateSetting: (key, value) => request(`/api/settings/${key}`, { method: 'PUT', body: JSON.stringify({ value }) }),
  resetSettings: () => request('/api/settings/reset', { method: 'POST' }),

  // System
  getBadges: () => request('/api/system/badges'),
  getStats: () => request('/api/system/stats'),
  getStatus: () => request('/api/system/status'),
  getStorage: () => request('/api/system/storage'),

  // Jobs (Unified Activity Tracking)
  getJobs: (params = {}) => {
    const q = new URLSearchParams(params).toString();
    return request(`/api/jobs${q ? '?' + q : ''}`);
  },
  getActiveJobs: () => request('/api/jobs/active'),

  // Blocked Channels (YT-Suche)
  getBlockedChannels: () => request('/api/blocked-channels'),
  blockChannel: (channel_id, channel_name = null, reason = null) =>
    request('/api/blocked-channels', { method: 'POST',
      body: JSON.stringify({ channel_id, channel_name, reason }) }),
  unblockChannel: (channel_id) =>
    request(`/api/blocked-channels/${channel_id}`, { method: 'DELETE' }),

  // Ignored Videos (dauerhaft nicht erneut laden)
  getIgnoredVideos: (channel_id = null) =>
    request(`/api/ignored-videos${channel_id ? '?channel_id=' + channel_id : ''}`),
  ignoreVideo: (video_id, channel_id = null, reason = null) =>
    request('/api/ignored-videos', { method: 'POST',
      body: JSON.stringify({ video_id, channel_id, reason }) }),
  getExcludedVideos: ({ kind = null, channelId = null, offset = 0, limit = 60 } = {}) =>
    request(`/api/ignored-videos/page?${excludedQuery({ kind, channelId }, { offset, limit })}`),
  getExcludedIds: (filter = {}) => request(`/api/ignored-videos/ids?${excludedQuery(filter)}`),
  getExcludedFilters: (filter = {}) => request(`/api/ignored-videos/filters?${excludedQuery(filter)}`),
  releaseVideos: (video_ids) =>
    request('/api/ignored-videos/release', { method: 'POST', body: JSON.stringify({ video_ids }) }),
  unignoreVideo: (video_id) =>
    request(`/api/ignored-videos/${video_id}`, { method: 'DELETE' }),

  // Cookies (yt-dlp Login-Session, optional)
  getCookiesStatus: () => request('/api/cookies'),
  uploadCookies: (file) => {
    const fd = new FormData();
    fd.append('file', file);
    // Content-Type explizit weglassen, damit fetch den multipart boundary setzt
    return request('/api/cookies', { method: 'POST', body: fd, headers: {} });
  },
  deleteCookies: () => request('/api/cookies', { method: 'DELETE' }),

  // Wiederherstellen (Einstellungen > System): Wiederaufbau aus Begleitdateien, Nutzerdaten
  restoreStatus: () => request('/api/restore/status'),
  restoreUserdataExport: () => request('/api/restore/userdata/export', { method: 'POST' }),
  restoreUserdata: (folder = null) =>
    request(`/api/restore/userdata/restore${folder ? `?folder=${encodeURIComponent(folder)}` : ''}`, { method: 'POST' }),
  restoreRebuild: (dryRun = false) => request(`/api/restore/rebuild?dry_run=${dryRun}`, { method: 'POST' }),
  getJobStats: () => request('/api/jobs/stats'),
  // Dienste im Hintergrund (Live-Log, Reiter Aufträge)
  getTasks: () => request('/api/system/tasks'),
  setTaskRunning: (name, running) => request(`/api/system/tasks/${name}/${running ? 'start' : 'stop'}`, { method: 'POST' }),
  getJob: (id) => request(`/api/jobs/${id}`),
  cancelJob: (id) => request(`/api/jobs/${id}/cancel`, { method: 'POST' }),
  unparkJob: (id) => request(`/api/jobs/${id}/unpark`, { method: 'POST' }),
  unparkAllJobs: () => request('/api/jobs/unpark-all', { method: 'POST' }),
  cleanupAllJobs: () => request('/api/jobs/cleanup-all', { method: 'DELETE' }),
  pauseQueue: (reason = 'user') => request(`/api/jobs/queue/pause?reason=${reason}`, { method: 'POST' }),
  resumeQueue: () => request('/api/jobs/queue/resume', { method: 'POST' }),
  getQueueStatus: () => request('/api/jobs/queue/status'),

  // Subscriptions (RSS)
  getSubscriptions: (params = {}) => {
    const q = new URLSearchParams(params).toString();
    return request(`/api/subscriptions${q ? '?' + q : ''}`);
  },
  addSubscription: (data) => request('/api/subscriptions', { method: 'POST', body: JSON.stringify(data) }),
  addSubscriptionsBatch: (data) => request('/api/subscriptions/batch', { method: 'POST', body: JSON.stringify(data) }),
  updateSubscription: (id, data) => request(`/api/subscriptions/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  resetSuggestOverrides: (id) => request(`/api/subscriptions/${id}/reset-suggest-overrides`, { method: 'POST' }),
  getDripPrognosis: () => request('/api/subscriptions/drip-prognosis'),
  updateVideoSuggest: (videoId, override) => request(`/api/videos/${videoId}`, { method: 'PUT', body: JSON.stringify({ suggest_override: override }) }),
  removeSubscription: (id, { deleteVideos = false } = {}) =>
    request(`/api/subscriptions/${id}${deleteVideos ? '?delete_videos=true' : ''}`, { method: 'DELETE' }),
  // filter: Felder von FeedFilter (utils/feedView.js: feedQuery); after: next_cursor der vorigen Seite
  getFeedVideos: (filter = {}, { perPage = 40, after = null } = {}) => {
    const q = new URLSearchParams({ per_page: perPage });
    for (const [key, value] of Object.entries(filter)) {
      if (value === null || value === undefined || value === '') continue;
      q.set(key === 'languages' ? 'language' : key, Array.isArray(value) ? value.join(',') : value);
    }
    if (after) q.set('after', after);
    return request(`/api/subscriptions/feed?${q}`);
  },
  beginFeedVisit: () => request('/api/subscriptions/feed/visit', { method: 'POST' }),
  moveFeed: (filter, to) =>
    request('/api/subscriptions/feed/move', { method: 'POST', body: JSON.stringify({ filter, to }) }),
  undoFeedMove: (moveId) => request(`/api/subscriptions/feed/move/${moveId}/undo`, { method: 'POST' }),
  getFeedTags: (feedTab = 'active') =>
    request(`/api/subscriptions/feed/tags?feed_tab=${feedTab}`),
  getFeedChannels: (feedTab = 'active') =>
    request(`/api/subscriptions/feed/channels?feed_tab=${feedTab}`),
  // Feed-Status-Aktionen
  setFeedEntryStatus: (id, status) =>
    request(`/api/subscriptions/feed/${id}/status?status=${status}`, { method: 'POST' }),
  setFeedEntryType: (id, videoType) =>
    request(`/api/subscriptions/feed/${id}/type?video_type=${videoType}`, { method: 'POST' }),
  setFeedBulkType: (entryIds, videoType) =>
    request('/api/subscriptions/feed/bulk-type', {
      method: 'POST', body: JSON.stringify({ entry_ids: entryIds, video_type: videoType }),
    }),
  setVideoType: (videoId, videoType) =>
    request(`/api/subscriptions/feed/type-by-video?video_id=${encodeURIComponent(videoId)}&video_type=${videoType}`, { method: 'POST' }),
  triggerRSSPoll: () => request('/api/subscriptions/poll-now', { method: 'POST' }),
  checkChannelNow: (id) => request(`/api/subscriptions/${id}/check`, { method: 'POST' }),
  // (reclassifyAll entfernt v1.6.21)
  getRSSStats: () => request('/api/subscriptions/stats'),
  getSchedulerStatus: () => request('/api/subscriptions/scheduler'),
  channelAvatarUrl: (channelId) => `${API_BASE}/api/subscriptions/avatar/${channelId}`,
  rssThumbUrl: (videoId) => `${API_BASE}/api/subscriptions/rss-thumb/${videoId}`,
  bannerUrl: (channelId) => `${API_BASE}/api/subscriptions/banner/${channelId}`,
  getChannelPlaylists: (channelId) => request(`/api/subscriptions/channel/${channelId}/playlists`),
  fetchChannelPlaylists: (channelId) => request(`/api/subscriptions/channel/${channelId}/fetch-playlists`, { method: 'POST' }),
  fetchPlaylistVideos: (playlistId) => request(`/api/subscriptions/playlists/${playlistId}/fetch-videos`, { method: 'POST' }),
  importPlaylistToLocal: (playlistId) => request(`/api/subscriptions/playlists/${playlistId}/import`, { method: 'POST' }),
  // Die nächsten noch ladbaren Videos einer Kanal-Playlist (in ihrer Reihenfolge) in die Warteschlange
  queueMissingPlaylistVideos: (playlistId, limit = 20) =>
    request(`/api/subscriptions/playlists/${playlistId}/queue-missing?limit=${limit}`, { method: 'POST' }),
  togglePlaylistVisibility: (playlistId, visibility) => request(`/api/subscriptions/playlists/local/${playlistId}/visibility`, { method: 'POST', body: JSON.stringify({ visibility }) }),

  // Kanal-Detail
  getChannelDetail: (channelId) => request(`/api/subscriptions/channel/${channelId}`),
  getChannelVideos: (channelId, source = 'all', page = 1, videoType = 'all', sort = 'newest', q = '') =>
    request(`/api/subscriptions/channel/${channelId}/videos?source=${source}&page=${page}&video_type=${videoType}&sort=${sort}${q ? `&q=${encodeURIComponent(q)}` : ''}`),
  getMissingVideos: (channelId, limit = 50, videoType = 'all') =>
    request(`/api/subscriptions/channel/${channelId}/missing-videos?limit=${limit}&video_type=${videoType}`),
  getChannelProblemVideos: (channelId) =>
    request(`/api/subscriptions/channel/${channelId}/problem-videos`),
  retryDownload: (jobId) =>
    request(`/api/downloads/${jobId}/retry`, { method: 'POST' }),
  cancelDownload: (jobId) =>
    request(`/api/downloads/${jobId}`, { method: 'DELETE' }),
  setDownloadPriority: (jobId, priority) =>
    request(`/api/downloads/${jobId}/priority?priority=${priority}`, { method: 'PATCH' }),
  fetchAllChannelVideos: (channelId) =>
    request(`/api/subscriptions/channel/${channelId}/fetch-all`, { method: 'POST' }),
  // Dateien aller geladenen Videos samt Begleitdateien, Vollständigkeit des Katalogs
  getChannelDiagnosis: (channelId) =>
    request(`/api/subscriptions/channel/${channelId}/diagnosis`),
  resetAllErrors: () =>
    request('/api/subscriptions/reset-errors', { method: 'POST' }),
  resetChannelError: (channelId) =>
    request(`/api/subscriptions/channel/${channelId}/reset-error`, { method: 'POST' }),

  // Archive
  getArchives: () => request('/api/archives'),
  addArchive: (data) => request('/api/archives', { method: 'POST', body: JSON.stringify(data) }),
  removeArchive: (id) => request(`/api/archives/${id}`, { method: 'DELETE' }),
  scanArchive: (id) => request(`/api/archives/${id}/scan`, { method: 'POST' }),
  checkMounts: () => request('/api/archives/check/mounts'),

  // ── Musik ──
  musicOverview: () => request('/api/music/overview'),
  // source: statt der gewählten Quelle (alle | sammlung | videos)
  musicTracks: ({ sort = 'added', q = '', favorites = false, offset = 0, limit = 100, source = null } = {}) => {
    const params = new URLSearchParams({ sort, offset, limit });
    if (q) params.set('q', q);
    if (source) params.set('source', source);
    if (favorites) params.set('favorites', 'true');
    return request(`/api/music/tracks?${params}`);
  },
  // Zur Stelle: wo ein Titel in derselben Liste wie musicTracks steht ({ position } oder position null)
  musicTrackPosition: (id, { sort = 'added', q = '', favorites = false, source = null } = {}) => {
    const params = new URLSearchParams({ id, sort });
    if (q) params.set('q', q);
    if (source) params.set('source', source);
    if (favorites) params.set('favorites', 'true');
    return request(`/api/music/tracks/position?${params}`);
  },
  musicArtists: () => request('/api/music/artists'),
  musicAlbums: () => request('/api/music/albums'),
  musicChannels: () => request('/api/music/channels'),
  // Wiedergabelisten der Musik: Videos und Dateien der Sammlung gemischt
  musicPlaylists: () => request('/api/music/playlists'),
  musicCreatePlaylist: (name) => request('/api/music/playlists', { method: 'POST', body: JSON.stringify({ name }) }),
  musicAddToPlaylist: (id, ids) =>
    request(`/api/music/playlists/${id}/items`, { method: 'POST', body: JSON.stringify({ ids }) }),
  musicRemoveFromPlaylist: (id, itemId) => request(`/api/music/playlists/${id}/items/${itemId}`, { method: 'DELETE' }),
  musicOrderPlaylist: (id, ids) => request(`/api/music/playlists/${id}/items`, { method: 'PUT', body: JSON.stringify({ ids }) }),
  musicAudioInfo: (videoId) => request(`/api/music/audio-info/${videoId}`),
  // Eigene Musiksammlung (Dateien) - welche Art ein Titel ist, weiß utils/musicTrack.js
  musicCoverUrl: (id) => `${API_BASE}/api/music/cover/${id}`,
  musicFileStreamUrl: (id) => `${API_BASE}/api/music/files/${id}/stream`,
  musicFileDownloadUrl: (id) => `${API_BASE}/api/music/files/${id}/download`,
  musicFileLyrics: (id) => request(`/api/music/files/${id}/lyrics`),
  musicFilePlayed: (id) => request(`/api/music/files/${id}/played`, { method: 'POST' }),
  musicFileFavorite: (id, favorite) =>
    request(`/api/music/files/${id}/favorite`, { method: 'PUT', body: JSON.stringify({ favorite }) }),
  // Aus der ganzen Musik ausblenden (Minus-Knopf), gelöscht wird nichts; welcher Weg gilt, weiß utils/musicTrack.js
  musicFileHidden: (id, hidden) =>
    request(`/api/music/files/${id}/hidden`, { method: 'PUT', body: JSON.stringify({ hidden }) }),
  musicVideoHidden: (id, hidden) =>
    request(`/api/music/videos/${id}/hidden`, { method: 'PUT', body: JSON.stringify({ hidden }) }),
  // Bereich "Ausgeblendet": ausgeblendete Titel (Dateien und Videos) und ausgeschlossene Alben, zurückholen einzeln oder mehrere
  musicHidden: () => request('/api/music/hidden'),
  musicExclude: (source) => request('/api/music/exclusions', { method: 'POST', body: JSON.stringify({ source }) }),
  musicRestoreHidden: ({ tracks = [], albums = [] }) =>
    request('/api/music/hidden/restore', { method: 'POST', body: JSON.stringify({ tracks, albums }) }),
  // Hörbücher: feste Reihenfolge, Stand je Buch (Teil und Stelle)
  musicBooks: () => request('/api/music/books'),
  musicBookProgress: (key, fileId, position) =>
    request(`/api/music/books/${key}/progress`, { method: 'PUT', body: JSON.stringify({ file_id: fileId, position }) }),
  musicBookRestart: (key) => request(`/api/music/books/${key}/progress`, { method: 'DELETE' }),
  musicFilesScan: () => request('/api/music/files/scan', { method: 'POST' }),
  musicZipUrl: (source, format = 'original') => `${API_BASE}/api/music/export.zip?source=${encodeURIComponent(source)}&format=${format}`,
  musicPlay: (source, { shuffle = false, start = null } = {}) => {
    const params = new URLSearchParams({ source, shuffle });
    if (start) params.set('start', start);
    return request(`/api/music/play?${params}`);
  },

  // ── Eigene Videos: Sammlung einlesen und einordnen ──
  ownCollection: () => request('/api/own-videos/collection'),
  ownAddFolder: (path) => request('/api/own-videos/folders', { method: 'POST', body: JSON.stringify({ path }) }),
  ownScanFolder: (id) => request(`/api/own-videos/folders/${id}/scan`, { method: 'POST' }),
  ownPauseFolder: (id) => request(`/api/own-videos/folders/${id}/pause`, { method: 'POST' }),
  ownForgetFolder: (id) => request(`/api/own-videos/folders/${id}`, { method: 'DELETE' }),
  ownFiles: (folderId, { finding = '', q = '', offset = 0, limit = 50 } = {}) => {
    const params = new URLSearchParams({ offset, limit });
    if (finding) params.set('finding', finding);
    if (q) params.set('q', q);
    return request(`/api/own-videos/folders/${folderId}/files?${params}`);
  },
  ownFile: (id) => request(`/api/own-videos/files/${id}`),
  ownFileThumbUrl: (id) => `${API_BASE}/api/own-videos/files/${id}/thumbnail`,
  ownFileMediaUrl: (id) => `${API_BASE}/api/own-videos/files/${id}/media`,
  ownDelete: (id) => request(`/api/own-videos/files/${id}/delete`, { method: 'POST' }),
  ownAdopt: (id, videoId = null) =>
    request(`/api/own-videos/files/${id}/adopt`, { method: 'POST', body: JSON.stringify({ video_id: videoId }) }),
  ownAssign: (id, channelName, channelId = null, title = null) =>
    request(`/api/own-videos/files/${id}/own`, { method: 'POST',
      body: JSON.stringify({ channel_name: channelName, channel_id: channelId, title }) }),
  ownReplace: (id) => request(`/api/own-videos/files/${id}/replace`, { method: 'POST' }),
  ownSkip: (id) => request(`/api/own-videos/files/${id}/skip`, { method: 'POST' }),
  ownReopen: (id) => request(`/api/own-videos/files/${id}/reopen`, { method: 'POST' }),
  ownBulk: (folderId, action) =>
    request(`/api/own-videos/folders/${folderId}/bulk`, { method: 'POST', body: JSON.stringify({ action }) }),
  ownChannels: () => request('/api/own-videos/channels'),
  ownLookup: (q) => request(`/api/own-videos/lookup?q=${encodeURIComponent(q)}`),
  ownLibrary: (offset = 0, limit = 60) => request(`/api/own-videos/library?offset=${offset}&limit=${limit}`),
  searchRss: (q, channel = null) => {
    const params = new URLSearchParams({ q });
    if (channel) params.set('channel', channel);
    return request(`/api/subscriptions/feed-search?${params}`);
  },
  thumbnailFromFile: (videoId, position = null) =>
    request(`/api/video-repair/${videoId}/thumbnail-from-file${position === null ? '' : `?position=${position}`}`, { method: 'POST' }),
  metadataFromSource: (videoId) => request(`/api/video-repair/${videoId}/metadata-from-source`, { method: 'POST' }),
  autoEnrich: (videoId) => request(`/api/videos/${videoId}/auto-enrich`, { method: 'POST' }),
  saveNotes: (videoId, notes) => request(`/api/videos/${videoId}/notes`, { method: 'PUT', body: JSON.stringify({ notes }) }),
  thumbnailFromSource: (videoId) => request(`/api/video-repair/${videoId}/thumbnail-from-source`, { method: 'POST' }),

  // Like/Dislike (Return YouTube Dislike API)
  getVideoLikes: (videoId, force = false) => request(`/api/videos/${videoId}/likes?force=${force}`),
  getLikesBatch: (videoIds) => request('/api/videos/likes/batch', { method: 'POST', body: JSON.stringify(videoIds) }),

  // API Endpoints
  getApiEndpoints: () => request('/api/endpoints'),
  createApiEndpoint: (data) => request('/api/endpoints', { method: 'POST', body: JSON.stringify(data) }),
  updateApiEndpoint: (id, data) => request(`/api/endpoints/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteApiEndpoint: (id) => request(`/api/endpoints/${id}`, { method: 'DELETE' }),
  testApiEndpoint: (id) => request(`/api/endpoints/${id}/test`, { method: 'POST' }),

  // Backup
  backupCreate: () => request(`/api/backup/create?frontend_version=${FE_VERSION}`, { method: 'POST' }),
  backupList: () => request('/api/backup/list'),
  backupStats: () => request('/api/backup/stats'),
  backupDelete: (filename) => request(`/api/backup/delete/${encodeURIComponent(filename)}`, { method: 'DELETE' }),
  backupRestore: (filename) => request(`/api/backup/restore/${encodeURIComponent(filename)}`, { method: 'POST' }),
  backupDownloadUrl: (filename) => `${API_BASE}/api/backup/download/${encodeURIComponent(filename)}`,
  backupRestoreUpload: async (file) => {
    const form = new FormData();
    form.append('file', file);
    const res = await fetch(`${API_BASE}/api/backup/restore-upload`, { method: 'POST', body: form });
    if (!res.ok) { const e = await res.json().catch(() => ({})); throw new Error(e.detail || res.statusText); }
    return res.json();
  },

  // ─── Random Video (Sidebar-Vorschlag) ───
  getRandomVideo: (exclude = null, pool = 'all') => {
    const params = new URLSearchParams();
    if (exclude) params.set('exclude', exclude);
    if (pool && pool !== 'all') params.set('pool', pool);
    const qs = params.toString();
    return request(`/api/videos/random${qs ? `?${qs}` : ''}`);
  },

  // ─── (Batch-Queue entfernt v1.6.16) ───
};

// WebSocket für ALLE Job-/Aktivitäts-Updates
export function createActivitySocket(onMessage) {
  const wsUrl = wsBaseUrl() + '/api/jobs/ws';
  let ws = null;
  let reconnectTimer = null;
  let pingTimer = null;

  function connect() {
    ws = new WebSocket(wsUrl);
    ws.onopen = () => {
      pingTimer = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) ws.send('ping');
      }, 25000);
    };
    ws.onmessage = (e) => {
      if (e.data === 'pong') return;
      try {
        onMessage(JSON.parse(e.data));
      } catch {}
    };
    ws.onclose = () => {
      clearInterval(pingTimer);
      reconnectTimer = setTimeout(connect, 3000);
    };
    ws.onerror = () => ws.close();
  }

  connect();

  return {
    close() {
      clearTimeout(reconnectTimer);
      clearInterval(pingTimer);
      if (ws) ws.close();
    },
  };
}
