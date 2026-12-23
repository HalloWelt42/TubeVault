/**
 * TubeVault - Layouts der Oberfläche.
 * Ein neues Layout ist ein Eintrag hier und eine Markendatei gleichen Namens.
 * family verbindet die helle und die dunkle Fassung eines Layouts.
 */
export const DEFAULT_LOOK = 'standard';

export const LOOKS = [
  { id: 'standard', label: 'Standard', family: 'standard', scheme: 'dark' },
  { id: 'hifi-dunkel', label: 'HiFi dunkel', family: 'hifi', scheme: 'dark' },
  { id: 'hifi-hell', label: 'HiFi hell', family: 'hifi', scheme: 'light' },
  { id: 'scifi-dunkel', label: 'SciFi dunkel', family: 'scifi', scheme: 'dark' },
  { id: 'scifi-hell', label: 'SciFi hell', family: 'scifi', scheme: 'light' },
];

export const findLook = (id) => LOOKS.find((look) => look.id === id) || LOOKS.find((look) => look.id === DEFAULT_LOOK);

/** Dieselbe Familie in der gewünschten Helligkeit; ohne solche Fassung bleibt das Layout. */
export function inScheme(id, scheme) {
  const look = findLook(id);
  return LOOKS.find((other) => other.family === look.family && other.scheme === scheme) || look;
}

/** Gibt es das Layout hell und dunkel? */
export const hasBothSchemes = (id) => inScheme(id, 'light').scheme !== inScheme(id, 'dark').scheme;
