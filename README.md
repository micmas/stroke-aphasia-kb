# Stroke aphasia knowledge base

Traceable research findings about language, recovery and intervention after
stroke. Each finding connects a claim to its source paper, study context and
supporting evidence.

[Browse the evidence](https://aphasia-kb.app/) ·
[Contribute](CONTRIBUTING.md) · [Run locally](docs/HOWTO.md)

The knowledge base supplies evidence to [CALMaR](https://github.com/micmas/calmar).
It supports research interpretation; group-level associations do not establish
an individual patient's deficit, prognosis or treatment response.

## Use the knowledge base

The public explorer provides findings, source references and coverage information.
You do not need to install models to read the evidence. Contributors can screen
papers and review existing findings through the
[review portal](https://review.aphasia-kb.app/).

For a local checkout:

```bash
git clone https://github.com/micmas/stroke-aphasia-kb.git
cd stroke-aphasia-kb
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python kb.py --help
```

Use **`kb.py`** for routine preparation, extraction, review and inspection. The
[workflow guide](docs/HOWTO.md) explains the steps; the
[command reference](docs/COMMANDS.md) lists the supported entry points.

For included Dysphagia full texts, use the separate
[Dysphagia extraction workflow](docs/DYSPHAGIA_EXTRACTION.md), including the
FEES/VFSS profile. Run `./extract-dysphagia.command` to select included local
PDFs, extract with two models, and generate provisional source-review packets.
The launcher manages the folders and stages; an existing batch should finish first.
For a batch extracted separately, run `./review-dysphagia.command` after extraction
finishes. It finds the latest batch and prepares its provisional review packets.

For **new Aphasia papers only**, run `./extract-aphasia.command`; it skips existing
extractions, drafts and unfinished attempts. Use `--preview` for the selection
report. See [Aphasia new-paper batches](docs/APHASIA_BATCH.md).

[Participation extraction](docs/PARTICIPATION_EXTRACTION.md) is a separate pilot
adaptation for the Practice/lived-experience collection, including qualitative
evidence. It still requires a real-paper pilot before general batch use.

## Collect and sync PDFs

Run `./collect-pdfs.command` to collect licensed open-access PDFs for Aphasia,
Dysphagia and Practice/lived experience concurrently. Run `./sync-pdfs.command`
to copy only kept papers into named local incoming folders. Neither command uses
AI or starts extraction. See [PDF collection and local sync](docs/OPEN_ACCESS.md)
for setup, progress, filenames, shared papers, exclusions and source preparation.

## From paper to finding

1. Select and register the paper, then verify its main PDF.
2. Extract independently with two local models, preserving source evidence and
   both original outputs. Sources over 50 PDF pages wait for source selection.
3. Reconcile against the source with a separate local reviewer, recording
   corrections, omissions and unresolved issues.
4. Verify tables and figures, resolve source questions, and map findings to KB
   entries before applying the approval rules.

Dual extraction has shown complementary coverage in source audits, but a measured
accuracy advantage has not been established; both models can share errors.

**Current implementation:** extraction and provisional local model review are
available. `kb.py source-check` checks candidates, repairs recoverable errors and
optionally creates held drafts, with a second local model checking the mapping.
`kb.py convert` also supports explicit agent/person mappings. Both preserve source
quotes and unresolved review obligations (see
[the workflow](docs/HOWTO.md#4-verify-map-and-approve)). Visual verification and
clinical mapping remain separate review tasks. Successful model
calls do not approve findings. Existing published findings retain their recorded
provenance until reviewed replacements are ready.

The **relationship source-evidence workflow** uses `--profile relationships`: two
models classify original passages and transcribe main-paper tables independently;
source text is copied with page references rather than rewritten as quotations.
Its separate local reviewer produces an incomplete triage sheet for imaging relationships,
personal-factor roles and assessment timing. Every proposal and the original source need checking. Read the
[current method and limitations](docs/MODELS.md) before starting a new batch.
Pilot outputs are provisional evidence, not replacement approvals. The public
corpus has not yet been migrated to this method.

Only the main PDF is supplied to extraction; supplementary files are excluded.
Original outputs and failed attempts are preserved. Models run locally through
Ollama. PDFs stay out of Git and may be shared through the project-controlled
portal only under its access and licence rules.

## Documentation

| Need | Reference |
|---|---|
| Prepare, extract and review papers | [Workflow](docs/HOWTO.md) |
| Find a command | [Commands](docs/COMMANDS.md) |
| Configure local models | [Models](docs/MODELS.md) |
| Understand approval and accountability | [Governance](docs/GOVERNANCE.md) |
| Understand entry fields and evidence | [Schema](docs/schema.md) |
| Select papers or use the review portal | [Screening](docs/SCREENING.md) · [Portal](docs/PORTAL.md) |
| Integrate the export or maintain the code | [Developer guide](docs/development/README.md) |

## Repository layout

Start with `kb.py` and this README. The remaining folders serve four purposes:

| Purpose | Folders |
|---|---|
| Evidence and sources | `regions/`, `impairments/`, `predictors/`, `reviews/`, `ingredients/`, `atlas_mapping/`, `screening/` |
| Processing and quality checks | `scripts/`, `tests/`, `drafts/` |
| Websites and integration | `explorer/`, `portal/`, `js/`, `export/` |
| Documentation and accountability | `docs/`, `logs/` |

`citations.md` is the bibliography. `papers/` contains local PDFs and `_compare/`
contains local model runs; neither belongs in Git. Generated diagnostics and
retired work belong outside the checkout, not alongside product files.

### Clean baseline

The previous draft queue was retired on 12 November 2026. `drafts/` starts empty;
new drafts must come from source-reviewed extractions through the documented
workflow. Previously approved KB entries retain their original evidence and
approval provenance; the repository reset does not certify them as newly
extracted or newly verified. They remain subject to source-reviewed replacement.

The complete pre-reset history and retired drafts were backed up before replacing
Git history. `logs/baseline/2026-11-12.json` records the retired files and hashes;
reviewer material is retained under `logs/baseline/reviewer-material/` for the
replacement review. This is an audit archive, not another draft queue. Source,
screening, approval and correction records remain part of the product.

Project-owned code, websites and original KB material are [non-commercial only](LICENSE).
See [licensing scope and prior-release terms](LICENSING.md). Source papers and
other third-party material retain their own licences.

[Start the Dysphagia search strategy](https://aphasia-kb.app/dysphagia-search/): eight databases, a search log and a pilot screening sheet.
