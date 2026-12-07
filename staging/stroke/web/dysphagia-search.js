import {element as h, searchPage} from '../../../explorer/chapter-presentation.js';
import {DATABASES, queryFor} from '../../../explorer/dysphagia-search/data.js';

// Imports establish retrieved records, not exact executed strings or hit counts.
export function dysphagiaSearchData(manifest) {
  return DATABASES.map(db => {
    const files = (manifest.files || []).filter(file => file.database === db.id);
    return {id: `dysphagia_${db.id}_${manifest.search_date}`, database: db.id,
      strategy: 'q1_broad', date: manifest.search_date, retrieved: files.length ? files.reduce((n, file) => n + file.records, 0) : null,
      recordSummary: `${db.platform} · ${files.length ? files.reduce((n, file) => n + file.records, 0).toLocaleString() : 'Unreported'} imported records · ${files.length} export files`,
      files, prepared_query: queryFor(db, manifest.search_date),
      note: 'Prepared query for the import date; the exact executed query and applied filters have not been verified. Counts are records parsed from the supplied exports, not database hit totals.',
      filters: {planned_publication_years: `2000–${manifest.search_date.slice(0, 4)}`, applied_filters: 'not verified'},
    };
  });
}
export function renderDysphagiaSearch(manifest) {
  const searches = dysphagiaSearchData(manifest);
  const tools = '/dysphagia/search-tools/';
  return searchPage({searches, chapter: 'dysphagia', searchHref: '#/search/',
    selected: new URLSearchParams(location.hash.split('?')[1]).get('q'),
    databaseNames: Object.fromEntries(DATABASES.map(db => [db.id, db.name])),
    questions: {q1_broad: ['What evidence is available about swallowing difficulties after stroke?',
      'The initial search combines stroke with dysphagia, swallowing or deglutition across eight databases. It uses no imaging or treatment filter. Screening then assesses eligibility for the chapter; these are one broad search question, not eight separate clinical questions.']},
    intro: 'Explore the Dysphagia search question, database exports and prepared search terms. Exact executed queries and applied limits still need their final audit.',
    summary: `${searches.filter(run => run.files.length).length} database imports · 1 broad search question · ${manifest.search_date}. `,
    totalLabel: 'All database imports',
    countCaption: 'Records imported (N), before removing duplicates within or between databases',
    countNote: 'Counts come from the imported reference files. The same paper can appear in more than one database. These are not verified database hit totals, screened records or included studies.',
    recordLabel: 'Prepared search terms and import records', downloadLabel: 'Download question, prepared queries and import details',
    protocolHref: `${tools}#screen`, protocolLabel: 'Read Dysphagia screening criteria',
    extraActions: [h('a', {href: tools, text: 'Generate queries and keep a search log'}),
      h('a', {href: 'https://review.dysphagia-kb.app/#/screen/ta', text: 'Open title/abstract screening'})],
    beforeQuestions: [h('section', {class: 'search-question'}, h('h2', {text: 'Search record and completeness'}),
      h('p', {text: `${manifest.raw_records.toLocaleString()} records imported; ${manifest.duplicates_collapsed.toLocaleString()} duplicates collapsed; ${manifest.unique_records.toLocaleString()} unique candidates. Screening progress is shown on Coverage.`}),
      h('p', {text: manifest.query_status}),
      ...(manifest.warnings || []).map(text => h('p', {class: 'notice', text})),
      ...(manifest.notes || []).map(text => h('p', {class: 'small muted', text})))],
    footer: h('p', {class: 'small muted'}, 'The prepared queries explain the broad strategy and are not a verified execution history. Original export files and their fingerprints remain traceable in the ',
      h('a', {href: 'https://github.com/micmas/stroke-aphasia-kb/blob/main/screening/dysphagia/import-manifest.json', text: 'import manifest'}),
      '. Human researchers remain responsible for search validation and screening decisions.'),
  });
}
