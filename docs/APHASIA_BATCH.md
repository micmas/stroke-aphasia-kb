# Extract only new Aphasia papers

Run this from any terminal folder on the current Mac, once other model jobs finish:

```bash
/Users/uqmmasso/GITHUB/extract-aphasia.command
```

In a checkout, the equivalent is `./extract-aphasia.command`. The launcher finds
the existing Python environment and uses the established two extractors
(`gemma4:31b`, `qwen3.8:27b`) plus a different reviewer (`gemma4:26b`). It creates a
new folder, prepares the cohort, runs extraction and generates provisional review
packets. It prints stage and paper progress and the folder containing the results.
It never approves findings, changes source PDFs, publishes or pushes research data.

## What counts as new

The paper must be registered, have a prepared local main PDF, and be included at
full text in the **locally applied Aphasia screening register**. Database records
also require title/abstract inclusion; the established hand-picked-paper exception
is preserved. The latest applied decision at each stage is used; superseded
exclusions or unsure decisions do not override a later reopening and inclusion.
Current excluded/unsure papers are not queued. Unapplied local
portal screening records are held until applied. Decisions still only on the
website must be applied and brought into the primary checkout first; the launcher
does not fetch, apply, register, download, rename or OCR papers automatically.

The launcher reads the primary checkout associated with the Git worktree, including
current local drafts, rather than the new feature branch's older research data.
It skips papers with an existing draft, published finding, refusal, retired draft,
annotated extraction artifact, extraction-log entry, or previous extraction attempt.
Previous batch status and standalone extraction metadata are checked under
`~/Documents/agent-work/stroke-aphasia-kb/` and the primary checkout's `logs/`.
Citation keys, screening IDs, DOIs and exact PDF checksums connect known identities;
fuzzy titles are not used. Renaming or replacing the PDF does not make a previously
processed paper new. Duplicate identities within the selected cohort run once.

Failed or interrupted attempts are **recovery work**, so this command does not
silently restart them. Completed extraction awaiting review is also not new.
A preparation-only preview does not count as a previous attempt. The default
history folders must remain accessible; unreadable history stops preparation
instead of assuming all papers are new. If your previous runs are elsewhere,
include them with the advanced preparation script's repeatable `--history-dir`
option before running a batch. History cannot detect deleted or undisclosed runs.

Each `manifest.json` records selected papers, `skipped_existing` with the reasons
and evidence paths, pending sources, screening records and source checksums.
Results are saved under
`~/Documents/agent-work/stroke-aphasia-kb/aphasia-batch-<date>-<unique suffix>/`.
Open each paper's `review.html` in its `review/` subfolder. Saved packets still need
whole-paper source review; “finished” does not mean clinical validation.

## Preview or limit a batch

```bash
/Users/uqmmasso/GITHUB/extract-aphasia.command --preview
/Users/uqmmasso/GITHUB/extract-aphasia.command --limit 3
```

Preview only writes a selection report and can run while Dysphagia is extracting;
it does not contact Ollama or Cloudflare. Normal execution refuses to compete with
an existing extraction, review or PDF-preparation job. Leave the code, model weights
and source PDFs unchanged until the batch finishes.

The 30 November 2026 local preview found 19 new papers, skipped 139 previously
processed/attempted papers and had no pending sources. This is a point-in-time
selection, not a permanent queue or scientific completeness assessment.

For an interrupted batch, use the [individual extraction and review commands](HOWTO.md)
with its preserved manifest and compatible checkout. Do not edit its frozen files
or use a new-paper launch to force re-extraction. Changes to the extractor do not
automatically queue old studies again.
