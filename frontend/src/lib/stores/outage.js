/**
 * TubeVault - Störungen, die die ganze App betreffen (Anzeige: OutageBar)
 *   offline   der Server antwortet gar nicht
 *   database  der Server wartet auf die Datenbank (Grund in Klartext)
 *   storage   eine Platte ist weg oder voll, es wird nichts geladen (Grund in Klartext)
 */
import { writable } from 'svelte/store';
import { onConnectionChange } from '../api/client.js';

export const outage = writable({ offline: false, database: null, storage: null });

onConnectionChange((ok, reason = null) => outage.update((o) => ({ ...o, offline: !ok && !reason, database: reason })));

export const setStorageProblem = (reason) =>
  outage.update((o) => (o.storage === (reason || null) ? o : { ...o, storage: reason || null }));
