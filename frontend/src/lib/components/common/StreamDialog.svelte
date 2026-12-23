<!--
  TubeVault – StreamDialog v1.5.83
  Download-Optionen: links das Bild, rechts der Ton. Steckt der Ton schon im
  gewählten Bild, ist rechts nichts zu wählen.
  © HalloWelt42 – Private Nutzung
-->
<script>
  import Dialog from './Dialog.svelte';
  import { formatSize, streamUnavailableLabel } from '../../utils/format.js';

  let {
    dialog = null,
    showAudioOnly = true,
    forceAudioOnly = false,
    onclose = () => {},
    ondownload = () => {},
  } = $props();

  let videos = $derived(dialog?.videoStreams || []);
  let audios = $derived(dialog?.audioStreams || []);
  let video = $derived(videos.find((s) => s.itag === dialog.selectedVideoItag) || null);
  let audio = $derived(audios.find((s) => s.itag === dialog.selectedAudioItag) || null);
  let withSound = $derived(!!video?.is_progressive);
  let nothing = $derived(!!dialog && !dialog.loading && !videos.length && !audios.length);
  let blocked = $derived(!dialog || dialog.loading || (!forceAudioOnly && !video));   // beim Abfragen stehen die Tasten schon da, nur gesperrt
  let captions = $derived((dialog?.captions || []).map((c) => c.name || c.code).join(', '));

  // Was geladen wird, in einer Zeile: "1080p (82,3 MB) mit Ton 128kbps (4,1 MB)"
  let summary = $derived.by(() => {
    const named = (s) => `${s.quality}${s.file_size ? ` (${formatSize(s.file_size)})` : ''}`;
    if (forceAudioOnly) return audio ? `Nur Ton, ${named(audio)}` : 'Nur Ton, beste Qualität';
    if (!video) return 'Kein Bild gewählt';
    if (withSound) return `${named(video)}, Ton enthalten`;
    if (audio) return `${named(video)} mit Ton ${named(audio)}`;
    return dialog.mergeAudio ? `${named(video)} mit bestem Ton` : `${named(video)} ohne Ton`;
  });

  function chooseVideo(stream) {
    dialog.selectedVideoItag = stream.itag;
    if (stream.is_progressive) dialog.selectedAudioItag = null;
  }

  function chooseAudio(itag, merge = true) {
    dialog.selectedAudioItag = itag;
    dialog.mergeAudio = merge;
  }

  function download(priority) {
    ondownload(forceAudioOnly
      ? { audioItag: dialog.selectedAudioItag, audioOnly: true, priority }
      : { itag: dialog.selectedVideoItag, audioItag: dialog.selectedAudioItag, mergeAudio: dialog.mergeAudio ?? true, priority });
  }
</script>

{#snippet option(name, chosen, choose, label, detail = '', size = null)}
  <label class="wahl" class:an={chosen}>
    <input type="radio" {name} checked={chosen} onchange={choose} />
    <span class="guete">{label}</span>
    <span class="kennung">{detail}</span>
    <span class="umfang">{size ? formatSize(size) : ''}</span>
  </label>
{/snippet}

{#if dialog}
  <Dialog title="Download-Optionen" icon="fa-download" size={forceAudioOnly || nothing ? 'mittel' : 'gross'} {onclose}
          foot={nothing ? null : tasten}>
    {#if dialog.title}<p class="titel" title={dialog.title}>{dialog.title}</p>{/if}

    {#if dialog.loading}
      <div class="lage"><i class="fa-solid fa-spinner fa-spin"></i> Verfügbare Qualitäten werden abgefragt ...</div>
    {:else if nothing}
      <div class="lage nur"><i class="fa-solid fa-circle-exclamation"></i>
        <span><b>{streamUnavailableLabel(dialog.unavailableReason)}</b><br />Dieses Video lässt sich nicht herunterladen.</span></div>
    {:else}
      {#if dialog.alreadyDownloaded}
        <p class="schon"><i class="fa-solid fa-circle-info"></i> Liegt schon in der Bibliothek.</p>
      {/if}
      <div class="spalten" class:eine={forceAudioOnly}>
        {#if !forceAudioOnly}
          <section aria-label="Bild">
            <h4>Bild</h4>
            <div class="liste-wahl">
              {#each videos as s (s.itag)}
                {@render option('sd-bild', dialog.selectedVideoItag === s.itag, () => chooseVideo(s), s.quality,
                                [s.codec, s.fps > 30 ? `${s.fps} fps` : '', s.is_progressive ? 'mit Ton' : ''].filter(Boolean).join(' · '), s.file_size)}
              {:else}<p class="nichts">Kein Bild verfügbar</p>{/each}
            </div>
          </section>
        {/if}
        <section aria-label="Ton">
          <h4>Ton</h4>
          <div class="liste-wahl">
            {#if withSound && !forceAudioOnly}
              <p class="nichts">Der Ton steckt schon im gewählten Bild.</p>
            {:else}
              {#if !forceAudioOnly}
                {@render option('sd-ton', !audio && dialog.mergeAudio !== false, () => chooseAudio(null), 'Automatisch', 'beste Qualität')}
              {/if}
              {#each audios as s (s.itag)}
                {@render option('sd-ton', dialog.selectedAudioItag === s.itag, () => chooseAudio(s.itag), s.quality, s.codec, s.file_size)}
              {/each}
              {#if !forceAudioOnly}
                {@render option('sd-ton', !audio && dialog.mergeAudio === false, () => chooseAudio(null, false), 'Ohne Ton')}
              {/if}
            {/if}
          </div>
        </section>
      </div>
      <p class="ergebnis"><span>Lädt</span> {summary}</p>
      {#if captions}<p class="ergebnis"><span>Untertitel</span> {captions}</p>{/if}
    {/if}
  </Dialog>
{/if}

{#snippet tasten()}
  <button class="tv-knopf ohne" onclick={onclose}>Abbrechen</button>
  {#if showAudioOnly && !forceAudioOnly}
    <button class="tv-knopf" onclick={() => ondownload({ audioOnly: true, priority: 0 })} disabled={dialog?.loading}><i class="fa-solid fa-music"></i> Nur Ton</button>
  {/if}
  <button class="tv-knopf" onclick={() => download(0)} disabled={blocked}><i class="fa-solid fa-list"></i> In die Warteschlange</button>
  <button class="tv-knopf haupt" onclick={() => download(10)} disabled={blocked}><i class="fa-solid fa-bolt"></i> Sofort laden</button>
{/snippet}

<style>
  p { margin: 0; }
  .titel { margin-bottom: var(--tv-a3); font-size: var(--tv-gr-klein); color: var(--tv-text-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .lage { min-height: 330px; display: flex; align-items: center; justify-content: center; gap: var(--tv-a3); color: var(--tv-text-2); font-size: var(--tv-gr-klein); line-height: 1.5; }
  .lage.nur { min-height: 110px; }
  .schon { margin-bottom: var(--tv-a3); font-size: var(--tv-gr-klein); color: var(--tv-text-2); }
  .schon i { color: var(--tv-info); }
  .spalten { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--tv-a4); }
  .spalten.eine { grid-template-columns: minmax(0, 1fr); }
  section { min-width: 0; }
  h4 { margin: 0 0 var(--tv-a1); font-size: var(--tv-gr-klein); color: var(--tv-text-2); }
  .liste-wahl { height: 252px; padding: 4px; overflow-y: auto; background: var(--tv-mulde); border-radius: var(--tv-ecke); }
  .eine .liste-wahl { height: auto; max-height: 252px; }
  .wahl { display: grid; grid-template-columns: 18px minmax(64px, auto) minmax(0, 1fr) auto; align-items: center; gap: var(--tv-a2);
          min-height: var(--tv-hoehe); padding: 0 var(--tv-a2); border-radius: var(--tv-ecke); font-size: var(--tv-gr-klein); color: var(--tv-text); cursor: pointer; }
  .wahl:hover { background: rgba(var(--tv-akzent-rgb), 0.08); }
  .wahl.an { background: rgba(var(--tv-akzent-rgb), 0.18); }
  .wahl input { margin: 0; accent-color: var(--tv-akzent); }
  .guete { font-weight: 600; white-space: nowrap; }
  .kennung { color: var(--tv-text-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .umfang { font-family: var(--tv-schrift-zahl); font-variant-numeric: tabular-nums; color: var(--tv-text-2); white-space: nowrap; }
  .nichts { padding: var(--tv-a2); font-size: var(--tv-gr-klein); color: var(--tv-text-2); }
  .ergebnis { margin-top: var(--tv-a2); display: grid; grid-template-columns: 78px minmax(0, 1fr); font-size: var(--tv-gr-klein); color: var(--tv-text); }
  .ergebnis span { color: var(--tv-text-2); }
  @media (max-width: 620px) {
    .spalten { grid-template-columns: minmax(0, 1fr); }
    .liste-wahl { height: auto; max-height: 190px; }
  }
</style>
