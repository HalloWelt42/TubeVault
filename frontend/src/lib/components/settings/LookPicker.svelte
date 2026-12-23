<!--
  Wahl des Layouts: je Layout eine Kachel mit kleiner Vorschau. Die Vorschau
  trägt data-look und nimmt so ihre eigenen Marken, egal welches Layout gilt.
-->
<script>
  import { LOOKS, hasBothSchemes } from '../../config/looks.js';
  import { chooseLook, followDevice, look, setFollowDevice } from '../../stores/look.js';

  let pair = $derived(hasBothSchemes($look));
</script>

<section class="tv-karte">
  <h3><i class="fa-solid fa-palette"></i> Layout</h3>
  <div class="wahl" role="radiogroup" aria-label="Layout">
    {#each LOOKS as option (option.id)}
      <button class="layout" class:gewaehlt={$look === option.id} role="radio" aria-checked={$look === option.id}
              onclick={() => chooseLook(option.id)}>
        <span class="vorschau" data-look={option.id} aria-hidden="true">
          <span class="v-kopf"><i></i><b></b></span>
          <span class="v-seite"><b></b><b class="an"></b><b></b><b></b></span>
          <span class="v-inhalt">
            <b class="titel"></b><b class="taste"></b>
            <span class="tafel"><b></b><b></b></span><span class="tafel"><b></b><b></b></span>
          </span>
        </span>
        <span class="unterschrift"><i class="fa-solid {$look === option.id ? 'fa-circle-check' : 'fa-circle'}"></i> {option.label}</span>
      </button>
    {/each}
  </div>
  <div class="geraet">
    <div><div class="name">Hell und dunkel wie am Gerät</div>
      <div class="tv-schwach tv-klein">{pair ? 'Wechselt von selbst, wenn das Gerät umschaltet.' : 'Dieses Layout gibt es nur dunkel.'}</div></div>
    <button class="tv-schalter" class:an={$followDevice && pair} aria-pressed={$followDevice && pair} disabled={!pair}
            title="Hell und dunkel wie am Gerät" onclick={() => setFollowDevice(!$followDevice)}></button>
  </div>
</section>

<style>
  .wahl { display: grid; grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); gap: var(--tv-a3); }
  .layout { padding: 8px; border: 0; border-radius: var(--tv-ecke); background: transparent; color: var(--tv-text); font: inherit; cursor: pointer; text-align: left; }
  .layout:hover { background: var(--tv-karte); }
  .layout.gewaehlt { background: var(--tv-karte-3); }
  .unterschrift { display: flex; align-items: center; gap: 8px; margin-top: 8px; font-weight: 600; white-space: nowrap; }
  .unterschrift i { color: var(--tv-text-3); font-size: 14px; }
  .gewaehlt .unterschrift i { color: var(--tv-akzent); }

  .vorschau { display: grid; grid-template: 16px 1fr / 26% 1fr; height: 104px; overflow: hidden; border-radius: 4px; background-color: var(--tv-grund); background-image: var(--lk-grund-bild, none); background-size: var(--lk-grund-mass, auto); background-position: var(--lk-grund-lage, 0 0); }
  .vorschau b, .vorschau i { display: block; }
  .v-kopf { grid-column: 1 / 3; display: flex; align-items: center; gap: 6px; padding: 0 6px; background-color: var(--tv-leiste); background-image: var(--lk-front-bild, none); background-size: var(--lk-tafel-mass, auto); }
  .v-kopf i { width: 7px; height: 7px; border-radius: 2px; background: var(--tv-akzent); }
  .v-kopf b { width: 46%; height: 7px; border-radius: 2px; background: var(--tv-mulde); }
  .v-seite { display: flex; flex-direction: column; gap: 5px; padding: 7px 5px; background-color: var(--tv-leiste); background-image: var(--lk-seite-bild, none); background-size: var(--lk-tafel-mass, auto); }
  .v-seite b { height: 6px; border-radius: 2px; background: var(--tv-text-3); opacity: .45; }
  .v-seite b.an { height: 9px; background: var(--lk-wahl, var(--tv-karte-3)); opacity: 1; }
  .v-inhalt { display: grid; grid-template-columns: 1fr 1fr; grid-template-rows: 9px 1fr; gap: 7px; padding: 8px; }
  .v-inhalt .titel { width: 80%; height: 7px; border-radius: 2px; background: var(--tv-text); align-self: center; }
  .v-inhalt .taste { justify-self: end; width: 26px; border-radius: 2px; background: var(--tv-akzent); }
  .v-inhalt .tafel { display: flex; flex-direction: column; justify-content: flex-end; gap: 4px; padding: 6px; background-color: var(--tv-karte); background-image: var(--lk-tafel-bild, none); background-size: var(--lk-tafel-mass, auto);
    border-radius: calc(var(--lk-ecke-tafel, 6px) * .6); corner-shape: var(--lk-eckform, round); }
  .v-inhalt .tafel b { height: 4px; border-radius: 1px; background: var(--tv-text-2); }
  .v-inhalt .tafel b + b { width: 60%; background: var(--tv-text-3); }

  .geraet { display: flex; align-items: center; justify-content: space-between; gap: var(--tv-a4); margin-top: var(--tv-a4); padding-top: var(--tv-a3); border-top: 1px solid var(--tv-rand); }
  .geraet .name { font-weight: 600; }
  .tv-schalter:disabled { opacity: .4; cursor: default; }
</style>
