# Dysphagia: from full-text inclusion to source review

The `dysphagia-v1` profile adapts the existing two-model, source-first extractor.
It preserves original passages, PDF page references, literal table readings and
disagreements. It adds swallowing-specific interpretation rules and structured
measurement fields to the independent review stage. Aphasia keeps its existing
profile and commands.

**Status:** tested with synthetic sources, simulated responses and a two-paper
local-model pilot (one FEES paper and one VFSS paper, 30 November 2026). Source
spot checks found incomplete protocol fields and incorrect links between methods
and outcomes. Accuracy has not been validated; bulk extraction is premature.
Continue with small, source-checked pilots. This version ends at source
review; the Aphasia `source-check`/`convert` mapper deliberately refuses Dysphagia
packets. Chapter-specific mapping and publication are a separate next step.

## What is extracted

The [versioned interpretation rules](extraction/dysphagia.md) distinguish FEES,
FEESST and VFSS from their outcomes, bedside assessments and brain imaging.
They cover airway invasion/PAS, residue, physiology, oral intake/FOIS, other
swallowing scales, diagnostic accuracy and reliability. For each proposed result,
the source-review packet includes method, scale/version, metric, threshold,
polarity, analysis unit, aggregation, denominator, bolus volume/consistency,
IDDSI level, delivery, trials, posture/maneuver, cueing, acquisition settings,
blinding, reliability, timing, population and index/reference test.

Each populated measurement field must quote its declared source passage exactly.
This check establishes a text match, **not** correct interpretation or linkage to
the particular analysis. Empty fields mean “not located”; they do not mean the
detail was absent. Table-only values, figures and dynamic timing remain available
in the original source evidence and require visual verification. No missing
threshold, protocol, IDDSI conversion or score meaning is supplied from memory.

The first real-paper pilot exposed malformed table headings and missing passage
classifications. Dysphagia now uses constrained response schemas for literal
tables and a required classification for every supplied passage ID. A targeted
local-model retest recovered all 27 cells of the affected FEES table with literal
agreement between both models and classified all 35 passages in the affected
window. The original pilot outputs remain unchanged; this was not a complete
rerun of both papers with the fix.

Remaining pilot findings include sparse threshold/aggregation/bolus fields,
incorrect linkage of FEES to oral-intake follow-up, duplicate or composite
proposals, and unresolved table header/row context. Literal agreement or a source
text match does not resolve these issues. Before expanding, improve per-outcome
protocol linkage and check whole-paper result coverage against an independently
prepared human reference. Keep the original sources and unresolved evidence.

## 1. Freeze eligible papers

Save decisions in the [Dysphagia review portal](https://review.dysphagia-kb.app/).
Preparation requires full-text inclusion with corresponding title/abstract
inclusion by that reviewer. Any saved exclusion blocks the record; unresolved or
cleared full-text decisions from another reviewer also hold it.

From this checkout, with the usual project Python environment and signed-in
Wrangler available:

```bash
./sync-pdfs.command --chapter dysphagia
./prepare-dysphagia.command \
  --output "$HOME/Documents/agent-work/stroke-aphasia-kb/dysphagia-pilot-01/manifest.json" \
  --limit 3
```

The existing sync command downloads collected open-access copies for kept papers.
Preparation then selects only full-text includes. It reads current decisions from
the separate Dysphagia database, freezes the screening snapshot and PDF checksums,
and prints ready/pending counts. It does not modify screening, run models or
overwrite PDFs. `--limit` limits ready papers; use `--records DYS-… DYS-…` to select
specific included papers for a representative pilot.

The launcher reuses the collector's Python, account and Wrangler settings from
`scripts/open_access_env.sh`. If sign-in has expired, use the same Wrangler
installation to sign in again, for example `portal/node_modules/.bin/wrangler login`.
No credentials belong in the manifest or repository.

The launcher also supports `--snapshot /absolute/path/screening-snapshot.json`
for a previously frozen screening snapshot, without a new Cloudflare read.

Alternatively, choose **My reviews → Download decisions CSV** in the portal:

```bash
./prepare-dysphagia.command \
  --decisions-csv "$HOME/Downloads/dysphagia-review-decisions.csv" \
  --output "$HOME/Documents/agent-work/stroke-aphasia-kb/dysphagia-pilot-01/manifest.json" \
  --limit 3
```

The CSV route needs no Cloudflare connection. It checks only reviewers contained
in that export; it cannot detect decisions omitted from the file. Prefer the
direct database route when multiple reviewers are involved. Use a fresh export.

### PDFs uploaded through the review portal

The open-access sync does not download reviewer uploads. Download the original
uploaded PDF from the portal to a local research folder. Supply an explicit JSON
mapping with `--sources /absolute/path/dysphagia-sources.json`:

```json
[
  {
    "id": "DYS-0123456789abcdef",
    "pdf": "/absolute/path/original-main-paper.pdf",
    "licence_evidence": {"category": "unknown", "note": "Researcher's local source; sharing rights not established"}
  }
]
```

Replace the example ID and path with the actual screening record and main PDF.
Optional `title`, `doi` and `pdf_sha256` fields preserve additional provenance.
An explicit mapping can also select an OCR-prepared working copy; preserve the
original separately and check OCR against it. The script freezes the chosen
copy's checksum. Do not point at an annotated PDF or a combined supplement.

Automatic discovery uses `.source.json` receipts beside collected PDFs and checks
their hashes. Missing, changed, ambiguous, unreadable or over-50-page sources stay
pending. `--allow-long-papers` explicitly permits a complete long paper; it never
drops pages. Do not use Aphasia's bibliography registration/intake to register
Dysphagia sources. Stable `DYS_…` citation keys retain their screening identities.

Screening eligibility is frozen **as of preparation**. A later exclusion does not
retroactively rewrite a run. Prepare a new manifest after decisions or PDF bytes
change, and recheck current eligibility before any future publication. Keep
manifests and review outputs private: they contain local paths and reviewer data.

## 2. Extract locally

Using the project Python environment (`.venv/bin/python` in a standard checkout):

```bash
dys_batch="$HOME/Documents/agent-work/stroke-aphasia-kb/dysphagia-pilot-01"
.venv/bin/python kb.py extract --profile relationships \
  --manifest "$dys_batch/manifest.json" --output-dir "$dys_batch/extraction"
```

This is a preview. Add `--run --continue-on-error` to start the two independent
local model passes. Existing model defaults are retained; `--models MODEL_A MODEL_B`
selects installed alternatives. No model is downloaded automatically. Per-paper
progress is printed. The chapter travels with the frozen manifest, so no second
chapter flag is needed. The older `analyses` profile is refused for Dysphagia.

Code, prompts, chapter rules, model names and source checksums are frozen with the
run. Resume unchanged runs using the same command. Use a new output folder after
changing the implementation or rules; existing Aphasia runs should finish using
their original checkout. Do not switch branches beneath an active run.

## 3. Prepare and check the source-review aid

```bash
.venv/bin/python kb.py review \
  --run-dir "$dys_batch/extraction" --output-dir "$dys_batch/review" \
  --model YOUR_INSTALLED_REVIEW_MODEL --limit 3
```

Replace the reviewer name with an installed local model whose recorded weights
differ from both extractors. Add `--run` after previewing. Open each paper's
`review.html` in the review folder. `proposals.json` contains the structured
`swallowing_measurement` fields; `evidence.json`, original model outputs and
`audit.json` preserve source evidence and unresolved issues. Measurement links
open the relevant original passage in the review page.

For the initial pilot, choose at least a FEES paper and a VFSS paper, ideally
including multiple bolus conditions or follow-up assessments. Compare with a
human extraction of the **whole Results section and all tables/figures**, not
only the proposals. Check omitted/null results, PAS definitions and aggregation,
residue location, patient-versus-swallow denominators, timing, FOIS versus airway
safety, and study-specific protocols. Record corrections and missing fields
before expanding the cohort. Passing software tests does not validate these
clinical interpretations.

Neither model pass, review nor a full-text Include decision approves extracted
findings. This implementation does not send findings to the review website or
publish them. The next implementation stage is a chapter-specific, source-checked
mapping into Dysphagia KB entries that retains these measurement distinctions.
