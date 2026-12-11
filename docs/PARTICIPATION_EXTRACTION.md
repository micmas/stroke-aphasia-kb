# Participation and lived experience: extraction prototype

**Status: initial software adaptation, not validated for a full batch.** Synthetic
tests cover source preparation, two independent extraction passes and the separate
Participation review contract. No real-model Participation pilot has been run.
The active Dysphagia batch remains on its original checkout and code.

The user-facing chapter name is Participation. Collection, screening and PDF
storage still use the existing internal name `practice`: the same separate D1
database, private bucket, `PLE-…` record identities and `practice/` incoming folder.
Nothing is migrated or renamed in Cloudflare. Preparation freezes those records
with `chapter: participation` and stable `PLE_…` citation keys; it does not expand
the population or reclassify screening decisions.

## What has been adapted

The [versioned interpretation rules](extraction/participation.md) distinguish
participation from impairment and task performance, and preserve source-defined
constructs, stakeholders, settings and methods. WHO ICF and Cochrane qualitative
evidence-synthesis guidance informed the rules; neither supplies missing paper data.

The two independent extractors preserve original passages and literal table
readings, including qualitative accounts. A dedicated reviewer can propose:

- Quantitative results, including nulls.
- Authors' qualitative themes and participant accounts as separate evidence.
- Explicit mixed-methods integration and author interpretations.
- Unresolved findings without inventing statistical results.

Each proposal links original passages for the construct, instrument, respondent,
setting, timing, barriers/facilitators, intervention/support, analysis method,
participant quotations, author themes/interpretations and limitations. Text is
copied from declared source IDs. These are evidence selections, not validated
numeric values or thematic interpretations. No predictor/outcome pair or p-value
is required for a qualitative account, and quotation counts are not prevalence.
Self-report, proxy reports and caregivers' own experiences need separate checking.

Every source passage receives accounting, possible omitted results are flagged,
and the original tables/images remain available. Method links are currently
window-local and may miss details elsewhere in the paper. Human source review
must check the whole Results section, tables, figures, divergent accounts and
stakeholders; counts of proposals or matching text are not accuracy estimates.
No automatic canonical mapping, approval or website publication is implemented.
The Aphasia mapper explicitly refuses Participation packets.

## Prepare a small pilot after the current batch

Use this separate checkout:

```bash
cd /Users/uqmmasso/GITHUB/stroke-kb-chapter-launchers
./prepare-participation.command \
  --output "$HOME/Documents/agent-work/stroke-aphasia-kb/participation-pilot-01/manifest.json" \
  --limit 2
```

Preparation alone runs no models. It requires saved, unconflicted full-text
inclusion with title/abstract inclusion by the same reviewers, current Cloudflare
sign-in, and a verified local main PDF. Missing PDFs remain pending. CSV exports,
frozen snapshots and explicit ID-to-PDF mappings are supported as described in the
[Dysphagia preparation instructions](DYSPHAGIA_EXTRACTION.md), using Participation
records and `chapter: participation` in snapshots.

Select at least one qualitative and one quantitative or mixed-methods paper,
including distinct survivor/proxy/clinician voices where available. Use `--records`
to choose eligible examples; a generic two-paper limit does not guarantee that
mix. Build an independent human source checklist before interpreting model output.

Once no extraction/review job is running, preview both stages:

```bash
part_python=/Users/uqmmasso/GITHUB/stroke-aphasia-kb/.venv/bin/python
part_batch="$HOME/Documents/agent-work/stroke-aphasia-kb/participation-pilot-01"
"$part_python" kb.py extract --profile relationships \
  --manifest "$part_batch/manifest.json" --output-dir "$part_batch/extraction"
```

Add `--run --continue-on-error` when deliberately starting the pilot. After both
extraction passes complete, preview the separate reviewer:

```bash
"$part_python" kb.py review --run-dir "$part_batch/extraction" \
  --output-dir "$part_batch/review" --model gemma4:26b
```

Add `--run` to generate source-review packets. Existing shared job guards prevent
competition with the Dysphagia batch. Use fresh output folders after code/rule
changes. No one-command Participation batch launcher is offered yet; the next
milestone is the representative real-paper pilot and correction of its findings.
