<!--
  TubeVault - Fenster über der Seite
  Der eine Rahmen für alle Dialoge: Kopf mit Titel, Inhalt, der bei Bedarf
  rollt, und Fuß mit den Tasten. Kopf und Fuß bleiben immer sichtbar.

  Usage:
    {#if offen}
      <Dialog title="Nachvertonen" icon="fa-language" onclose={close}>
        ...Inhalt...
        {#snippet foot()}
          <button class="tv-knopf ohne" onclick={close}>Abbrechen</button>
          <button class="tv-knopf haupt" onclick={submit}>Vormerken</button>
        {/snippet}
      </Dialog>
    {/if}

  size:  klein (Rückfrage), mittel (Formular), gross (Liste, zwei Spalten)
  fixed: feste Höhe für Listen, die sich beim Suchen ändern - nichts springt
  tone:  gefahr färbt das Symbol im Kopf
  Den ersten Fokus bekommt das Element mit data-fokus, sonst das erste
  Eingabefeld (nicht am Finger, dort ginge die Tastatur auf), sonst das Fenster.
-->
<script>
  import { toBody } from '../../utils/toBody.js';

  let { title, icon = '', tone = '', size = 'mittel', fixed = false, closable = true, onclose, children, foot = null } = $props();

  const FOCUSABLE = 'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled)';
  const FIELD = 'input:not([type="radio"]):not([type="checkbox"]):not(:disabled), select:not(:disabled), textarea:not(:disabled)';

  let panel = $state(null);
  let pressedOutside = false;   // Klick begann neben dem Fenster (nicht: Text darin markiert und außen losgelassen)

  function openAbove(node) {
    const before = document.activeElement;
    const { destroy } = toBody(node);
    const byTouch = window.matchMedia?.('(pointer: coarse)')?.matches;
    const box = node.querySelector('[data-dialog]');
    (box.querySelector('[data-fokus]') || (!byTouch && box.querySelector(FIELD)) || box).focus();
    return {
      destroy() {
        destroy();
        if (before?.isConnected) before.focus?.({ preventScroll: true });
      },
    };
  }

  const topmost = () => [...document.querySelectorAll('[data-dialog]')].at(-1) === panel;

  $effect(() => {
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  });

  function onKey(e) {
    if (!panel || !topmost()) return;
    if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); onclose(); }
    if (e.key === 'Tab') keepInside(e);
  }

  function keepInside(e) {
    const stops = [...panel.querySelectorAll(FOCUSABLE)];
    const [first, last] = [stops[0], stops.at(-1)];
    if (!first) { e.preventDefault(); return; }
    const current = document.activeElement;
    if (!panel.contains(current) || (e.shiftKey ? current === first || current === panel : current === last)) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    }
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
<div class="schleier" class:oben={fixed} use:openAbove
     onpointerdown={(e) => pressedOutside = e.target === e.currentTarget}
     onclick={(e) => { if (pressedOutside && e.target === e.currentTarget) onclose(); }}>
  <div class="fenster {size}" class:fest={fixed} role="dialog" aria-modal="true" aria-label={title} tabindex="-1" data-dialog bind:this={panel}>
    <header class:gefahr={tone === 'gefahr'}>
      {#if icon}<i class="fa-solid {icon}"></i>{/if}
      <h3>{title}</h3>
      {#if closable}
        <button class="tv-knopf symbol ohne" onclick={() => onclose()} title="Schließen" aria-label="Schließen"><i class="fa-solid fa-xmark"></i></button>
      {/if}
    </header>
    <div class="inhalt">{@render children?.()}</div>
    {#if foot}<footer>{@render foot()}</footer>{/if}
  </div>
</div>

<style>
  .schleier { position: fixed; inset: 0; z-index: 2000; display: flex; align-items: center; justify-content: center;
              padding: var(--tv-a4); background: var(--tv-schleier); animation: auf var(--tv-schnell) ease; }
  .schleier.oben { align-items: flex-start; padding-top: 9vh; }
  @keyframes auf { from { opacity: 0; } }

  .fenster { width: 100%; max-height: calc(100dvh - 2 * var(--tv-a4)); display: flex; flex-direction: column; overflow: hidden;
             background: var(--tv-karte); border: 1px solid var(--tv-rand-stark); border-radius: var(--tv-ecke);
             box-shadow: var(--tv-schatten); color: var(--tv-text); font-size: var(--tv-gr-text); text-align: left; outline: 0; }
  .klein { max-width: 480px; }
  .mittel { max-width: 580px; }
  .gross { max-width: 760px; }
  .fest { height: min(620px, 82dvh); }

  header { flex: none; display: flex; align-items: flex-start; gap: 10px; padding: var(--tv-a4) var(--tv-a4) 0 20px; }
  header > i { flex: none; width: 22px; line-height: var(--tv-hoehe); text-align: center; color: var(--tv-akzent); }
  header.gefahr > i { color: var(--tv-gefahr); }
  h3 { flex: 1; min-width: 0; margin: 0; padding: 4px 0; font-size: var(--tv-gr-titel); line-height: 26px; overflow-wrap: anywhere; text-wrap: balance; }
  header > button { flex: none; }

  .inhalt { flex: 0 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: var(--tv-a3) 20px var(--tv-a1); }
  .inhalt:last-child { padding-bottom: 20px; }
  .fest > .inhalt { flex: 1; display: flex; flex-direction: column; }

  /* Fokus zeigt die Fläche, kein leuchtender Rand */
  .fenster :global(.tv-eingabe:focus) { border-color: var(--tv-rand-stark); background-color: var(--tv-karte-2); }
  .fenster :global(button:focus-visible) { outline: 0; background-color: var(--tv-karte-3); }
  .fenster :global(:is(.haupt, .loeschen):focus-visible) { background-color: var(--fokus-flaeche, var(--tv-akzent-hell)); }
  .fenster :global(.loeschen) { --fokus-flaeche: color-mix(in srgb, var(--tv-gefahr) 80%, white); }

  footer { flex: none; display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: var(--tv-a2); padding: var(--tv-a4) 20px 20px; }

  /* Schmal: Tasten untereinander über die ganze Breite, die wichtigste oben */
  @media (max-width: 520px) {
    footer { flex-direction: column-reverse; align-items: stretch; flex-wrap: nowrap; }
  }
</style>
