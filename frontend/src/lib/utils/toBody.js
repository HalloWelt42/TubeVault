/**
 * TubeVault - Svelte-Action: ein Element ans Ende der Seite hängen
 *
 * Für alles, was über der Seite schwebt (Fenster, Menüs). Vorfahren mit
 * transform, filter oder Containerabfrage werden sonst zum Bezug von
 * position: fixed: das Element sitzt falsch oder wird abgeschnitten.
 */
export function toBody(node) {
  document.body.append(node);
  return { destroy: () => node.remove() };
}
