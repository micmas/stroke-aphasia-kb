# Dysphagia: from full-text inclusion to source review

The `dysphagia-v2` literal-extraction profile adapts the existing two-model, source-first extractor.
It preserves original passages, PDF page references, literal table readings and
disagreements. It adds swallowing-specific interpretation rules and structured
measurement fields to the independent review stage. Aphasia keeps its existing
profile and commands.

**Status:** ready to generate **provisional source-review packets in batches**,
not final clinical extractions. A fresh two-paper local-model pilot (one FEES paper
and one VFSS paper, 30 November 2026) completed both independent extraction passes
and separate model review without processing failures. Both review packets still
require revisions: source coverage, combined/repeated proposals and measurement
links need human checking. Accuracy and whole-paper recall have not been validated.
This version ends at source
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

The reviewer first identifies relationships, then runs a separate measurement
pass for each relationship, searching candidates across the main-paper passage bank.
`swallowing_measurement` describes
the outcome; `exposure_measurement` describes the predictor or grouping variable.
An instrumental predictor's score and cutoff must not become the method or
definition of an oral-intake follow-up endpoint. The review page shows both roles.

The measurement model selects source IDs; the script copies the original passages
without rewriting them. These are **source-evidence fields, not parsed numerical
or clinical values**. `measurement_evidence` retains every selected passage when
there is more than one; the ordinary field contains the first passage. The review
page links to the additional evidence and unconfirmed candidates.

A bounded focused recheck looks for missing protocol details. If a passage already
selected for a role explicitly contains another field cue, that source may also be
linked to that field. `measurement_link_basis` distinguishes the initial selection,
focused recheck and shared-passage link; none establishes clinical validity.
Scope checks hold another scale's aggregation rule, another analysis's cutoff,
water-screening volumes and contrast-mixing quantities from silently becoming an
outcome's measurement definition. A final deterministic check also holds swallowing
scales assigned to general clinical variables, composite outcomes with only a
partial scale definition, and baseline timing assigned to follow-up endpoints.
Rejected selections remain in the audit. These conservative checks can leave
valid information unresolved; absence of a flag does not establish a correct link.

`measurement_holds`, `measurement_coverage` and `measurement-audit.json` retain
unresolved links and missing fields. `measurement-sources.json` indexes the original
passages, field cues and provisional procedure context. Candidates and procedure
context are search aids, not confirmed analysis links. A field marked
`source_matched_requires_review` has a source match, not human approval.

Each measurement call accepts at most 65,000 characters of candidate source
context, including labels. Larger contexts stop with an explicit error instead
of silently dropping sentences; they need a separate source-review plan. All
original passages remain available, including passages outside a field's candidate
list. Raw model attempts and the short-ID-to-original-ID mapping are preserved.

Table comparison preserves original transcriptions and header paths. For Dysphagia
only, a terminal count-unit annotation such as `[Cases (%)]` can be joined to its
label for comparison; the adjustment is recorded. Genuine spanning headers and
different cells remain disagreements. Possible duplicate relationship labels are
cross-linked, not silently merged or counted as independent findings.

The fresh pilot used `gemma4:31b` and `qwen3.8:27b` as independent extractors and
`gemma4:26b` as the separate reviewer. All 168 FEES and 187 VFSS passages were
classified in both passes. All 260 table cells, including empty cells, had literal
agreement after the narrowly scoped count-unit header adjustment. This is a
transcription check, not validation of 260 scientific findings.

The final scope check was applied to the saved fresh model selections in a separate
output folder; it did not rerun inference. Original attempts, transcriptions and
pre-check outputs were preserved. All retained measurement quotations match their
declared source passages and all review-page source anchors resolve. The FEES
packet contains 30 proposals and 8 coverage issues; the VFSS packet contains 31
proposals and 26 coverage issues, plus one unattached null/qualifier passage.
The scope audit holds 199 and 532 field/source selections respectively, largely
swallowing details incorrectly assigned to clinical/demographic variables. These
are not counts of unique errors or an accuracy estimate. Both packets remain
`requires_revision`. All 389 Python tests pass, with one skipped; this includes
95 targeted extraction/review/scope tests.

The pilot recovers FEES bolus evidence and PAS/residue aggregation, separates
oral-feeding follow-up evidence, and retains VFSS timing without importing bedside
water-test or contrast-recipe volumes. Missing details, repeated/composite
proposals and incomplete result coverage remain explicit review work. Compare
the whole paper against an independently prepared human extraction before using
these packets as finalized research data. The Dysphagia rules adapt the Aphasia
source-first method; they do not establish equivalent extraction accuracy.

## Start a batch with one command

With Ollama running, use:

```bash
./extract-dysphagia.command
```

On the current Mac, the installed shortcut works from any terminal folder:

```bash
/Users/uqmmasso/GITHUB/extract-dysphagia.command
```

The launcher finds the project Python environment, checks that the three pilot
models are installed, selects current full-text-included papers with local PDFs,
creates a fresh batch folder, runs both extractors, and prepares the source-review
packets. It prints the three stages, individual-paper progress and the results
folder. It runs locally and never approves or publishes findings.

**Let an existing extraction finish before starting this command.** The launcher
refuses to compete with a detected extraction, review or PDF-preparation job.
Keep the checkout, models and source PDFs unchanged until completion. No need to
replace a batch already started with the longer commands.

Results are saved under
`~/Documents/agent-work/stroke-aphasia-kb/dysphagia-batch-<date>-<unique suffix>/`.
Open each paper's `review/relevant-paper-key/review.html`. “Finished” means packets
were saved, including packets requiring revisions; it does not mean the scientific
content has been verified. Actual processing failures are reported separately.

Each invocation starts a **new batch** from current screening decisions; it is
not an incremental or automatic-resume command. It can include papers processed
in an earlier batch. It neither collects missing PDFs nor downloads models.
Missing local PDFs remain pending. Cloudflare sign-in is needed for current
screening decisions; preparation prints its connection errors before models start.
If you interrupt or encounter a failure, keep the printed folder and inspect the
saved status before resuming with the detailed commands below. Do not launch a
new batch to resume an interrupted one.

Optional controls:

```bash
./extract-dysphagia.command --check
./extract-dysphagia.command --limit 3
```

`--check` checks local model readiness without writing a batch, reading screening
or running inference. `--limit` caps ready papers. The launcher uses `gemma4:31b`
and `qwen3.8:27b` for extraction and `gemma4:26b` for separate review. Use the
individual commands below for offline screening inputs, explicit source mappings
or other model choices.

## Review an existing extraction with one command

If you started extraction separately, wait until it finishes, then run:

```bash
./review-dysphagia.command
```

On the current Mac, the shortcut works from any Terminal folder:

```bash
/Users/uqmmasso/GITHUB/review-dysphagia.command
```

It selects the latest timestamped `dysphagia-batch-*` folder in
`~/Documents/agent-work/stroke-aphasia-kb/`, prints its path, checks that every
paper has finished extraction, and runs the separate `gemma4:26b` reviewer.
An incomplete latest batch stops the command; it never silently chooses an older
completed batch. Another active extraction, review or PDF preparation also blocks
it. The existing command locks remain in force when review starts.

Results go into that batch's `review/` folder. Open each paper's `review.html`
for human source review. Repeating the command uses the same output folder;
the reviewer reuses completed packets only when their saved configuration and
source checks still match. Failed or interrupted packets remain preserved and
require recovery using the detailed workflow; this shortcut does not overwrite
them or automatically retry them. Nothing is approved or published.

Use `./review-dysphagia.command --check` to preview the selection and check
extraction readiness without starting models or changing files. This does not
check model availability. To choose an older or nonstandard batch folder, use
`./review-dysphagia.command --batch /path/to/batch`.

The all-in-one `extract-dysphagia.command` already runs review after successful
extraction, so it does not need an additional review command.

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

Read the final summary's **failed** count separately from its unresolved-source
count. A review exit code of 1 can mean that review pages were saved successfully
but require revisions; it does not by itself mean inference failed. Check
`batch-status.json` and each paper's `status.json`. Completed unchanged papers can
be reused. An interrupted/failed review stays preserved; use a fresh review output
folder (optionally `--papers PAPER_KEY`) for its next attempt. Do not overwrite a
review folder or edit a frozen run to make it appear complete.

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

## Result-quality review update

A candidate label such as “rTMS → swallowing reaction time” is not a clinical
finding. The [result-review rules](extraction/dysphagia-results.md) now request a
source-linked sentence and keep different outcomes and cited-study results apart.
Detected mixed outcomes, methodological endpoints and prior-study results are held
in the audit rather than emitted as normal clinical candidates. Neither a fluent
sentence nor passing these checks establishes correctness.

The same `review-dysphagia.command` reviews saved extraction evidence with these
rules. When the old result-review code differs, it chooses a separate
`review-quality-<version>` folder automatically. It reuses completed packets only
when their provenance checks match. Your old `review/` folder and portal decisions
remain intact. `--check` shows the destination without running models; `--fresh`
starts a separate attempt after an interrupted or failed review. Review can take
hours for a whole batch. It never approves or uploads results automatically.
