/**
 * TubeVault - Tabs der Einstellungsseite in fester Reihenfolge.
 * id steht in der Adresse (/settings?tab=statistik), section ist der zugehörige
 * Block im Einstellungs-Schema des Backends. Der erste Tab öffnet sich von selbst.
 */
export const SETTINGS_TABS = [
  { id: 'layout', label: 'Layout', icon: 'fa-palette', section: 'view' },
  { id: 'ressourcen', label: 'Ressourcen', icon: 'fa-server' },
  { id: 'statistik', label: 'Statistik', icon: 'fa-chart-simple' },
  { id: 'kanaele', label: 'Kanäle', icon: 'fa-satellite-dish', section: 'channels' },
  { id: 'downloads', label: 'Downloads', icon: 'fa-download', section: 'downloads' },
  { id: 'musik', label: 'Musik', icon: 'fa-music', section: 'music' },
  { id: 'ki', label: 'KI', icon: 'fa-wand-magic-sparkles', section: 'extensions' },
  { id: 'dienste', label: 'Dienste', icon: 'fa-plug', section: 'services' },
  { id: 'sicherung', label: 'Sicherung', icon: 'fa-floppy-disk' },
  { id: 'wartung', label: 'Wartung', icon: 'fa-screwdriver-wrench', section: 'system' },
];

export const tabFrom = (id) => SETTINGS_TABS.find((tab) => tab.id === id) || SETTINGS_TABS[0];
