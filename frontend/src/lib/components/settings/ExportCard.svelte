<!--
  Listen zum Mitnehmen (Einstellungen, Tab Sicherung): Videos, Abos und
  Playlists als Datei, dazu früher erzeugte Dateien.
-->
<script>
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { formatSize } from '../../utils/format.js';

  const LISTS = [
    { label: 'Videos (CSV)', path: '/api/exports/videos/csv' },
    { label: 'Videos (JSON)', path: '/api/exports/videos/json' },
    { label: 'Abos (CSV)', path: '/api/exports/subscriptions/csv' },
    { label: 'Playlists (JSON)', path: '/api/exports/playlists/json' },
  ];

  let files = $state([]);
  $effect(() => { api.getExports().then((r) => files = Array.isArray(r) ? r : (r.exports || [])).catch(() => {}); });

  async function remove(file) {
    try { await api.deleteExport(file.name); files = files.filter((f) => f.name !== file.name); toast.info('Export gelöscht'); }
    catch (e) { toast.error(e.message); }
  }
</script>

<section class="tv-karte">
  <h3><i class="fa-solid fa-file-export"></i> Export</h3>
  <div class="listen">
    {#each LISTS as list (list.path)}
      <a class="tv-knopf klein" href="{api.baseUrl}{list.path}" target="_blank" rel="noopener"><i class="fa-solid fa-download"></i> {list.label}</a>
    {/each}
  </div>
  {#each files as file (file.name)}
    <div class="datei">
      <span class="name">{file.name}</span>
      <span class="zahl tv-schwach">{formatSize(file.size)}</span>
      <button class="tv-knopf ohne symbol klein gefahr" onclick={() => remove(file)} title="Löschen"><i class="fa-solid fa-trash-can"></i></button>
    </div>
  {/each}
</section>

<style>
  .listen { display: flex; flex-wrap: wrap; gap: var(--tv-a2); }
  .datei { display: grid; grid-template-columns: minmax(0, 1fr) 100px auto; align-items: center; gap: var(--tv-a3); margin-top: var(--tv-a2); }
  .datei .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .datei .zahl { text-align: right; }
</style>
