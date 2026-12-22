/**
 * TubeVault - Gründe, aus denen ein Video ausgeschlossen ist (TV-4)
 *
 * Die Einordnung macht das Backend (excluded_videos.Kind), hier stehen nur die
 * Beschriftungen.
 */
export const EXCLUSION_KINDS = {
  deleted: 'Von Hand gelöscht',
  manual: 'Von Hand ausgeschlossen',
  members: 'Nur für Mitglieder',
  private: 'Privat',
  age: 'Altersfreigabe',
  removed: 'Entfernt',
  copyright: 'Urheberrecht',
  country: 'Im Land gesperrt',
  live: 'Livestream nicht verfügbar',
  unavailable: 'Nicht verfügbar',
  other: 'Sonstiges',
};

export const exclusionLabel = (kind) => EXCLUSION_KINDS[kind] ?? EXCLUSION_KINDS.other;

/** Rückfrage vor dem Freigeben: was danach passiert und was nicht */
export function releaseQuestion(count) {
  const one = count === 1;
  return {
    title: one ? 'Video freigeben?' : `${count.toLocaleString('de-DE')} Videos freigeben?`,
    message: 'Geladen wird dadurch nichts sofort. '
      + (one ? 'Das Video gilt im Kanal wieder als fehlend, und "Nach und nach laden" darf es wieder holen. '
             : 'Die Videos gelten in ihren Kanälen wieder als fehlend, und "Nach und nach laden" darf sie wieder holen. ')
      + 'Scheitert das erneut, landet ein Video wieder in dieser Liste.',
  };
}
