<!--
  TubeVault - Hinweis in einer Zeile (TV-10): kürzt sich auf die Breite und
  klappt beim Antippen ganz auf. children: der Text.
-->
<script>
  let { children } = $props();
  let open = $state(false);
</script>

<button class="zeile" class:offen={open} aria-expanded={open} title={open ? undefined : 'Antippen zeigt alles'} onclick={() => open = !open}>{@render children()}</button>

<style>
  .zeile { display: block; min-width: 0; max-width: 100%; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left;
           cursor: pointer; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .zeile.offen { white-space: normal; }
</style>
