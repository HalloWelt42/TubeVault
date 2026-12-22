import { describe, expect, it } from 'vitest';
import { exclusionLabel, releaseQuestion } from '../lib/utils/exclusionKinds.js';

describe('Ausgeschlossene Videos', () => {
  it('beschriftet jeden Grund, unbekannte als Sonstiges', () => {
    expect(exclusionLabel('members')).toBe('Nur für Mitglieder');
    expect(exclusionLabel('neu-erfunden')).toBe('Sonstiges');
  });

  it('sagt vor dem Freigeben, was danach passiert', () => {
    expect(releaseQuestion(1).title).toBe('Video freigeben?');
    expect(releaseQuestion(2741).title).toBe('2.741 Videos freigeben?');
    expect(releaseQuestion(2).message).toContain('nichts sofort');
    expect(releaseQuestion(2).message).toContain('Nach und nach laden');
  });
});
