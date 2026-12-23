<!--
  Blatt von unten (Geräte, Layout): Griff, Inhalt, Tipp daneben schließt.
-->
<script>
  let { label, onClose, children } = $props();
</script>

<div class="schleier" role="presentation" onclick={onClose}></div>
<div class="m-blatt" role="dialog" aria-label={label}>
  <div class="griff"></div>
  {@render children()}
</div>

<style>
  .schleier { position: fixed; inset: 0; z-index: 80; background: rgba(0, 0, 0, 0.55); }
  .m-blatt { position: fixed; left: 0; right: 0; bottom: 0; z-index: 81; max-height: 85vh; overflow-y: auto;
             padding: 10px 14px calc(var(--m-safe-bottom) + 18px); background: var(--m-surface-2);
             border-radius: 14px 14px 0 0; }
  .griff { width: 44px; height: 5px; margin: 0 auto 12px; border-radius: 3px; background: var(--m-line); }
</style>
