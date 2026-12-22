<!--
  TubeVault - Kachel mit Auswahlhaken: Haken oben rechts auf dem Bild,
  gewählte Kachel umrandet. Umschließt VideoCard oder FeedCard.
-->
<script>
  let { selecting = false, selected = false, ontoggle, children } = $props();
</script>

<div class="auswahl" class:gewaehlt={selected}>
  {#if selecting}
    <button class="haken" onclick={ontoggle} title={selected ? 'Abwählen' : 'Auswählen'} aria-pressed={selected}>
      <i class="fa-{selected ? 'solid fa-square-check' : 'regular fa-square'}"></i>
    </button>
  {/if}
  {@render children()}
</div>

<style>
  .auswahl { position: relative; min-width: 0; }
  .haken {
    position: absolute; top: 8px; right: 8px; z-index: 4;
    width: 34px; height: 34px; display: grid; place-items: center;
    background: var(--tv-schleier); border: none; border-radius: var(--tv-ecke);
    color: var(--tv-text); font-size: 18px; cursor: pointer;
  }
  .gewaehlt .haken { color: var(--tv-akzent); }
  .gewaehlt :global(.bild) { outline: 2px solid var(--tv-akzent); outline-offset: -2px; }
</style>
