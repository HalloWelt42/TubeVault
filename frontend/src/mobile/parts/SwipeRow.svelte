<!--
  Zeile mit zwei Wischaktionen (parts/wischen.js): nach rechts und nach links.
  Beim Wischen kommt darunter zum Vorschein, was geschieht; ab TRIGGER_PX
  gilt es, vorher schnappt die Zeile zurück.

    right, left   { label, icon, color, run } oder null
-->
<script>
  import { wischen } from './wischen.js';

  const TRIGGER_PX = 96;

  let { right = null, left = null, children } = $props();
  let dx = $state(null);        // Bildpunkte, solange gewischt wird
  let shown = $derived(dx > 0 ? right : dx < 0 ? left : null);
  let ready = $derived(Math.abs(dx ?? 0) >= TRIGGER_PX);

  const params = {
    onMove: (d) => { dx = d > 0 ? (right ? d : 0) : (left ? d : 0); },
    onEnd: (d) => {
      dx = null;
      if (d >= TRIGGER_PX) right?.run();
      else if (d <= -TRIGGER_PX) left?.run();
    },
  };
</script>

<div class="wisch">
  {#if shown}
    <div class="unter" class:links={dx > 0} class:bereit={ready} style:--farbe={shown.color} aria-hidden="true">
      <i class={shown.icon}></i> {shown.label}
    </div>
  {/if}
  <div class="oben" class:wischt={dx !== null} use:wischen={params} style:transform={dx ? `translateX(${dx}px)` : null}>
    {@render children()}
  </div>
</div>

<style>
  .wisch { position: relative; overflow: hidden; }
  .oben { position: relative; background: var(--m-bg); touch-action: pan-y; transition: transform 0.2s ease; }
  .oben.wischt { transition: none; }
  .unter { position: absolute; inset: 0; display: flex; align-items: center; justify-content: flex-end; gap: 10px;
           padding: 0 20px; background: var(--m-surface-2); color: var(--m-dim); font-weight: 700; }
  .unter.links { justify-content: flex-start; }
  .unter.bereit { background: var(--farbe); color: var(--m-accent-ink); }
</style>
