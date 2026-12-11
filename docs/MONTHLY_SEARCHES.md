# Monthly bibliographic searches

This workflow maintains reference discovery for the living review. It finds new
references and puts them in front of a person for title/abstract screening. It is
not a full-text mining service and does not approve papers or findings.

Two sources feed it:

- **PubMed**, re-queried by GitHub on the first of each month.
- **Saved database alerts** (Scopus, Embase, Web of Science, and CINAHL, APA
  PsycINFO and MEDLINE on EBSCOhost), which the databases send by email or RSS
  when they have new records. These are collected every day.

## Common core databases

From 11 December 2026 every chapter (Aphasia, Dysphagia, Practice) is searched in
the same six core databases: **PubMed, Scopus, APA PsycINFO, Embase, CINAHL and
Web of Science**. The policy is `coverage_policy` in
`screening/monthly-alerts.json`. It lists the core databases and, per chapter, the
searches each of them must run (the PubMed question searches, and the combined
search the saved alerts use).

A core database counts as searched for a chapter only when every one of its
searches is running:

| Source | Counts as searched | Is a gap |
| --- | --- | --- |
| PubMed | the search is configured and its newest run completed | no search defined, newest run failed, no run recorded |
| Saved alert | registry entry is `active` and not past `expires` | `draft`, `not_set_up`, expired, or no entry |

A gap is never counted as coverage. It is named in three places: the Coverage
page ("Core databases: INCOMPLETE. 3 of 6 …"), the scope sentence of every
delivery (`delivery.json`, `summary.txt`, and from there the email), and the
audit stored as `coverage` in `explorer/monthly-search.json`. A report without an
audit says so; it is not read as full coverage. An active alert that has not
delivered anything yet is counted, and reported as unconfirmed.

Databases outside the core are additional sources. They are kept and reported
with their own status: Cochrane CENTRAL and Cochrane reviews for Dysphagia (not
set up), MEDLINE on EBSCOhost for Practice (active). An additional source never
stands in for a core database.

Check coverage at any time:

```sh
python scripts/monthly_alerts.py coverage            # table of every core search, gaps marked GAP
python scripts/monthly_alerts.py coverage --strict   # exits 1 while any core database is not searched
python scripts/monthly_alerts.py coverage --publish  # also refreshes the registry copy and audit on Coverage
```

Current state (11 December 2026):

| Chapter | Core databases searched | Gaps |
| --- | --- | --- |
| Aphasia | 3 of 6: PubMed, Scopus, APA PsycINFO | Embase, CINAHL, Web of Science are draft translations (see below) |
| Dysphagia | 6 of 6 | none |
| Practice | 6 of 6 | none |

Of the 19 active saved alerts, the published delivery history does not yet show a
delivery from any. Their set-up stays unconfirmed until each has delivered once;
`coverage` lists them as *awaiting first alert*.

`tests/test_monthly_alerts.py` pins this state. A new gap, a removed entry, a
second entry for one search, or a draft promoted without the steps below fails
the tests.

## Schedule and modes

`monthly-search.yml` runs in one of two modes:

| Mode | When | What it does |
| --- | --- | --- |
| `full` | 09:00 Australia/Brisbane on the first of the month | PubMed re-queries, plus everything `alerts` does |
| `alerts` | 06:17 Brisbane every day | Collects saved-alert emails, RSS feeds and uploaded exports; stops if none are pending |

A manual run takes a `mode` input. `auto` (the default) means `full` on the first
of the month in Brisbane and `alerts` on any other day; choose `full` to force the
PubMed re-queries. Scheduled execution can be delayed by GitHub.

## PubMed

PubMed repeats every current Aphasia question query, the Dysphagia pilot query,
and the Practice PubMed queries preserved in the import manifest. Full eligible
publication ranges catch late indexing. Pilot/history-verification labels remain
in each run report. Historical gap searches are targeted supplements, not monthly
question searches.

The first successful run establishes an identifier baseline and reconciles all
results against the existing chapter registers. Query changes and older states
without a reconciliation marker also receive this check. Only records absent from
the register enter screening; existing decisions are preserved. These additions
are new to the queue, not necessarily newly published. Subsequent runs stage newly
matching PMIDs. The reconciliation marker is persisted only after delivery succeeds.
Cross-strategy matches within a chapter share one record and retain all query
provenance. Chapter queues stay separate.

Incomplete retrievals fail visibly and retain the last successful state. The
`monthly-search-state` branch contains only PMIDs, query fingerprints and successful
search dates.

## Saved alerts

`screening/monthly-alerts.json` is the registry of saved alerts: one entry per
alert with its chapter, database, platform, strategy, alert name, exact query and
status. Queries of active entries are checked by `tests/test_monthly_alerts.py`
against their sources (the locked Aphasia protocol, the Practice import manifest,
the Dysphagia search page), so the registry cannot drift from them.

| Status | Meaning |
| --- | --- |
| `active` | The saved alert exists in the database; its records are imported |
| `draft` | A translation awaiting validation; never imported; a coverage gap when the database is core |
| `not_set_up` | No alert exists yet (Dysphagia CENTRAL and Cochrane reviews); a coverage gap when the database is core |

Coverage shows each alert as *connected*, *awaiting first alert*, *partial — full
export needed*, *draft* or *not set up*.

The registry never contains the inbound alert address or a feed address.

### Alert emails

Alert emails reach the pipeline through Cloudflare Email Routing:

1. In Cloudflare (Email Routing for `aphasia-kb.app`), create one custom address
   with a long random local part and route it to the `portal-mailer` Worker.
2. Store that address as the Worker secret. It is never written to the repository:

   ```sh
   cd portal/mailer && npx wrangler secret put ALERT_RCPT
   ```

3. Make the alerts reach that address, either by adding it as a recipient of each
   saved alert in the database, or by an Outlook rule that redirects the alert
   emails from the UQ mailbox.

The Worker (`portal/mailer/inbound.js`) rejects mail for any other recipient and
mail over 10 MiB. It stores the raw message and a small envelope in the private
bucket and does nothing else:

- From a database vendor's domain (Clarivate, Elsevier, EBSCO, Wiley, Cochrane),
  and authenticated for that domain: stored in `monthly-alerts/inbox/`.
- Sent by `m.massontrottier@uq.edu.au` (a manual forward), and authenticated for
  that sender's domain: stored in the inbox. Other people can be allowed by exact
  address with the `FORWARD_ALLOWLIST` variable; a whole domain is never allowed.
- Anyone else: stored in `monthly-alerts/quarantine/` without a reply or bounce.

A `From` line that names a vendor proves nothing; anyone can write one. The
Worker therefore trusts a sender only on the word of the receiving mail server:

- The `From` header must hold exactly one address. Two addresses, two `From`
  headers or a header that can be read two ways are quarantined.
- The topmost `Authentication-Results` header must come from the receiving server
  (Cloudflare Email Routing, `mx.cloudflare.net`; others can be named in
  `AUTH_SERVERS`) and show a pass aligned with the sender's domain: `dmarc=pass`,
  or `dkim=pass` / `spf=pass` for that domain or a subdomain of it.
- An explicit failure (`fail`, `softfail`, `permerror`), a pass for some other
  domain only, a header written by another server, or no header at all are
  quarantined. The envelope records which (`auth`, `quarantine_reason`).

Quarantined mail is never copied or delivered; release it once checked (below).
An Outlook rule that changes a message on its way (for example by rewriting its
links) can break the vendor's signature; such mail is held. Adding the alert
address as a recipient in the database is the reliable route.

The same message delivered twice, even at the same moment, is stored once: the
Worker claims each message with a create-only write before it stores or forwards
anything.

An authenticated vendor alert that arrives directly is also copied to the UQ
inbox. Mail that came through UQ, or that the Worker has already forwarded, is
not sent back, so a redirect rule cannot create a loop. Set
`FORWARD_VENDOR_COPY = "false"` in `portal/mailer/wrangler.toml` if the UQ inbox
already receives every alert.

Forwarding by hand works both ways: forward as an attachment, or use Outlook's
ordinary Forward. Microsoft Safe Links wrappers are removed from record links.

### EBSCOhost RSS feeds

EBSCOhost alerts also publish an RSS feed. The feed address is a secret (anyone
who has it can read the alert), so it is kept outside Git, keyed by the alert id
from the registry, in either place:

- the GitHub Actions secret `ALERT_RSS_FEEDS`, as JSON:
  `{"practice-medline-q1": "<feed address>", ...}`
- the private object `monthly-alerts/feeds.json` in `stroke-aphasia-kb-pdfs`,
  with the same shape.

Each run reads every feed, stages items it has not delivered before, and ignores
the `No records found` placeholder EBSCOhost serves until the first update.

A feed says which alert it is in its own title and description. A feed that names
a draft alert, names a different alert from the one it is filed under, or gives
conflicting signals is refused and reported as a failed feed, whatever the
configuration says. A draft alert cannot be imported by filing its feed under an
active alert's id.

Feed addresses are never written to results, logs, coverage or candidate records.
Every configured address is removed in any spelling and whatever its path looks
like, including an address that carries its secret in the query string.

EBSCOhost alerts and their feeds **expire on 10 December 2027** unless renewed in
EBSCOhost. The monthly email says so, and warns from 45 days before.

### Uploading a complete export by hand

An alert email can list only some of the new records (Scopus shows at most 25).
Such an alert is delivered as *partial — full export needed*, and the monthly
email names it. Export the complete result set from the database as RIS, NBIB or
CSV and upload it for that alert:

```sh
python scripts/monthly_alerts.py --wrangler portal/node_modules/.bin/wrangler \
    import --alert practice-scopus-q1 --file ~/Downloads/scopus.ris
```

The file goes to the private inbox and the next run delivers it. Records already
delivered from the partial email are recognised and not added twice. `--dry-run`
only counts the records in the file. Draft alerts cannot be imported. The same
file uploaded for two alerts is two deliveries, one per alert.

A file that is not empty but holds no readable record (a saved error page, a RIS
file without record markers) is refused; it is never read as "nothing new". A
file in which some rows cannot be used (no title, or lines outside any record) is
delivered as *partial*, with the number of rejected rows in the run summary.
Export it again to complete the alert.

### Alerts that cannot be identified

A message is tied to a saved alert by the query text it quotes (within the
sender's platform), then by the alert name or an alias from the registry. If that
does not give exactly one active alert — no match, several matches, conflicting
signals, or a draft alert — the message is moved to `monthly-alerts/quarantine/`
with the reason, and the run summary and email report it. Nothing is guessed.

After checking a quarantined message, return it to the inbox, naming the alert if
the message itself does not:

```sh
python scripts/monthly_alerts.py --wrangler portal/node_modules/.bin/wrangler \
    release <message id> --alert practice-cinahl-q1
```

If an alert was renamed in the database, add the new name to `aliases` in the
registry instead.

### What is done to alert records

- **Journal or snippet.** A Web of Science alert lists a title, a journal and a
  cut-off piece of the abstract. A line that could be abstract text (it ends in an
  ellipsis, is longer than a journal name, or reads as a sentence) is never taken
  for the journal: the journal stays empty and the text stays with the private
  abstract. The link under the list ("view all results") is not a record link and
  is not kept.
- **Missing details.** Alert emails often carry only a title, a journal and a cut-off
  snippet. Europe PMC, PubMed, Crossref and OpenAlex are asked, in that order, for
  the DOI, PMID and abstract. A record with a DOI is matched on that exact DOI. A
  record without one is matched only on the exact title and journal (and year, when
  known), only when a provider returns a single such work, and only while every
  provider agrees. An identifier the database sent is never replaced. When a
  provider's DOI or PMID disagrees with the database's, or two providers disagree,
  nothing at all is copied from the result in question (no abstract, authors, year
  or journal) and the record is flagged for a person. Only an empty or cut-off
  abstract is replaced.
- **Publication window.** Applied after the missing details are filled, so a
  title-only record whose year an open index supplies is judged on that year. A
  record with a known year before the chapter's first eligible year (2000 for
  Aphasia and Dysphagia) is counted and set aside. A record with no year is
  admitted for a person to judge.
- **Duplicates.** The inbox is read in the order messages were received. Each
  delivered message is recorded in `monthly-alerts/ledger.json` under its
  Message-ID and under a fingerprint of what it says (subject, text and
  attachments, without the transport headers that differ between routes). The
  same alert arriving twice, directly and by forward, with or without a
  Message-ID, is filed without a second delivery.

Messages are moved out of the inbox (to `monthly-alerts/archive/`) only after the
delivery commit has been pushed. A run that fails before that leaves the inbox as
it was, and the next run starts again.

The email parsers for Scopus, Embase and EBSCOhost were written from the vendors'
described layouts before a first real alert had arrived. A message whose records
cannot be read is delivered as *partial*, never as "no new records"; check the
first alerts of each database against the database itself.

## Automatic screening delivery and coverage

Every run reconciles the new references against each chapter's existing screening
register before delivery. A shared DOI or PMID decides, and so does a shared
database accession number within one database (Scopus EID, Web of Science UT,
Embase PUI, EBSCOhost AN); two different accession numbers of one database are two
records. Otherwise the normalised title must be equal with no conflicting
identifier, year or first-author family name (`Smith J`, `Smith, John` and
`John Smith` agree; `John Smith` and `John Palazzo` do not); a title-only alert
record matches on a title of at least 25 characters. Records found by several
databases in one run become one candidate that lists every source. A paper that
monitoring already delivered gains the new source, and its decisions are not
touched. New candidates appear before the existing title/abstract backlog. No human
decisions or evidence approvals change.

A title match must point to one paper. When a title-only record fits several
register records that are not the same paper (the same title in different years),
it is not merged into the first of them: it is admitted on its own, marked
`ambiguous_match`, for a person to resolve. Later copies of the same alert join
that record instead of adding more.

New Dysphagia and Practice candidates get an identifier derived from the PMID,
else the DOI, else the database accession number, else title, year and first
author, so a retry gives the same identifier.

Aphasia's additional bibliographic register is `screening/monthly-candidates.json`;
normal screening records take precedence when decisions have been applied. Its
incremental search records live in `screening/monthly-searches.json`, one per
PubMed strategy and run and one per alert message, under the true database.
Dysphagia and Practice use a separate private `monthly/records.json` overlay; their
D1 reviewer state is never replaced.

`explorer/monthly-search.json` records deliveries and counts by chapter and run,
and a copy of the alert registry without queries. A push with the existing portal
publication credential rebuilds public coverage and the Aphasia portal. The shared
Coverage page shows the newest result of every search, so a daily alert run does
not hide the monthly PubMed run. Baseline reconciliation reports how many records
were checked and how many were missing from the register. Only newly admitted
records contribute additional baseline-reconciliation counts, avoiding counting
the full historical result set twice.
New candidates are not studies included in the review.

Coverage reads the newest result of each alert by its own date. An alert that
once listed only some of its records stays *partial — full export needed* until a
complete manual export for it arrives; a later complete email does not bring the
missing records and does not clear the flag.

Delivery must succeed before the PubMed watermark is persisted and before alert
messages are filed. Retry counts use the run ID; already delivered candidates
retain their IDs, including short, non-Latin and title-only Aphasia records, which
are recognised by their discovery provenance or their title when they come round
again. Missing private baseline chunks stop delivery instead of treating the
register as empty. A failed query retains its previous watermark while successful
queries can still be delivered. Check the Actions run if coverage stops updating.

Delivery stores new records in the private bucket before its commit is pushed. If
every push fails, the run id never appears in `explorer/monthly-search.json`. The
next run, of either mode and also on a day with no pending alert, finds those
records, delivers them under its own run id (`recovered_from_run` keeps the first
one) and includes them in `screening-candidates.json`, the PDF search and the
counts.

## Privacy boundaries

`micmas/stroke-aphasia-kb` is public, and so are its workflow artifacts and logs.

| Material | Where it lives |
| --- | --- |
| Raw alert emails, RSS files, uploaded exports | Private bucket only (`monthly-alerts/`) |
| Inbound alert address, feed addresses | Worker secret, Actions secret or private bucket; never Git, results or logs |
| Abstracts from Scopus, Embase, Web of Science, EBSCOhost | Private bucket only (`monthly/records.json`, `monthly/runs/<run>/screening-candidates.json`) |
| Titles, authors, journal, DOI/PMID, source and search provenance | Git (Aphasia overlay) and artifacts |
| PubMed abstracts | Artifacts (90 days) and the private bucket; not Git |

Everything public passes through one projection (`public_safe` in
`monthly_delivery.py`): the files committed to Git and the results folder uploaded
as an artifact. It withholds every abstract that did not come from PubMed, empties
a journal field that could hold abstract text, drops private keys, and removes
every configured feed address. The Git overlay then drops abstracts altogether.
`monthly_delivery.py --sanitize-artifact` applies it to the results folder and
removes anything that is not a JSON or text report. That step reads the feed
addresses from the Actions secret and the private bucket; if it fails, nothing is
uploaded.

## Automatic PDF search

After delivery, the open-access collector looks for a licensed open-access copy of
each new candidate for up to 30 minutes:

```sh
python scripts/collect_open_access.py --candidates-file monthly-results/screening-candidates.json \
    --summary-out monthly-results/pdf-summary.json --minutes 30
```

Its per-chapter counts (attempted, available, not found, to retry, excluded) are
attached to the run in `explorer/monthly-search.json` and shown on Coverage and in
the email. Records left to retry or not found are a normal result. A hard failure
of the search does not undo the delivery or the filing of alert messages, and a
summary it wrote is still attached, but the run is marked failed so that it is
seen. The step also receives `OPENALEX_API_KEY`, `R2_ACCESS_KEY_ID` and
`R2_SECRET_ACCESS_KEY` when those secrets exist; all three are optional.

## Email summaries

The Cloudflare mailer checks daily at 12:30 Brisbane. The first email of a month
is the summary, sent to `m.massontrottier@uq.edu.au` once a delivery has been
recorded. After that it sends at most one update a day, and only when a run it has
not yet reported added papers, delivered a partial alert, set a message aside or
failed. The receipt (`monthly/email/<month>.json` in the private bucket) lists the
runs already reported and is stored only after sending succeeds, so a failed send
is retried the next day. As with email generally, an interruption between
successful sending and receipt storage can cause a duplicate message.

## Local screening suggestions

The local worker downloads artifacts from completed main-branch runs (including
partial search failures) hourly while the Mac is on, writes resumable suggestions
outside the repository, and never executes downloaded code. It uses the configured
local screening model, defers while another model is loaded, and marks missing
abstracts unsure. Suggestions never change decisions.

```sh
python scripts/monthly_screen_local.py --workspace ~/Documents/agent-work/stroke-aphasia-kb/monthly-searches
```

The worker reads `screening-candidates.json`, the newly admitted queue records with
their portal IDs. Licensed abstracts are not in the artifact; the worker fetches
the run's complete copy from the private bucket with the signed-in Wrangler
(`npx wrangler login`, or set `STROKE_KB_WRANGLER`). A record whose abstract was
withheld waits until that copy supplies it; it is never suggested as "no abstract".
Daily runs with nothing pending upload no artifact and are settled without a
download.

A run is settled only on complete data. A download that did not finish, or a
candidates file that is missing after a delivery or cannot be read, is fetched
again on the next poll instead of being recorded as "no candidates".

The Mac must be awake, signed in to GitHub, and able to reach Ollama; GitHub
discovery, portal delivery, coverage and email do not depend on the Mac.

## Draft Aphasia translations (pending protocol v7)

The locked Aphasia protocol (v6, `screening/strategies.yaml`) has strings for
PubMed, Scopus and APA PsycINFO only. The registry holds draft translations of the
combined question search for the three other core databases. These are the three
gaps in Aphasia's core coverage:

| Registry id | Database | Derived from |
| --- | --- | --- |
| `aphasia-web-of-science` | Web of Science Core Collection | Scopus string; `TITLE-ABS-KEY` → `TS=`, `DOCTYPE(re)` → `DT=(Review)` |
| `aphasia-embase` | Embase.com | Scopus string; `:ti,ab,kw` fields, `[review]/lim`; no Emtree headings yet |
| `aphasia-cinahl` | CINAHL (EBSCOhost) | Scopus string; `TI`/`AB` fields; publication-type limiter unverified; no CINAHL headings yet |

These are mechanical translations of the locked Scopus string: the same eight
question searches, the same terms (a test compares the term sets), different
field syntax. They are **not part of the protocol**, have not been run, have no
saved alert, and are not imported even if an alert with that name arrives. The
exact strings are the `query` values of those registry entries.

### What is still needed for each draft

None of this can be done from the repository; it needs a signed-in session in
each database.

1. **Run the string once in the database** and record the hit count, date,
   platform and any syntax warning. Points to check:
   - Web of Science: Core Collection, Advanced Search. Confirm `DT=(Review)` is
     accepted and that quoted phrases with a wildcard (`"naming impairment*"`)
     run as phrases. Record the indexes and years of the subscription.
   - Embase.com (not Ovid): confirm `[review]/lim`, the `:ti,ab,kw` field list
     and quoted phrases with a wildcard. Decide whether to add Emtree headings
     (aphasia, cerebrovascular accident, the imaging headings); the Practice
     Embase strings use `'aphasia'/exp`, this draft does not.
   - CINAHL: confirm the three `PT` values (`Review`, `Systematic Review`,
     `Meta Analysis`) exist as written in the subscribed edition. Decide whether
     to add CINAHL headings (`MH "Aphasia+"`, stroke headings).
2. **Benchmark** the result against the Aphasia benchmark set, as for the v6
   strings (docs/SCREENING.md).
3. **Amend the protocol to v7**: add the validated `embase`, `cinahl` and
   `web_of_science` strings to every question strategy in
   `screening/strategies.yaml`, bump `version`, record the amendment, commit.
   The combined `all_questions` search for a database exists only when every
   question strategy has a string for it.
4. **Create the saved alert** in the database under the registry `name`, with
   email delivery to the alert address (and, for CINAHL, note the RSS feed
   address in the private feed list under `aphasia-cinahl`). Publication years:
   no upper limit. A lower limit of 2000 may be set in the database; records
   before 2000 are set aside on import either way.
5. **Update the registry entry**: `query` (and `query_sha256`) to the amended
   string, `status: active`, `set_up`, `expires` (EBSCOhost), and remove
   `translated_from`. Then update the two tests that pin the drafts
   (`KNOWN_GAPS` and `test_aphasia_translations_stay_drafts_until_the_protocol_is_amended`)
   and run `python scripts/monthly_alerts.py coverage --publish`.

A historical catch-up search in each new database (2000 to the alert's set-up
date) is a separate import with `screen.py import`; a saved alert only brings
records added after it was created.

## Subscription databases: access and vendor guidance

UQ access to the website does not prove search API entitlement, and no database
API secrets are configured; saved alerts are used instead. Preserve the exact
query, database/platform, limits, alert name and setup date. Avoid fixed upper
publication dates that would freeze future alerts.

Verified vendor guidance (10 December 2026):

- Scopus saved searches and email alerts: https://www.elsevier.support/scopus/answer/how-do-i-manage-my-saved-searches
- Scopus alert emails show the first 25 matches and link to remaining results: https://www.elsevier.support/scopus/answer/how-are-alerts-used-in-scopus
- Embase saved searches and alerts: https://www.elsevier.support/embase/answer/how-do-i-set-up-manage-import-and-share-my-email-alerts
- Web of Science saved searches and alerts: https://webofscience.zendesk.com/hc/en-us/articles/20016493256721-Saved-Searches-and-Alerts
- Elsevier requires entitlement beyond merely holding a key; Embase search/retrieval is access-controlled: https://dev.elsevier.com/api_key_settings.html
- Elsevier off-network API access can require an institutional token: https://dev.elsevier.com/support.html

UQ's text-analysis guidance confirms ScienceDirect API access but does not establish
entitlement to these bibliographic search APIs:
https://guides.library.uq.edu.au/tools-and-techniques/text-mining-and-analysis/sources-of-text-data

Ask UQ Library which subscriptions permit scheduled bibliographic reference and
abstract retrieval for a living systematic review, whether personal saved searches
can send complete RIS/NBIB updates, and whether API credentials can operate from
GitHub-hosted servers or require a UQ network. Full-text harvesting, model training
and redistribution are not requested. Local title/abstract triage is a separate
review step; confirm any relevant licensed-abstract use conditions separately.
