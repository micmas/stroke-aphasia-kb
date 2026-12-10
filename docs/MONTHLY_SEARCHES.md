# Monthly bibliographic searches

This workflow maintains reference discovery for the living review. It is not a
full-text mining service and does not approve papers or findings.

GitHub runs `monthly-search.yml` at 09:00 Australia/Brisbane on the first of each
month (scheduled execution can be delayed by GitHub). Manual runs are supported.
PubMed repeats every current Aphasia question query, the Dysphagia pilot query,
and the Practice PubMed queries preserved in the import manifest. Full eligible
publication ranges catch late indexing. Pilot/history-verification labels remain
in each run report. Historical gap searches are targeted supplements, not monthly
question searches.

The first successful run establishes an identifier baseline. It does not label
all historical hits as new. A query change establishes a fresh baseline and needs
an explicit historical catch-up review. Subsequent runs stage newly matching PMIDs.
These are new to the monitor, not necessarily new to the chapter's private portal
register; reconcile against that register before import. Cross-strategy matches
within a chapter share one record and retain all query provenance. Chapter queues
stay separate. No records are automatically inserted into the portal yet.

Incomplete retrievals fail visibly and retain the last successful state. The
`monthly-search-state` branch contains only PMIDs, query fingerprints and successful
search dates. GitHub artifacts contain PubMed candidate metadata/abstracts and a
coverage report, retained for 90 days. No licensed database exports are uploaded.
The local worker downloads artifacts from completed main-branch runs (including partial search failures) hourly while the Mac is on,
writes resumable suggestions outside the repository, and never executes downloaded
code. It uses the configured local screening model, defers while another model is
loaded, and marks missing abstracts unsure. Suggestions never change decisions.

Run locally:

```sh
python scripts/monthly_screen_local.py --workspace ~/Documents/agent-work/stroke-aphasia-kb/monthly-searches
```

## Subscription databases and saved alerts

UQ access to the website does not prove search API entitlement. No database API
secrets were configured when this workflow was introduced. Scopus, Embase,
PsycINFO, CINAHL, Web of Science and the Dysphagia Cochrane sources remain explicitly
blocked in the API coverage report. This is not a zero-results claim.

Prefer database-native saved searches with recurring email alerts for these
sources. Preserve the exact query, database/platform, limits, alert name and setup
date. Avoid fixed upper publication dates that would freeze future alerts. Alert
emails may contain only a subset of results; retrieve complete new-result exports
before importing. Alerts repeat searches without Codex or a running Mac, but do not
by themselves guarantee automatic complete exports.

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

## Automatic screening delivery and coverage

The monthly job now reconciles newly detected PubMed references against each
chapter's existing screening register before delivery. Exact identifiers and
compatible title/year/author matches prevent repeated imports; conflicting
identifiers remain separate for assessment. New candidates appear before the
existing title/abstract backlog. No human decisions or evidence approvals change.

Aphasia's additional bibliographic register is `screening/monthly-candidates.json`;
normal screening records take precedence when decisions have been applied. Its
incremental search records live in `screening/monthly-searches.json`. Abstracts
remain in the private bucket. Dysphagia and Practice use a separate private
`monthly/records.json` overlay; their D1 reviewer state is never replaced.

`explorer/monthly-search.json` records deliveries and counts by chapter and run.
A push with the existing portal publication credential rebuilds public coverage
and the Aphasia portal. The shared Coverage page shows monthly updates and marks
subscription imports as not connected. The first baseline adds no historical
backlog. New candidates are not studies included in the review.

Delivery must succeed before the discovery watermark is persisted. Retry counts
use the run ID; already delivered candidates retain their IDs. Missing private
baseline chunks or candidate-ID collisions stop delivery instead of treating the
register as empty. A failed query retains its previous watermark while successful
queries can still be delivered. Check the Actions run if coverage stops updating.

The Cloudflare mailer checks daily at 12:30 Brisbane and sends one summary per
calendar month, after a delivery has been recorded, to
`m.massontrottier@uq.edu.au`. It uses Email Routing's verified destination and
stores the receipt in R2 only after sending succeeds. A later manual run in the
same month updates Coverage but does not send another monthly email. Delivery
failure leaves the email unsent for retry. As with email generally, an interruption
between successful sending and receipt storage can cause a duplicate message.

The local model worker prefers `screening-candidates.json`, containing only the
newly admitted queue records with their portal IDs. Suggestions stay local and
non-binding. The Mac must be awake, signed in to GitHub, and able to reach Ollama;
GitHub discovery, portal delivery, coverage and email do not depend on the Mac.
Native subscription alerts still arrive separately and require import; they are
not included in automatic paper-addition totals.
