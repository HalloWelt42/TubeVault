<!--
  Kurze Anzeige im Bild nach einem Tastendruck (Sprung, Tempo, Kapitel).
  Sie liegt als Popover in der obersten Ebene, damit sie auch im Vollbild
  erscheint; dort ist nur das <video> selbst sichtbar.

    hint.show(videoEl, 'fa-gauge-high', '1,25-fach')
-->
<script>
  import { onDestroy } from 'svelte';

  const VISIBLE_MS = 900;

  let box;
  let icon = $state('');
  let text = $state('');
  let x = $state(0);
  let y = $state(0);
  let maxWidth = $state(0);
  let timer = null;

  export function show(player, newIcon, newText) {
    if (!player || !box) return;
    const area = player.getBoundingClientRect();
    icon = newIcon;
    text = newText;
    x = area.left + area.width / 2;
    y = area.top + area.height / 8;
    maxWidth = area.width * 0.8;
    hide();
    box.showPopover?.();   // jedes Mal neu: sonst läge ein später geöffnetes Vollbild darüber
    timer = setTimeout(hide, VISIBLE_MS);
  }

  function hide() {
    clearTimeout(timer);
    if (box?.matches(':popover-open')) box.hidePopover();
  }

  onDestroy(() => clearTimeout(timer));
</script>

<div class="anzeige" popover="manual" role="status" bind:this={box}
     style:left="{x}px" style:top="{y}px" style:max-width="{maxWidth}px">
  <i class="fa-solid {icon}"></i><span>{text}</span>
</div>

<style>
  .anzeige { position: fixed; inset: auto; margin: 0; padding: var(--tv-a2) var(--tv-a4); transform: translateX(-50%);
             border: 0; border-radius: var(--tv-ecke); background: rgba(0, 0, 0, 0.72); color: #fff;
             font-size: var(--tv-gr-titel); pointer-events: none; }
  .anzeige:popover-open { display: flex; align-items: center; gap: var(--tv-a3); }
  span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
