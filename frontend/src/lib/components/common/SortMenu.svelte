<!--
  TubeVault - Sortierung in der Filterleiste (TV-10): Feld wählen, daneben die
  Richtung. Seiten mit fester Richtung lassen order weg, dann fehlt der Pfeil.

  Parameter: options [{ id, label, title? }], selected, onpick(option),
             order 'asc' | 'desc', onorder()
-->
<script>
  import ChoiceMenu from './ChoiceMenu.svelte';

  let { options, selected, onpick, order = null, onorder = null } = $props();
</script>

<span class="sortierung">
  <ChoiceMenu label="Sortieren" icon="fa-solid fa-arrow-down-wide-short" {options} {selected} neutral={selected} showValue {onpick} />
  {#if order}
    <button class="tv-chip richtung" onclick={onorder} title={order === 'desc' ? 'Absteigend, antippen für aufsteigend' : 'Aufsteigend, antippen für absteigend'}
            aria-label="Richtung umkehren"><i class="fa-solid {order === 'desc' ? 'fa-arrow-down-long' : 'fa-arrow-up-long'}"></i></button>
  {/if}
</span>

<style>
  .sortierung { display: inline-flex; gap: 2px; }
  .richtung { width: var(--tv-hoehe); padding: 0; justify-content: center; }
</style>
