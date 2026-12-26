<!--
  Statistik (Einstellungen, Tab Statistik): Kennzahlen des Bestands und
  Belegung der Laufwerke und Ordner. Laufende Arbeiten zeigt die Aktivitätenleiste.
-->
<script>
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { formatDateRelative, formatSize } from '../../utils/format.js';

  const FOLDERS = { videos: 'Videos', audio: 'Ton', subtitles: 'Untertitel', thumbnails: 'Vorschaubilder', avatars: 'Kanalbilder', temp: 'Zwischenablage' };

  let stats = $state(null);
  let storage = $state(null);
  let failed = $state(false);

  $effect(() => {
    Promise.all([api.getStats(), api.getStorage()])
      .then(([s, st]) => { stats = s; storage = st; })
      .catch((e) => { failed = true; toast.error(e.message); });
  });

  const number = (n) => (n || 0).toLocaleString('de-DE');
  let disks = $derived.by(() => {
    if (!storage?.disk) return [];
    if (!storage.storage_split) return [{ label: 'Laufwerk', ...storage.disk }];
    return [{ ...storage.disk_media, label: 'Videos und Ton' }, { ...storage.disk_meta, label: 'Datenbank und Bilder' }];
  });
  let folders = $derived(Object.entries(storage?.directories || {})
    .map(([key, dir]) => ({ label: FOLDERS[key] || key, size: dir.size ?? null }))
    .sort((a, b) => (b.size || 0) - (a.size || 0)));
</script>

{#if failed}
  <div class="tv-leer">Statistik nicht abrufbar.</div>
{:else if !stats || !storage}
  <div class="tv-leer"><i class="fa-solid fa-spinner fa-spin"></i> Lädt ...</div>
{:else}
  <div class="tv-kennzahlen zahlen">
    <div class="tv-kennzahl"><b>{number(stats.total_videos)}</b><span>Videos</span></div>
    <div class="tv-kennzahl"><b>{number(stats.total_subscriptions)}</b><span>Kanäle</span></div>
    <div class="tv-kennzahl"><b>{formatSize(stats.total_size_bytes)}</b><span>Belegt</span></div>
    <div class="tv-kennzahl"><b>{formatSize(stats.db_size_bytes)}</b><span>Datenbank</span></div>
  </div>

  <section class="tv-karte">
    <h3><i class="fa-solid fa-hard-drive"></i> Speicherplatz</h3>
    {#each disks as disk (disk.label)}
      <div class="laufwerk">
        <span class="name">{disk.label}</span>
        <div class="balken" title="{formatSize(disk.total - disk.free)} von {formatSize(disk.total)} belegt"><b style:width="{disk.percent}%"></b></div>
        <span class="zahl">{formatSize(disk.free)} frei</span>
        <span class="zahl tv-schwach">von {formatSize(disk.total)}</span>
      </div>
    {/each}
  </section>

  <section class="tv-karte">
    <h3><i class="fa-solid fa-folder-tree"></i> Ordner</h3>
    {#each folders as folder (folder.label)}
      <div class="ordner"><span class="name">{folder.label}</span>
        <span class="zahl">{folder.size === null ? 'wird gemessen' : formatSize(folder.size)}</span></div>
    {/each}
    <p class="tv-schwach tv-klein">
      {#if storage.measuring}Ordner werden gerade gemessen.{:else if storage.measured_at}Gemessen {formatDateRelative(storage.measured_at)}{/if}</p>
  </section>
{/if}

<style>
  .zahlen { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); margin-bottom: var(--tv-a4); }
  .laufwerk { display: grid; grid-template-columns: 170px minmax(60px, 1fr) 110px 100px; align-items: center; gap: var(--tv-a3); min-height: 36px; }
  .ordner { display: grid; grid-template-columns: minmax(0, 1fr) 130px; align-items: center; min-height: 34px; border-top: 1px solid var(--tv-rand); }
  h3 + .ordner { border-top: 0; }
  .name { font-weight: 600; }
  .zahl { text-align: right; white-space: nowrap; }
  .balken { height: 10px; border-radius: 3px; background: var(--tv-mulde); overflow: hidden; }
  .balken b { display: block; height: 100%; background: var(--tv-akzent); }
  p { margin: var(--tv-a2) 0 0; }
</style>
