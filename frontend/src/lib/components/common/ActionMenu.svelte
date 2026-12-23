<!--
  Aufklappmenü an der Klickstelle (kein Browser-Dialog). Einträge:
    { icon, label, run, danger?, hint?, on? }   Aktion; hint: Zustand rechts, on: ist gerade an
    { icon, label, items, hint?, on? }          Untermenü (öffnet an derselben Stelle, mit Zurück);
                                                items: Liste oder Funktion, die sie lädt
    { trenner: true }
  Nutzung: <ActionMenu bind:this={menu} />, menu.open(event, 'Titel', eintraege)
           menu.open(event, 'Titel', eintraege, { anchor: element })   unter dem Knopf statt an der Klickstelle
  Mit der Tastatur geöffnet steht es am Knopf, der erste Eintrag ist gewählt und
  Escape führt zum Knopf zurück. Pfeil hoch und runter wechseln den Eintrag.
-->
<script>
  import { toast } from '../../stores/notifications.js';
  import { toBody } from '../../utils/toBody.js';

  const WIDTH = 300;
  const EDGE = 8;   // Abstand zum Fensterrand
  const GAP = 4;    // Abstand zum Knopf

  let title = $state('');
  let stack = $state([]);        // Ebenen: [{ title, items }]
  let x = $state(0);
  let y = $state(0);
  let level = $derived(stack[stack.length - 1]);
  let box = $state(null);
  let place = { x: 0, above: 0, below: 0 };   // gewünschte Stelle: rechte Kante, darüber oder darunter
  let upward = false;                         // steht über dem Knopf, weil darunter kein Platz ist
  let opener = null;                          // nur mit der Tastatur geöffnet: dorthin zurück

  export function open(event, heading, items, { anchor = null } = {}) {
    event.preventDefault();
    event.stopPropagation();
    const byKeyboard = event.type === 'click' && event.detail === 0;
    opener = byKeyboard ? event.currentTarget : null;
    const button = anchor || opener;
    if (button) {
      const area = button.getBoundingClientRect();
      place = { x: area.right, above: area.top - GAP, below: area.bottom + GAP };
    } else {
      place = { x: event.clientX + 40, above: null, below: event.clientY };
    }
    title = heading;
    stack = [{ title: heading, items }];
  }

  // Nach dem Zeichnen setzen: erst dann steht die Höhe fest
  $effect(() => {
    if (!level || !box) return;
    const height = box.offsetHeight;
    const lowest = window.innerHeight - height - EDGE;
    // Einmal entschieden, bleibt auch das Untermenü auf dieser Seite des Knopfs
    if (stack.length === 1) upward = place.above !== null && place.below > lowest;
    x = Math.max(EDGE, Math.min(place.x - WIDTH, window.innerWidth - WIDTH - EDGE));
    y = Math.max(EDGE, upward ? place.above - height : Math.min(place.below, lowest));
    if (opener) box.querySelector('[role="menuitem"]')?.focus();
  });

  function close() { stack = []; }

  function onKey(e) {
    if (!level) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const entries = [...box.querySelectorAll('[role="menuitem"]')];
      const at = entries.indexOf(document.activeElement);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      entries[at < 0 ? (step > 0 ? 0 : entries.length - 1) : (at + step + entries.length) % entries.length]?.focus();
      return;
    }
    if (e.key !== 'Escape') return;
    const back = opener;
    close();
    back?.focus();
  }

  async function choose(item) {
    if (item.items) {
      const from = level;
      const items = typeof item.items === 'function' ? await item.items() : item.items;
      if (level === from) stack = [...stack, { title: item.label, items }];   // inzwischen geschlossen: nichts tun
      return;
    }
    close();
    try { await item.run(); } catch (e) { toast.error(e.message); }
  }
</script>

<svelte:window onkeydown={onKey} />

{#if level}
  <div class="hintergrund" role="presentation" use:toBody onclick={close} oncontextmenu={(e) => { e.preventDefault(); close(); }}></div>
  <div class="menue" style:left="{x}px" style:top="{y}px" style:width="{WIDTH}px" role="menu" bind:this={box} use:toBody>
    <div class="kopf">
      {#if stack.length > 1}
        <button class="zurueck" onclick={() => stack = stack.slice(0, -1)} title="Zurück"><i class="fa-solid fa-chevron-left"></i></button>
      {/if}
      <span class="t">{stack.length > 1 ? level.title : title}</span>
    </div>
    <div class="eintraege">
      {#each level.items as item, i (i)}
        {#if item.trenner}<hr />
        {:else}
          <button role="menuitem" class:gefahr={item.danger} class:an={item.on} onclick={() => choose(item)}>
            <i class="fa-solid {item.icon || 'fa-angle-right'}"></i> <span class="name">{item.label}</span>
            {#if item.hint}<span class="nach tv-schwach">{item.hint}</span>{/if}
            {#if item.items}<i class="fa-solid fa-chevron-right pfeil"></i>{/if}
          </button>
        {/if}
      {/each}
      {#if !level.items.length}<div class="tv-schwach leer">Nichts zur Auswahl</div>{/if}
    </div>
  </div>
{/if}

<style>
  .hintergrund { position: fixed; inset: 0; z-index: 1000; }   /* über Kopfleiste und Seitenleiste, unter Dialogen */
  .menue { position: fixed; z-index: 1001; padding: 6px; background: var(--tv-karte-2); border: 1px solid var(--tv-rand-stark);
           border-radius: var(--tv-ecke); box-shadow: var(--tv-schatten); }
  .kopf { display: flex; align-items: center; gap: var(--tv-a2); padding: 6px 10px 8px; border-bottom: 1px solid var(--tv-rand); margin-bottom: 4px; }
  .kopf .t { font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .zurueck { width: var(--tv-hoehe-klein); height: var(--tv-hoehe-klein); flex: none; border: 0; background: none; color: var(--tv-text-2); cursor: pointer; border-radius: var(--tv-ecke-klein); }
  .zurueck:hover { background: var(--tv-karte-3); color: var(--tv-text); }
  .eintraege { max-height: 380px; overflow-y: auto; }
  button[role="menuitem"] { display: flex; align-items: center; gap: var(--tv-a3); width: 100%; padding: 9px 10px; border: 0; background: none;
                            color: var(--tv-text); font: inherit; text-align: left; border-radius: var(--tv-ecke-klein); cursor: pointer; }
  button[role="menuitem"]:hover { background: var(--tv-karte-3); }
  button[role="menuitem"] > i:first-child { width: 18px; color: var(--tv-text-2); }
  .name { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .pfeil { flex: none; }
  .nach, .pfeil { color: var(--tv-text-3); font-size: var(--tv-gr-klein); }
  /* Wird es eng, kürzt sich erst der Zustand, dann der Name; eine kurze Zahl bleibt immer stehen */
  .nach { flex: 0 1000 auto; min-width: 3ch; text-align: right; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  button[role="menuitem"].an > i:first-child, .an .nach { color: var(--tv-akzent); }
  button[role="menuitem"].gefahr, button[role="menuitem"].gefahr > i:first-child { color: var(--tv-gefahr); }
  hr { border: 0; border-top: 1px solid var(--tv-rand); margin: 6px 4px; }
  .leer { padding: 9px 10px; }
</style>
