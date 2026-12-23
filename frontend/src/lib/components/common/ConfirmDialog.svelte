<!--
  TubeVault - Rückfrage vor einem Schritt
  Usage: <ConfirmDialog bind:this={confirmRef} />
         confirmRef.ask('Video löschen?', 'Unwiderruflich.').then(ok => ...)
  © HalloWelt42 – Private Nutzung
-->
<script>
  import Dialog from './Dialog.svelte';

  let question = $state(null);   // { title, message, confirmLabel, alternativeLabel, danger }
  let resolve = null;

  /**
   * Rückfrage stellen. Antwort: true (bestätigt), false (abgebrochen) oder
   * 'alternative', wenn opts.alternativeLabel gesetzt ist und gewählt wurde -
   * für Fragen mit zwei möglichen Wegen (z.B. "nur das Abo" / "samt Videos").
   * danger: false für Schritte, bei denen nichts verloren geht; dann steht der
   * Fokus auf der Zusage, sonst auf "Abbrechen".
   */
  export function ask(title, message = '', { confirmLabel = 'Löschen', alternativeLabel = '', danger = true } = {}) {
    resolve?.(false);
    question = { title, message, confirmLabel, alternativeLabel, danger };
    return new Promise((done) => { resolve = done; });
  }

  function answer(value) {
    question = null;
    resolve?.(value);
    resolve = null;
  }
</script>

{#if question}
  <Dialog title={question.title} icon={question.danger ? 'fa-triangle-exclamation' : 'fa-circle-question'}
          tone={question.danger ? 'gefahr' : ''} size={question.alternativeLabel ? 'mittel' : 'klein'}
          closable={false} onclose={() => answer(false)}>
    {#if question.message}<p>{question.message}</p>{/if}
    {#snippet foot()}
      <button class="tv-knopf ohne" onclick={() => answer(false)} data-fokus={question.danger ? '' : undefined}>Abbrechen</button>
      {#if question.alternativeLabel}
        <button class="tv-knopf" onclick={() => answer('alternative')}>{question.alternativeLabel}</button>
      {/if}
      <button class="tv-knopf {question.danger ? 'loeschen' : 'haupt'}" onclick={() => answer(true)}
              data-fokus={question.danger ? undefined : ''}>{question.confirmLabel}</button>
    {/snippet}
  </Dialog>
{/if}

<style>
  p { margin: 0 0 0 32px; color: var(--tv-text-2); line-height: 1.5; overflow-wrap: anywhere; }
  @media (max-width: 520px) { p { margin-left: 0; } }
</style>
