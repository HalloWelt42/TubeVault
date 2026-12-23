<!--
  TubeVault - Videokachel: Aufbau und Gestaltung (mockups/stil.css: .kachel)

  Bild mit dünner Kante, darunter Titel und eine Zeile Angaben. Was darauf
  steht, bringt der Aufrufer mit: VideoCard (Bestand) und FeedCard (Einträge
  der Abos).

    marks    Marken oben links auf dem Bild: <span class="art short|live|vertont|info|erfolg">
    actions  Knöpfe beim Überfahren (HoverActionBtn)
    meta     Zeile unter dem Titel; der Kanal als class="kanal"
    seen     gesehener Anteil 0..1
-->
<script>
  import { formatDuration } from '../../utils/format.js';
  import HoverActionOverlay from '../common/HoverActionOverlay.svelte';

  let { image, title, duration = null, seen = 0, onopen, marks = null, actions = null, meta = null } = $props();

  function onKeydown(e) {
    // Enter/Leertaste auf der Kachel (nicht auf inneren Knöpfen) öffnet das Video
    if ((e.key === 'Enter' || e.key === ' ') && e.target === e.currentTarget) {
      e.preventDefault();
      onopen();
    }
  }
</script>

<!-- role="button" statt <button>, damit innere Knöpfe (Kanal) valide bleiben;
     .card-wrap und .video-card tragen die Überfahr-Aktionen (global.css) -->
<div class="card-wrap kachel video-card" role="button" tabindex="0" onclick={onopen} onkeydown={onKeydown}>
  <div class="bild">
    <img src={image} alt="" loading="lazy" onerror={(e) => e.target.style.visibility = 'hidden'} />
    <div class="arten">{@render marks?.()}</div>
    {#if duration !== null}<span class="dauer zahl">{formatDuration(duration)}</span>{/if}
    {#if seen}
      <div class="gesehen" title="Zu {Math.round(seen * 100)} % gesehen"><b style:width="{seen * 100}%"></b></div>
    {/if}
    {#if actions}<HoverActionOverlay>{@render actions()}</HoverActionOverlay>{/if}
  </div>

  <div class="text">
    <h3 class="titel">{title}</h3>
    <div class="meta">{@render meta?.()}</div>
  </div>
</div>

<style>
  .kachel { display: flex; flex-direction: column; gap: var(--tv-a2); cursor: pointer; color: var(--tv-text); position: relative; }
  .kachel:focus-visible { outline: 2px solid var(--tv-akzent); outline-offset: 4px; }

  .bild {
    position: relative; aspect-ratio: 16 / 9; overflow: hidden; background: var(--tv-mulde);
    border-radius: var(--tv-ecke); outline: 1px solid var(--tv-rand); outline-offset: -1px;
  }
  .bild img { width: 100%; height: 100%; object-fit: cover; display: block; transition: transform 300ms ease; }
  .kachel:hover .bild img { transform: scale(1.04); }

  .arten { position: absolute; left: 8px; top: 8px; display: flex; flex-wrap: wrap; gap: 4px; z-index: 1; }
  .kachel :global(.art) {
    display: inline-flex; align-items: center; gap: 5px; height: var(--tv-hoehe-klein); padding: 0 8px;
    font-size: var(--tv-gr-marke); font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase;
    border-radius: var(--tv-ecke-klein); background: var(--tv-schleier); color: var(--tv-text);
  }
  .kachel :global(.art.short) { color: var(--tv-art-short); }
  .kachel :global(.art.live) { color: var(--tv-art-live); }
  .kachel :global(.art.info) { color: var(--tv-info); }
  .kachel :global(.art.erfolg) { color: var(--tv-erfolg); }
  .kachel :global(.art.vertont) { color: var(--tv-art-vertont); text-transform: none; letter-spacing: 0; }
  .kachel :global(.art.status-error) { color: var(--tv-gefahr); }
  .kachel :global(.art.status-pending), .kachel :global(.art.status-downloading) { color: var(--tv-info); }

  .dauer {
    position: absolute; right: 8px; bottom: 8px; z-index: 1;
    height: 24px; padding: 0 7px; display: flex; align-items: center;
    background: var(--tv-schleier); border-radius: var(--tv-ecke-klein);
    font-size: var(--tv-gr-marke); font-weight: 600;
  }
  .gesehen { position: absolute; left: 0; right: 0; bottom: 0; height: 4px; background: rgba(0, 0, 0, 0.5); z-index: 1; }
  .gesehen b { display: block; height: 100%; background: var(--tv-akzent); }

  .text { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .titel {
    margin: 0; font-size: var(--tv-gr-text); font-weight: 600; line-height: 1.3;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }
  .kachel:hover .titel { color: var(--tv-akzent); }
  .meta {
    display: flex; flex-wrap: wrap; align-items: center; gap: 2px 10px;
    font-size: var(--tv-gr-klein); color: var(--tv-text-2);
  }
  .meta :global(.kanal) {
    background: none; border: none; padding: 0; font: inherit; text-align: left;
    color: var(--tv-text); font-weight: 500; cursor: pointer;
  }
  .meta :global(button.kanal:hover) { color: var(--tv-akzent); text-decoration: underline; }
</style>
