<!--
  TubeVault - Aufklappliste der Filterleiste (TV-4)

  Knopf mit der gewählten Beschriftung, darunter die Auswahl. Schließt sich bei
  einem Klick daneben und mit Escape; damit ist immer nur eine Liste offen.
  Reicht der Platz nach rechts nicht, rückt die Auswahl so weit nach links, dass
  sie im Fenster bleibt.

  Parameter:
    text      Beschriftung des Knopfs ("Alle Kanäle", "2 ausgewählt")
    wide      breitere Auswahl
    children  Inhalt der Auswahl; bekommt close() für Listen mit nur einer Wahl
-->
<script>
  import { clickedInside } from '../../utils/clickOutside.js';

  let { text, wide = false, children } = $props();

  let open = $state(false);
  let root = $state(null);

  const EDGE = 12;   // Abstand zum Fensterrand in Pixeln

  function keepInWindow(panel) {
    const place = () => {
      panel.style.left = '0px';
      const over = panel.getBoundingClientRect().right - (document.documentElement.clientWidth - EDGE);
      if (over > 0) panel.style.left = `${-over}px`;
    };
    place();
    window.addEventListener('resize', place);
    return { destroy: () => window.removeEventListener('resize', place) };
  }

  function close() { open = false; }
  function closeOutside(e) { if (open && !clickedInside(e, root)) open = false; }
  function closeOnEscape(e) {
    if (e.key !== 'Escape' || !open) return;
    e.stopPropagation();
    open = false;
  }
</script>

<svelte:document onclick={closeOutside} />

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="wrap" bind:this={root} onkeydown={closeOnEscape}>
  <button class="trigger" aria-expanded={open} onclick={() => open = !open}>
    {text}
    <i class="fa-solid fa-chevron-down arrow" class:open></i>
  </button>
  {#if open}
    <div class="panel" class:wide use:keepInWindow>{@render children(close)}</div>
  {/if}
</div>

<style>
  .wrap { position: relative; }
  .trigger {
    display: inline-flex; align-items: center; gap: 7px; height: 34px; padding: 0 var(--tv-a3);
    background: var(--tv-karte); border: 1px solid var(--tv-rand); border-radius: var(--tv-ecke);
    color: var(--tv-text-2); font: inherit; font-size: var(--tv-gr-klein); font-weight: 500;
    cursor: pointer; white-space: nowrap;
    transition: color var(--tv-schnell), border-color var(--tv-schnell), background var(--tv-schnell);
  }
  .trigger:hover { color: var(--tv-text); border-color: var(--tv-rand-stark); }
  .arrow { font-size: 12px; transition: transform var(--tv-schnell); }
  .arrow.open { transform: rotate(180deg); }
  .panel {
    position: absolute; top: calc(100% + 4px); left: 0; z-index: 100;
    min-width: 260px; max-width: 360px; padding: var(--tv-a2);
    background: var(--tv-karte); border: 1px solid var(--tv-rand-stark);
    border-radius: var(--tv-ecke); box-shadow: var(--tv-schatten);
  }
  .panel.wide { min-width: 300px; max-width: 420px; }
</style>
