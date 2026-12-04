# Dedicated Dysphagia review

`review.dysphagia-kb.app` is a separate Worker, Access application and private R2
bucket (`dysphagia-kb-private`). It does not use the Aphasia review register, bucket
or inbox. The review page and every asset require a valid Dysphagia Access JWT.
With no Access audience configured, the Worker refuses all requests with 503.

Build with `python scripts/build_dysphagia_review.py`; deploy with
`portal/node_modules/.bin/wrangler deploy --config deployment/dysphagia-review/wrangler.toml`.
The `dysphagia-review` workflow rebuilds after relevant changes on main.

Screening bundles live under `screening/` in this chapter's private R2 bucket.
Future PDFs/uploads belong in this bucket too. The existing Dysphagia-only D1
database retains the historical name `dysphagia-screening-staging` to preserve
saved decisions and audit events. The preview and production review see the same
per-reviewer saved decisions. Save unsent browser-local choices on the original
preview before switching hosts.

Original exports remain unchanged in OneDrive. No extracted findings or included
papers are created by deploying this review workspace.

## Local review aids → private online drafts

Completed Dysphagia `kb.py review` batches automatically call
`scripts/sync_review_aids.py` after saving their review aids. For an earlier batch,
or to retry a failed upload:

```
.venv/bin/python scripts/sync_review_aids.py /absolute/path/to/dysphagia-batch --upload
```

Use a signed-in Wrangler installation (`--wrangler /path/to/wrangler` if needed).
Without `--upload`, this validates and measures the package without writing online.
The command verifies original PDF hashes, packages referenced PDFs/table images,
compresses HTML/JSON losslessly, verifies uploaded bytes, then updates the private
review index. A failed upload leaves the previous index in place. Source review,
approval, and publication remain separate: these files are **review aids**, not
approved findings. The private Drafts tab opens the shared finding reviewer, with original reports and audits available as supporting records.

Coverage reads live aggregate decisions from D1 and the synced review index from
R2. It refreshes every 30 seconds while open. It never returns reviewer identities,
notes, titles, or source content. Conflicting decisions count as unresolved;
full-text totals require current title/abstract inclusion. Unreported totals remain
blank. Local work becomes visible only after a successful sync; a saved file alone
cannot update a remote website.

## Shared finding review

Dysphagia packets now supply data to the **same** `draftsList`, `draftView`,
`findingCard`, passage editor and PDF viewer in `portal/web/app.js` used by Aphasia.
`chapter-drafts.js` adapts packet data; `review-priority.js` supplies chapter topic
labels. The standalone report is archival material, not the primary review UI.

`build_review_packet.py` creates a source-bound `reviewer.json` alongside each
synced packet. It preserves literal quotations, pages, original proposal/audit
links and unresolved checks. Model measurement passages are never presented as
verified instrument names. Changing the proposal, audit or PDF changes its digest.

`/api/draft-reviews` saves the signed-in reviewer's corrections, passage checks,
source resolutions and assessment in private D1 storage, with optimistic revision
checks and an append-only event history. Reloading restores sent work; unsent
browser work stays local. Each save is bound to the current source packet.
Approval requires a configured approver, every passage checked, agreement with the
finding, explicit source-check notes and no unresolved missing-evidence marks.
A saved approval is a reviewer assessment: this endpoint does not publish findings
or alter the source proposals. Publication remains a separate step.

Before the first deployment, provision the draft-review tables once with an
authorised setup session:

```sh
portal/node_modules/.bin/wrangler d1 execute dysphagia-screening-staging --remote --file deployment/dysphagia-review/draft-reviews.sql --config deployment/dysphagia-review/wrangler.toml
```

Routine CI deployment builds and publishes the Worker without importing database
schema. The existing tables and review records stay in place; the deployment
credential does not need database-administration permission. Apply future schema
migrations explicitly before deploying code that requires them.
