<!--
  TubeVault - Aufklappliste der Filterleiste (TV-4, TV-10)

  Knopf mit Namen und gewähltem Wert ("Kanal", "Kanal Klangarchiv"), darunter
  die Auswahl. Gewähltes ist hervorgehoben. Schließt sich bei
  einem Klick daneben und mit Escape; damit ist immer nur eine Liste offen.
  Reicht der Platz nach rechts nicht, rückt die Auswahl so weit nach links, dass
  sie im Fenster bleibt.

  Parameter:
    label     Name des Filters ("Kanal")
    icon      Symbol anstelle des Namens; er steht dann im Titel
    value     gewählter Wert; leer: nichts gewählt, es steht nur der Name da
    active    hervorheben; ohne Angabe, sobald ein Wert da ist
    title     Erklärung beim Darüberfahren
    wide      breitere Auswahl
    children  Inhalt der Auswahl; bekommt close() für Listen mit nur einer Wahl
-->
<script>
  import { clickedInside } from '../../utils/clickOutside.js';

  let { label, icon = '', value = '', active = !!value, title = undefined, wide = false, children } = $props();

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
  <button class="tv-chip trigger" class:aktiv={active} aria-expanded={open} title={title ?? (icon ? label : undefined)} aria-label={icon ? `${label}: ${value}` : undefined} onclick={() => open = !open}>
    {#if icon}<i class={icon}></i>{:else}<span class="name">{label}</span>{/if}{#if value}{' '}<b>{value}</b>{/if}
    <i class="fa-solid fa-chevron-down arrow" class:open></i>
  </button>
  {#if open}
    <div class="panel" class:wide use:keepInWindow>{@render children(close)}</div>
  {/if}
</div>

<style>
  .wrap { position: relative; }
  .trigger b { max-width: 180px; overflow: hidden; text-overflow: ellipsis; font-weight: 600; color: var(--tv-text); }
  .trigger.aktiv .name { color: var(--tv-text-2); }
  .trigger.aktiv b { color: inherit; }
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
