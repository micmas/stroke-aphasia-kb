import {monthlySearchProgress} from './monthly-search.js';
import {liveReviewProgress} from './review-progress.js';
// Shared public presentation. Chapters supply content; structure belongs here.
export function element(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === 'text') node.textContent = value;
    else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat(Infinity)) if (child != null) node.append(child);
  return node;
}
export function pageHeading(title, meta) {
  return element('div', {class:'page-head'}, element('h1', {text:title}),
    meta ? element('span', {class:'muted small', text:meta}) : null);
}
export function summaryTiles(items) {
  return element('div', {class:'tiles'}, items.map(({value, label, detail}) =>
    element('div', {class:'tile'}, element('div', {class:'value', text:value == null ? '\u00a0' : String(value)}),
      element('div', {class:'label', text:label}), detail == null ? null : element('div', {class:'detail', text:detail}))));
}
export function contentSection(title, text) {
  return element('section', {class:'chapter-empty'}, element('h2', {text:title}), element('p', {text}));
}
export function chapterHeading({title, eyebrow, overview = false}) {
  // Interior pages use Aphasia's page heading; only overview pages use a hero.
  return overview
    ? element('header', {class:'editorial-hero'}, element('p', {class:'eyebrow', text:eyebrow}), element('h1', {text:title}))
    : pageHeading(title);
}
export function coveragePage({chapter='aphasia', meta, tiles = [], notice, flowIntro = [], diagram,
  afterDiagram, exclusions = [], reviewers = [], gaps = [], searches = [], candidates = []}) {
  const page = document.createDocumentFragment();
  page.append(pageHeading('Coverage', meta));
  if (notice) { page.append(notice); return page; }
  const append = (...nodes) => { for (const n of nodes.flat(Infinity)) if (n != null) page.append(n); };
  append(element('p', {class:'lead', text:'Follow the papers from search results to screening decisions and findings in the knowledge base.'}),
    summaryTiles(tiles), liveReviewProgress(chapter), element('h2', {text:'Flow of papers (PRISMA 2020)'}), flowIntro,
    element('div', {class:'prisma-wrap'}, diagram), afterDiagram,
    element('div', {class:'grid-2'},
      element('section', {}, element('h2', {text:'Why candidates were excluded'}), exclusions),
      element('section', {}, element('h2', {text:'Who decided'}), reviewers)),
    element('h2', {text:'Coverage of the evidence gaps'}), gaps,
    element('section', {id:'database-searches'}, element('h2', {text:'Database searches'}), monthlySearchProgress(chapter), searches),
    element('h2', {id:'candidates', text:'Candidates'}), candidates);
  return page;
}

export function searchPage({searches, questions, databaseNames, selected, h = element,
  chapter = 'aphasia', searchHref = '#/searches', coverageHref = '#/coverage', recordHref,
  intro = 'These questions explain what we looked for. Open a question’s search records to see the original terms, dates and filters.',
  summary, totalLabel = 'All recorded searches', countCaption = 'Records retrieved (N), before removing duplicates within or between searches',
  countNote = 'Question labels follow the search protocol. Counts below are retrieved records before removing duplicates; the same paper can appear in several questions or databases. Screening decides which papers belong in the KB.',
  recordLabel = 'Exact search terms and records', downloadLabel = 'Download all questions and exact searches',
  protocolLabel = 'Read the screening protocol', protocolHref = 'https://github.com/micmas/stroke-aphasia-kb/blob/main/docs/SCREENING.md',
  extraActions = [], beforeQuestions = [], footer}) {
  const questionHref = key => `${searchHref}?q=${encodeURIComponent(key)}`;
  const groups = new Map();
  for (const run of searches) {
    const key = run.strategy || run.id;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(run);
  }
  const questionCode = key => key.startsWith('q') ? key.split('_')[0].replace(/^q/, 'Q') : key;
  const databases = [...new Set(searches.map(run => run.database))].sort((a, b) => (['pubmed', 'scopus', 'psycinfo', 'embase', 'cinahl', 'wos', 'central', 'cdsr'].indexOf(a) - ['pubmed', 'scopus', 'psycinfo', 'embase', 'cinahl', 'wos', 'central', 'cdsr'].indexOf(b)));
  const orderedGroups = [...groups.entries()].sort(([a], [b]) => { const order = Object.keys(questions); return (order.includes(a) ? order.indexOf(a) : order.length) - (order.includes(b) ? order.indexOf(b) : order.length); });
  const retrievedCount = runs => !runs.length ? '—' : runs.some(run => run.retrieved == null) ? 'Not recorded' : runs.reduce((total, run) => total + Number(run.retrieved), 0).toLocaleString();
  const countTable = h('div', { class: 'table-wrap search-table-scroll', tabindex: '0', role: 'region', 'aria-label': 'Records by question and database; scroll horizontally to see all columns' }, h('table', { class: `search-counts${databases.length > 3 ? ' search-counts-wide' : ''}` },
    h('caption', { text: countCaption }),
    h('thead', {}, h('tr', {}, h('th', { scope: 'col', text: 'Question' }), databases.map(db => h('th', { scope: 'col', class: 'num', text: databaseNames[db] || db })), h('th', { scope: 'col', class: 'num', text: 'Total' }))),
    h('tbody', {}, orderedGroups.map(([key, runs]) => h('tr', {},
      h('th', { scope: 'row' }, h('a', { href: questionHref(key), text: `${questionCode(key)} · ${questions[key]?.[0] || key}` })),
      databases.map(db => h('td', { class: 'num', text: retrievedCount(runs.filter(run => run.database === db)) })), h('td', { class: 'num', text: retrievedCount(runs) })))),
    h('tfoot', {}, h('tr', {}, h('th', { scope: 'row', text: totalLabel }), databases.map(db => h('td', { class: 'num', text: retrievedCount(searches.filter(run => run.database === db)) })), h('td', { class: 'num', text: retrievedCount(searches) })))));

  const filterText = run => Object.entries(run.filters || {}).map(([key, value]) => `${key}: ${value}`).join(' · ') || 'No filters recorded';
  const download = () => {
    const text = [`Stroke ${chapter} KB — database searches`,
      intro, countNote,
      ...searches.map(run => [
        `\n${run.id} — ${databaseNames[run.database] || run.database} — ${run.date || 'date not recorded'}`,
        `Strategy: ${run.strategy || 'not recorded'}`,
        `Question ${questionCode(run.strategy || run.id)}: ${questions[run.strategy]?.[0] || 'See the recorded query'}`,
        `Filters: ${filterText(run)}`, `Hits: ${run.hits ?? 'not recorded'}; retrieved: ${run.retrieved ?? 'not recorded'}`,
        `Run by: ${run.run_by || 'not recorded'}`,
        `Protocol version: ${run.protocol?.version ?? 'not recorded'}; fingerprint: ${run.protocol?.fingerprint || 'not recorded'}; commit: ${run.protocol?.commit || 'not recorded'}`,
        run.query || 'Exact executed query not recorded',
        run.prepared_query ? `Prepared query (not a verified execution record):\n${run.prepared_query}` : '',
        run.note || '', ...(run.files || []).map(file => `${file.file} · ${file.records} imported · SHA-256 ${file.sha256}`),
      ].join('\n'))].join('\n\n');
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    const a = h('a', { href: url, download: `${chapter}-kb-database-searches.txt` });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return h('div', { class: 'editorial-page search-guide' },
    h('p', { class: 'eyebrow', text: 'How we find the literature' }),
    h('h1', { text: 'The questions behind our searches' }),
    h('p', { class: 'lead', text: intro }),
    h('p', {}, summary || `${searches.length} recorded searches · ${groups.size} question areas. `,
      h('a', { href: coverageHref, text: 'Back to the screening flow →' })),
    h('p', { class: 'small', text: countNote }),
    h('div', { class: 'editorial-actions' },
      h('button', { class: 'btn', type: 'button', onclick: download, text: downloadLabel }),
      h('a', { href: protocolHref, text: protocolLabel }), extraActions),
    selected ? h('p', {}, h('a', { href: searchHref, text: 'Show all search questions' })) : null,
    selected && !groups.has(selected) ? h('p', { class: 'notice', text: 'No recorded search matches this question.' }) : null,
    !selected ? h('section', { class: 'search-count-summary' }, h('h2', { text: 'Records by question and database' }), databases.length > 3 ? h('p', {class: 'small muted', text: `Scroll left or right to see all ${databases.length} databases and the total.`}) : null, countTable) : null,
    beforeQuestions,
    orderedGroups.filter(([key]) => !selected || selected === key).map(([key, runs]) => {
      const [question, explanation] = questions[key] || ['What does this recorded search look for?', 'This search has no plain-English summary yet. Its original query is available below.'];
      return h('section', { class: 'search-question' },
        h('p', { class: 'eyebrow', text: `Question ${questionCode(key)}` }),
        h('h2', { text: question }), h('p', { text: explanation }),
        h('p', { class: 'small muted' }, databases.filter(db => runs.some(run => run.database === db)).map(db => `${databaseNames[db] || db}: ${retrievedCount(runs.filter(run => run.database === db))}`).join(' · '),
          ' · ', h('a', { href: questionHref(key), text: 'Link to this question' })),
        h('details', {}, h('summary', { text: `${recordLabel} (${runs.length})` }),
          runs.map(run => h('section', { class: 'search-run' },
            h('h3', { text: `${databaseNames[run.database] || run.database} · ${run.id} · ${run.date || 'date not recorded'}` }),
            h('p', { class: 'small', text: run.recordSummary || `${filterText(run)} · ${run.hits ?? '?'} hits · ${run.retrieved ?? '?'} retrieved · run by ${run.run_by || 'not recorded'}` }),
            h('p', { class: 'small', text: run.note || '' }),
            h('pre', { class: 'search-query', tabindex: '0', 'aria-label': `${run.prepared_query ? 'Prepared' : 'Exact'} query for ${run.id}` }, h('code', { text: run.query || run.prepared_query || 'No query recorded' })),
            !run.prepared_query ? h('p', { class: 'small muted', text: `Strategy: ${key}. Protocol version ${run.protocol?.version ?? '?'} · fingerprint ${run.protocol?.fingerprint || '?'} · commit ${run.protocol?.commit || '?'}.` }) : null,
            run.file ? h('p', { class: 'small muted', text: `Imported from ${run.file}` }) : null,
            (run.files || []).map(file => h('p', { class: 'small muted', text: `${file.file} · ${file.records.toLocaleString()} imported · SHA-256 ${file.sha256}` })),
            recordHref ? h('a', { href: recordHref(run), text: `See listed records from ${run.id} →` }) : null))));
    }),
    h('details', { class: 'editorial-details' }, h('summary', { text: 'How to read the database terms' }),
      h('ul', {},
        h('li', { text: 'OR groups alternatives: any of the listed words can match.' }),
        h('li', { text: 'AND joins concepts: the record must match both groups.' }),
        h('li', { text: 'An asterisk (*) allows word endings. Quotation marks group phrases; the exact behaviour depends on the database.' }),
        h('li', { text: 'Field labels tell a database where to search. For example, PubMed [tiab] means title or abstract and [Mesh] means a subject heading. Scopus uses TITLE-ABS-KEY; PsycINFO uses labels such as TI (title), AB (abstract) and DE (subject heading).' }))),
    footer || h('p', { class: 'small muted' }, 'This page lists searches recorded as run, with their original strings and filters. The ',
      h('a', { href: 'https://github.com/micmas/stroke-aphasia-kb/blob/main/screening/strategies.yaml', text: 'strategy file' }),
      ' also contains additional targeted searches; a planned strategy is not evidence that a search was run. ',
      h('a', { href: 'https://github.com/micmas/stroke-aphasia-kb/blob/main/screening/searches.yaml', text: 'View the full search register' }), '.'));
}
