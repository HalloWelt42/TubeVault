/**
 * TubeVault - Eine gefilterte Videoliste in Worten ("Archiv, Ungesehen, 5-20 Min").
 */
import { durationText } from './durationRanges.js';
import { languageInfo, parseLanguageList } from './language.js';
import { watchStateLabels } from './watchStates.js';

const TYPES = { video: 'Videos', short: 'Shorts', live: 'Live' };
const SHOWN = 2;      // so viele Filter nennt die kurze Fassung

const split = (value) => (value ? String(value).split(',').filter(Boolean) : []);
const count = (value, one, many) => {
  const n = split(value).length;
  return n ? [`${n} ${n === 1 ? one : many}`] : [];
};

/** Die gesetzten Filter (Form: videoListFilters.multi und Schlagwörter), je einer als Text. */
export function filterTexts(multi, tags = [], languages = null) {
  const duration = durationText(multi);
  return [
    ...(multi.search ? [`"${multi.search}"`] : []),
    ...watchStateLabels(multi.watchStates),
    ...(duration ? [duration] : []),
    ...tags,
    ...split(multi.types).map((t) => TYPES[t] || t),
    ...(multi.is_music ? ['Musik'] : []),
    ...(multi.extra_audio ? ['Nachvertont'] : []),
    ...count(multi.channels, 'Kanal', 'Kanäle'),
    ...count(multi.categories, 'Kategorie', 'Kategorien'),
    ...parseLanguageList(multi.languages).map((code) => languageInfo(languages, code).name),
  ];
}

/** Kurz für die Leiste, vollständig für den Hinweis. */
export function listLabel(title, texts, sort) {
  const more = texts.length - SHOWN;
  return {
    label: [title, ...texts.slice(0, SHOWN)].join(', ') + (more > 0 ? ` +${more}` : ''),
    hint: `${[title, ...texts].join(', ')} - sortiert nach ${sort}`,
  };
}
