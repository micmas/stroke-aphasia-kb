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
approved findings. The private Drafts tab links to each report and its audit.

Coverage reads live aggregate decisions from D1 and the synced review index from
R2. It refreshes every 30 seconds while open. It never returns reviewer identities,
notes, titles, or source content. Conflicting decisions count as unresolved;
full-text totals require current title/abstract inclusion. Unreported totals remain
blank. Local work becomes visible only after a successful sync; a saved file alone
cannot update a remote website.
