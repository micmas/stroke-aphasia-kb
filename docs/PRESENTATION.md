# Shared chapter presentation

Aphasia is the presentation baseline. Chapters supply content and evidence; they
do not maintain independent copies of the layout. A change to a shared source is
built into every chapter. Never edit generated `dist` files as source code.

| Change | Shared source |
| --- | --- |
| Main page shell, header, footer | `explorer/index.html` |
| Typography, spacing, tiles, tables, diagrams | `explorer/styles.css` |
| Project navigation and colour themes | `explorer/project-shell.js` and `.css` |
| Chapter bar | `staging/stroke/web/chapter-bar.js` |
| Page headings, cards, summary tiles, coverage section order | `explorer/chapter-presentation.js` |
| PRISMA geometry and interactions | `prismaDiagram` in `explorer/app.js` |
| Chapter routes and public build | `scripts/build_stroke_staging.py` |

`coveragePage` is the single coverage layout for Aphasia, Dysphagia and Practice.
Aphasia supplies its live evidence register, filters and candidate table.
`staging/stroke/web/chapter-coverage.js` adapts import manifests for chapters that
have not yet published screening results. Dysphagia and Practice pass their database
labels, counts, links and explanatory text. These adapters do not define the order
of headings, tiles, diagram, exclusion/reviewer sections, searches or candidates.

The build copies shared files into chapter URLs because the public site is static.
Those deployment copies are generated outputs, not independently editable sources.
The standalone Aphasia explorer uses the same components directly.

## Chapter-specific content and sections that need discussion

Keep the same presentation and navigation when data differ. Never imply that an
unreported screening total is zero, or display Aphasia evidence in another chapter.

Practice's themes/outcomes do not map directly to the anatomical relationships in
Aphasia's Matrix. Its evidence-gap categories also differ: meaningful outcomes,
lived experience, goals/communication and experiences of care. Retain shared
components and flag the content-model difference to the researcher rather than
creating an alternate visual layout. Extraction-method sections must describe the
actual validated process for that chapter, not inherit Aphasia performance claims.

New components should be added to the shared presentation layer first. Chapters
may choose content or supply a clearly documented specialised body; they should
not copy and modify a common component. Preserve existing interactions when moving
markup into shared components, and check the resulting pages in the browser.

After a complete public build, `python3 scripts/build_stroke_staging.py --public
--presentation-only` updates shared UI assets without regenerating or replacing
clinical evidence exports. A normal public build still refreshes both data and UI.

## Live coverage progress

Every chapter uses `explorer/review-progress.js` through the shared coverage renderer.
The graph refreshes aggregate saved-review counts every 30 seconds and on demand,
without replacing the page or resetting its filters. Browser edits report a progress marker after local saving, and existing browser work
is reconciled when the current review workspace opens. Review text stays local until the reviewer chooses Save work or Submit review. Older or offline tabs can remain unsynced; zero reported markers
is not a census of all browser-local work. Counts distinguish work in progress, submitted assessments, approval requests
and conflicting assessments; they do not turn submissions into approved evidence.
Unknown draft or approved-evidence totals are labelled unreported.

For Aphasia, a successful submission writes a private progress event after its GitHub
record is committed. A successful portal deployment refreshes a private baseline
from the current draft bindings, inbox and applied records. Applied or stale-version
events cannot resurrect pending work. The public endpoint returns counts only,
never reviewer identities, notes, source quotations or draft identifiers. Dysphagia
reads current saved assessments and the current review packets directly.

Aphasia approval requests are applied by the maintainer's Apply action or the
scheduled apply job (every six hours). Version, permission, finding and source checks
still gate promotion. Successful promotion triggers site builds. Approved-evidence
graphs reflect those builds, while the live review graph shows work before publication.
Dysphagia's saved approval assessments currently require a separate publication step.

Coverage distinguishes extracted drafts awaiting final approval from human review
activity. Paper counts and draft counts are different units; filters in the public
paper list do not filter the chapter-wide review graph. Progress markers contain
only draft identity, version, browser identity and whether work exists, never
assessment content or approval choices. Authentication and same-origin checks
protect writes. Markers from obsolete draft versions cannot change current counts.
The review portal warns when a newer library is available without discarding work.


## Central unfinished review copies

The shared review form offers **Save work**, **Load saved work** and **Submit review**.
Save work stores the full unfinished review in the chapter's private R2 bucket,
under a reviewer-scoped `review-work/` prefix. It includes checks, corrections,
notes and draft version, but creates no GitHub review record and cannot approve
or publish anything. Other signed-in reviewers cannot read that copy. A fresh
browser loads that review when it has no local copy. Local work is never silently
replaced; loading a central copy retains a browser backup. Revision and R2 ETag
checks reject concurrent overwrites. The interface distinguishes browser-only
changes from a confirmed central save and reports failures without clearing work.

Submit review keeps the existing submission path: Aphasia review records go to
GitHub's portal inbox; Dysphagia assessments go to its protected review database.
A submitted central copy remains stored as history, but is no longer unfinished
work. Central and browser progress markers feed the same aggregate coverage graph;
no review content is returned by that public endpoint. Save work must be pressed
again after subsequent edits; progress-only autosync does not back up review text.

Dysphagia and Practice retrieval totals follow Aphasia's database-arm counting
rules: current title/abstract inclusions are reports sought; explicit full-text
`exclude / not_retrieved` decisions are not retrieved; only resolved full-text
inclusions and eligibility exclusions are assessed. Pending and unsure/conflicting
full-text decisions remain separate. A missing PDF or an unfinished assessment
alone does not establish non-retrieval. Dysphagia offers the same full-text-only
not-retrieved reason. Counts deduplicate reviewer records per paper and refresh
with saved screening decisions.

## Search pages

`searchPage` in `explorer/chapter-presentation.js` supplies the shared question,
count-table, expandable database-record and download layout. Aphasia adapts its
executed-search register in `explorer/app.js`; Dysphagia adapts its import manifest
and prepared queries in `staging/stroke/web/dysphagia-search.js`. Imported counts
must never be labelled database hits, and prepared queries must not be presented
as verified executed queries. Missing counts remain unreported.

Dysphagia's preferred address is `https://dysphagia-kb.app/#/search/`. The public
worker serves the Dysphagia chapter at that domain's root; Stroke KB retains its
landing page at `https://stroke-kb.app/`. Existing `/dysphagia/search/` links forward
to the search view, and `#/searches` remains an alias. The original query generator,
export instructions, RIS converter and browser-local log are retained at
`/dysphagia/search-tools/`; the local storage key is unchanged. Old worksheet
section anchors forward to the corresponding tools section. Aphasia's existing
`https://aphasia-kb.app/#/searches` address remains unchanged.
