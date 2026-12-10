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
