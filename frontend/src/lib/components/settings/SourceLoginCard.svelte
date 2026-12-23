<!--
  Anmeldedaten der Quelle (cookies.txt), Einstellungen, Tab Downloads.
-->
<script>
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';

  let { confirm } = $props();   // ConfirmDialog.ask

  let cookies = $state(null);
  let cookiesBusy = $state(false);
  $effect(() => { api.getCookiesStatus().then(s => cookies = s).catch(() => {}); });

  async function uploadCookies(e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    cookiesBusy = true;
    try { cookies = await api.uploadCookies(file); toast.success('Anmeldedaten übernommen'); }
    catch (err) { toast.error(err.message); }
    cookiesBusy = false;
  }

  async function deleteCookies() {
    if (!await confirm('Anmeldedaten entfernen?', 'Die hinterlegte cookies.txt wird gelöscht.', { confirmLabel: 'Entfernen' })) return;
    cookiesBusy = true;
    try { await api.deleteCookies(); cookies = { present: false }; toast.info('Anmeldedaten entfernt'); }
    catch (err) { toast.error(err.message); }
    cookiesBusy = false;
  }
</script>

<section class="tv-karte">
  <h3><i class="fa-solid fa-key"></i> Anmeldedaten der Quelle <span class="tv-schwach tv-klein">wahlweise</span></h3>
  <p class="tv-leise tv-klein">Eine angemeldete Sitzung (cookies.txt im Netscape-Format) hilft, wenn die Quelle hartnäckig sperrt.</p>
  <div class="zeile">
    {#if cookies?.present}
      <span class="tv-zustand fertig"><i class="fa-solid fa-check"></i> hinterlegt, <span class="zahl">{cookies.cookie_count || 0}</span> Einträge</span>
      <label class="tv-knopf klein"><i class="fa-solid fa-upload"></i> Ersetzen
        <input type="file" accept=".txt" onchange={uploadCookies} hidden /></label>
      <button class="tv-knopf klein gefahr" onclick={deleteCookies} disabled={cookiesBusy}><i class="fa-solid fa-trash-can"></i> Entfernen</button>
    {:else}
      <span class="tv-zustand">nicht hinterlegt</span>
      <label class="tv-knopf klein"><i class="fa-solid {cookiesBusy ? 'fa-spinner fa-spin' : 'fa-upload'}"></i> cookies.txt hochladen
        <input type="file" accept=".txt" onchange={uploadCookies} hidden /></label>
    {/if}
  </div>
</section>

<style>
  .zeile { display: flex; align-items: center; gap: var(--tv-a3); flex-wrap: wrap; }
</style>
