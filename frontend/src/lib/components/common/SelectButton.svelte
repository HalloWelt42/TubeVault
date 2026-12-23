<!--
  TubeVault - Auswahlmodus einer Liste ein- und ausschalten (TV-10): überall
  dasselbe Symbol am Ende der Filterreihe.
-->
<script>
  let { on = false, onclick } = $props();
  let title = $derived(on ? 'Auswahl beenden' : 'Mehrere auswählen');
</script>

<button class="tv-knopf symbol" class:aktiv={on} {onclick} {title} aria-label={title}>
  <i class="fa-{on ? 'solid fa-xmark' : 'regular fa-square-check'}"></i></button>
