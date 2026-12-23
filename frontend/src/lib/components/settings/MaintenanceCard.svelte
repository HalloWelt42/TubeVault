<!--
  Wartung (Einstellungen, Tab Wartung): Datenbank bereinigen mit Protokoll,
  Zwischenablage leeren, Videos für Telefone umpacken, alle Einstellungen
  zurücksetzen.
-->
<script>
  import { api } from '../../api/client.js';
  import { toast } from '../../stores/notifications.js';
  import { countText, formatSize } from '../../utils/format.js';

  let { confirm, onReset = () => {} } = $props();   // confirm: ConfirmDialog.ask

  let cleaning = $state(false);
  let protocol = $state(null);
  let cleaningTemp = $state(false);

  let repack = $state(null);          // { candidates, size_bytes }: Videos in mkv oder webm
  let repacking = $state(false);

  $effect(() => { api.getRepackPreview().then(r => repack = r).catch(() => {}); });

  const videosText = (count) => countText(count, 'Video', 'Videos');

  async function repackAll() {
    if (!await confirm('Für Telefone umpacken?',
      `${videosText(repack.candidates)} in mkv oder webm werden geprüft. Steckt H.264 drin, entsteht ohne Neukodieren `
      + 'eine mp4-Fassung neben dem Original; das Original bleibt. AV1 und VP9 bleiben liegen und lassen sich '
      + 'beim Abspielen einzeln umwandeln.', { confirmLabel: 'Umpacken', danger: false })) return;
    repacking = true;
    try {
      await api.repackAll();
      toast.success('Umpacken läuft, Fortschritt unter Aktivitäten');
      repack = await api.getRepackPreview();
    }
    catch (e) { toast.error(e.message); }
    repacking = false;
  }

  async function fullCleanup() {
    cleaning = true;
    protocol = null;
    try {
      protocol = await api.cleanupFull();
      toast.success(`Bereinigt: ${protocol.totals.cleaned} Einträge, ${protocol.totals.freed_human} frei`);
    } catch (e) { toast.error(e.message); }
    cleaning = false;
  }

  async function cleanupTemp() {
    cleaningTemp = true;
    try { toast.success(`${(await api.cleanupTemp()).freed_human || '0 B'} freigegeben`); }
    catch (e) { toast.error(e.message); }
    cleaningTemp = false;
  }

  async function resetAll() {
    if (!await confirm('Alle Einstellungen zurücksetzen?', 'Alle Werte gehen auf ihren Standard.', { confirmLabel: 'Zurücksetzen' })) return;
    try { await api.resetSettings(); toast.success('Zurückgesetzt'); onReset(); }
    catch (e) { toast.error(e.message); }
  }
</script>

<section class="tv-karte">
  <h3><i class="fa-solid fa-broom"></i> Bereinigen und zurücksetzen</h3>
  <div class="zeile">
    <button class="tv-knopf klein" onclick={fullCleanup} disabled={cleaning}>
      <i class="fa-solid {cleaning ? 'fa-spinner fa-spin' : 'fa-broom'}"></i> {cleaning ? 'Bereinigt ...' : 'Datenbank bereinigen'}</button>
    <span class="tv-schwach tv-klein">Einträge ohne Datei, verwaiste Zuordnungen, alte Aufträge, Zwischenablage, Verdichten</span>
  </div>
  <div class="zeile">
    <button class="tv-knopf klein" onclick={cleanupTemp} disabled={cleaningTemp}>
      <i class="fa-solid {cleaningTemp ? 'fa-spinner fa-spin' : 'fa-eraser'}"></i> Zwischenablage leeren</button>
    <span class="tv-schwach tv-klein">Reste abgebrochener Downloads</span>
  </div>
  {#if repack?.candidates}
    <div class="zeile">
      <button class="tv-knopf klein" onclick={repackAll} disabled={repacking}>
        <i class="fa-solid {repacking ? 'fa-spinner fa-spin' : 'fa-mobile-screen'}"></i> Für Telefone umpacken</button>
      <span class="tv-schwach tv-klein"><span class="zahl">{videosText(repack.candidates)}</span> in mkv oder webm
        (<span class="zahl">{formatSize(repack.size_bytes)}</span>), die manche Telefone nicht abspielen</span>
    </div>
  {/if}
  {#if protocol}
    <div class="protokoll">
      <div class="tv-etikett">Protokoll · <span class="zahl">{protocol.totals.cleaned} bereinigt, {protocol.totals.freed_human} frei</span></div>
      {#each protocol.protocol as step}
        <div class="schritt tv-klein" class:wirkung={step.count > 0 || step.freed > 0}>
          <i class="fa-solid {step.count > 0 || step.freed > 0 ? 'fa-check' : 'fa-minus'}"></i> {step.detail}</div>
      {/each}
    </div>
  {/if}
  <div class="zeile gefahrzone">
    <button class="tv-knopf klein gefahr" onclick={resetAll}><i class="fa-solid fa-rotate-left"></i> Alle Einstellungen zurücksetzen</button>
  </div>
</section>

<style>
  .zeile { display: flex; align-items: center; gap: var(--tv-a2); flex-wrap: wrap; margin-top: var(--tv-a2); }
  .protokoll { margin-top: var(--tv-a3); }
  .schritt { padding: 2px 0; color: var(--tv-text-3); }
  .schritt.wirkung { color: var(--tv-text); }
  .schritt.wirkung i { color: var(--tv-erfolg); }
  .gefahrzone { margin-top: var(--tv-a4); padding-top: var(--tv-a3); border-top: 1px solid var(--tv-rand); }
</style>
