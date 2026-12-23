/**
 * TubeVault – Mobil-Ansicht (Einstieg)
 *
 * Eigenständige, reduzierte Oberfläche für das Telefon. Sie teilt mit der
 * grossen Ansicht nur Daten und Endpunkte (lib/api, lib/utils) - Aufbau,
 * Bedienung und Gestaltung sind eigene. Erreichbar unter /m.
 */
import { mount } from 'svelte';
import '@fontsource/barlow/400.css';
import '@fontsource/barlow/600.css';
import '@fontsource/chakra-petch/500.css';
import '@fortawesome/fontawesome-free/css/all.min.css';
import '../lib/styles/marken.css';
import '../lib/styles/bausteine.css';
import './mobile.css';
import './looks.css';   // nach den eigenen Stilen: ein Layout überschreibt sie
import MobileApp from './MobileApp.svelte';
import { startFrontendLog } from '../lib/utils/frontendLog.js';
import { initLook } from '../lib/stores/look.js';

startFrontendLog();   // Warnungen und Fehler des Browsers ins Live-Log
initLook();           // gemerktes Layout vor dem ersten Bild, dieselbe Wahl wie in der vollen Ansicht
mount(MobileApp, { target: document.getElementById('app') });
