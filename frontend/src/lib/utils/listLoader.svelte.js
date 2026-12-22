/**
 * TubeVault – listLoader v1.0.0
 *
 * DER zentrale Zustand für nachladbare Listen (Infinite Scroll). Ersetzt den
 * fünffach kopierten Boilerplate (items/page/hasMore/loading/loadingMore +
 * loadMore) der Routen — der in zwei Kopien denselben subtilen Bug hatte:
 *
 *   Ein $effect, der load() aufruft, trackt ALLE synchronen State-Reads —
 *   auch das `page`-$state INNERHALB von load(). loadMore() macht page+=1
 *   → der Effect feuert erneut → reset → die Liste springt auf Seite 1
 *   („Nachladen lädt die ganze Ansicht neu").
 *
 * Lösung an der Wurzel: `page` ist hier eine BEWUSST nicht-reaktive Variable.
 * Kein Effect kann sie tracken, egal wie der Loader aufgerufen wird. Reaktiv
 * ist nur, was die UI rendert: items, total, loading, loadingMore, hasMore.
 *
 * Nutzung in einer Route:
 *   const list = createListLoader(async (page) => {
 *     const r = await api.getVideos({ page, per_page: 24, ...filter });
 *     return { items: r.videos || [], total: r.total };
 *   });
 *   $effect(() => { filterA; filterB; list.load(true); });   // Filter tracken OK
 *   <div use:infiniteScroll={{ onLoadMore: list.loadMore, canLoad: list.canLoad }}>
 *
 * fetchPage(page, after) muss { items, total?, hasMore?, next? } liefern:
 *   - hasMore (bool) gewinnt, sonst wird über total abgeleitet,
 *   - fehlt beides → keine weiteren Seiten (defensiv),
 *   - next: Cursor der Schnittstelle für die Seite dahinter. Liefert sie einen,
 *     lädt loadMore ab diesem Cursor (after) statt ab dem Versatz der Seite.
 *     Nur so geht beim Rollen nichts verloren, wenn zwischen zwei Seiten etwas
 *     aus der Trefferliste fällt (archiviert, umgestuft): mit dem Versatz
 *     rückt alles nach vorn und die nächste Seite springt darüber (HELF-71).
 * Veraltete Antworten (Filterwechsel während ein Request läuft) werden über
 * eine Laufnummer verworfen — kein Durcheinander mehr bei schnellem Filtern.
 *
 * Doppelte Einträge werden beim Anhängen verworfen (Schlüssel: keyOf, Standard
 * `id`). Seitenweises Blättern kann denselben Eintrag zweimal liefern, wenn
 * sich der Bestand zwischen zwei Seiten verschiebt; ein doppelter Schlüssel
 * bricht sonst das Rendern der ganzen Liste ab.
 *
 * Mitten in der Liste beginnen (z.B. "Zur Stelle"): load(true, { from: seite })
 * lädt ab dieser Seite; die davor holt loadEarlier() einzeln nach vorn
 * (hasEarlier sagt, ob es welche gibt).
 */
export function createListLoader(fetchPage, { keyOf = (item) => item?.id } = {}) {
  let items = $state([]);
  let total = $state(0);
  // Vor dem ersten Laden gilt die Liste als "lädt" - sonst zeigen Seiten kurz
  // "nichts gefunden", bevor die erste Antwort da ist
  let loading = $state(true);
  let loadingMore = $state(false);
  let hasMore = $state(false);
  let hasEarlier = $state(false);

  let page = 1;   // ABSICHTLICH nicht reaktiv (siehe Kopf-Kommentar)
  let after = null;   // Cursor für die nächste Seite (wenn die Schnittstelle einen liefert), ebenso nicht reaktiv
  let firstPage = 1;   // erste geladene Seite, ebenso nicht reaktiv
  let runId = 0;  // Stale-Guard: nur die jüngste Antwort zählt
  let failedAt = 0;   // letzter Fehlschlag beim Nachladen: kurz Ruhe, sonst hämmert der Rollwächter
  const RETRY_AFTER_MS = 3000;

  function unseen(incoming, base) {
    const seen = new Set(base.map(keyOf));
    return incoming.filter((item) => {
      const key = keyOf(item);
      if (key === undefined || key === null) return true;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }

  function applyResult(res, reset) {
    const incoming = res?.items || [];
    const base = reset ? [] : items;
    items = [...base, ...unseen(incoming, base)];
    after = res?.next ?? null;
    if (typeof res?.total === 'number') total = res.total;
    if (typeof res?.hasMore === 'boolean') hasMore = res.hasMore;
    // Eine leere Seite beendet das Nachladen auch dann, wenn total mehr verspricht
    else if (typeof res?.total === 'number') hasMore = incoming.length > 0 && items.length < res.total;
    else hasMore = false;
  }

  async function load(reset = true, { from = 1 } = {}) {
    const myRun = ++runId;
    if (reset) {
      page = from;
      after = null;
      firstPage = from;
      hasEarlier = from > 1;
      loading = true;
    } else {
      loadingMore = true;
    }
    try {
      const res = await fetchPage(page, after);
      if (myRun !== runId) return; // überholt (Filter wechselte zwischendurch)
      applyResult(res, reset);
    } catch (e) {
      // Scheitert das Nachladen (Netz, Neustart), bleibt die Liste, wie sie ist, und der nächste
      // Anstoß versucht dieselbe Seite noch einmal. Früher endete die Liste dann still.
      if (reset) throw e;
      if (myRun === runId) { page -= 1; failedAt = Date.now(); }
    } finally {
      if (myRun === runId) { loading = false; loadingMore = false; }
    }
  }

  function loadMore() {
    if (loading || loadingMore || !hasMore) return;
    page += 1;
    return load(false);
  }

  /** Die Seite vor der ersten geladenen vorn anfügen */
  async function loadEarlier() {
    if (loading || loadingMore || firstPage <= 1) return;
    const myRun = ++runId;
    loadingMore = true;
    try {
      const res = await fetchPage(firstPage - 1, null);
      if (myRun !== runId) return;
      firstPage -= 1;
      hasEarlier = firstPage > 1;
      items = [...unseen(res?.items || [], items), ...items];
    } finally {
      if (myRun === runId) loadingMore = false;
    }
  }

  return {
    get items() { return items; },
    set items(v) { items = v; },   // für lokale Mutationen (Karte entfernen etc.)
    get total() { return total; },
    set total(v) { total = v; },
    get loading() { return loading; },
    get loadingMore() { return loadingMore; },
    get hasMore() { return hasMore; },
    /** Cursor der Seite hinter den geladenen Einträgen (nicht reaktiv) */
    get next() { return after; },
    get hasEarlier() { return hasEarlier; },
    load,
    loadMore,
    loadEarlier,
    canLoad: () => hasMore && !loading && !loadingMore && Date.now() - failedAt > RETRY_AFTER_MS,
  };
}
