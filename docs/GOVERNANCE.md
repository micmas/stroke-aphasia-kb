# Governance of the aphasia knowledge base

Updated 2026-12-07: maintainer-authorized automatic review of routine new
predictor/impairment entries; workflow flags are separate from evidence concerns.
Verified CC BY and public-domain PDFs may also be reviewed by a cloud model.

Who decides what goes into the knowledge base, and how we know. In
short: a model reads each paper and drafts findings; a person (or, for
routine findings, a second, independent model) re-reads the paper and
agrees or not; a named person is accountable for everything that is
approved; the papers themselves never leave the project's hands; and
nothing the KB produces is clinical advice.

This file is the policy. [HOWTO.md](HOWTO.md) is the procedure and
[schema.md](schema.md) the data contract; when they disagree, this file
wins and the other two get fixed. Adopted October 2026, replacing the
earlier practice under which `auto_review.py` could promote drafts on
its own.

## Scope of the source-inventory workflow

The current `kb.py extract` and `kb.py review` workflow produces provisional
source inventories outside `drafts/`. Its reconciliation model cannot approve
findings. Visual verification, mapping into KB drafts and the approval procedure
below are separate gates. The delegated Tier A rules do not turn a successful
source reconciliation into approval.

The product target is one consistently reviewed corpus. Historical review labels
below describe genuine provenance during migration, not a permanent alternative
quality tier. Retire them only when replacements have actually passed the selected
extraction method and required review; do not remove history or retag unchanged
findings to imply completion.

---

## 1. Principles

1. **Every finding traces to the page.** A finding exists only if each
   of its quoted passages can be found, word for word, in the paper. A
   paraphrase is not a passage, and a quote the checker cannot find
   makes the draft fail; it is not a matter of quality.
2. **Nothing is approved without a reader who re-opened the PDF.** The
   reader may be a person or an independent model (§3). Either way the
   review is a second reading of the paper, not a check that the draft
   is consistent with itself.
3. **A named person is accountable for everything in the canonical
   folders.** When a model approves, that is delegated review: the
   maintainer who enabled it owns those approvals and audits them (§4).
4. **Paper text and patient data stay under the project's control.**
   Extraction and lesion decoding run locally, on this machine's model;
   restricted paper text and patient data are not sent to a third-party model or
   API. Exception: verified CC BY or public-domain papers may be supplied for
   cloud-assisted source review, with licence, source and model provenance retained.
   Free-to-read status alone does not qualify; excluded third-party material and
   other licences require separate assessment. Source PDFs are never committed: the repository ships findings,
   quotations and DOIs. Paper text leaves this machine in exactly three
   ways, all into infrastructure the maintainer administers: the
   annotated PDFs are published to the project's Cloudflare Pages site,
   openly when the paper's licence allows it (Creative Commons) and
   otherwise only to signed-in members of the Reviewer team (§2); the
   screening queue's abstracts go to the same private site; and a PDF a
   reviewer uploads waits in the project's private bucket until the
   maintainer pulls it into `papers/` and deletes it there. Reviewers
   read the Cloudflare copies in a browser; nothing they send back
   contains more of a paper than the short quotations the KB already
   keeps. Patient data (lesion masks) never goes anywhere.
5. **The report may only say what the KB says.** Causal stays causal,
   correlational stays correlational, a review's synthesis is weighted
   separately, and every line cites an entry and a paper. A region with
   no approved findings is reported as a gap, never filled in.
6. **A research development built to support clinicians, not to replace
   their judgement.** The knowledge base and the reports drawn from it
   aim to help clinicians, in their everyday work, reason about a
   person's aphasia from their lesion: what the literature says, how
   strongly, and where it is silent. That is the goal the project works
   towards through the review and audit this policy describes; it is not
   something it claims today. At this stage, the outputs are not validated
   for clinical decision-making and none of them is clinical advice;
   every report carries that caveat, and no flag removes it.

---

## 2. Who may do what

The short version: the extractor model writes drafts and nothing else;
the automatic checks can only reject or defer; an independent model may
approve routine (Tier A) findings; a person may approve anything, and
is the only one who may approve therapies, strong claims and new
anatomical entries (Tier B). Through the portal, the Reviewer team does the same
under the same names.

| Actor | Identifier in `reviewer:` / log | May | May not |
|---|---|---|---|
| Extractor model | `created_by: agent:<model-tag>` | write to `drafts/`, `papers/*_annotated.pdf`, `logs/extraction_log.md`, `citations.md` | touch any canonical folder; review its own drafts |
| Deterministic checks (`auto_review.py`) | `auto-reviewer` | reject or defer a draft; emit a reviewer worksheet | approve anything |
| Independent reviewer model | `model:<model-tag>` | verify passages against the PDF, check interpretation, **approve Tier A drafts** (§3), defer or reject any draft | approve Tier B; edit a draft; review drafts from the same model tag that extracted them |
| Person | `human:<name>` | everything above; approve Tier B; audit model approvals; edit a draft in the review workbench (`review_app.py`: every change is stamped `edits: {by, date, fields}` and logged `REVIEW-EDITED`); mark passages for a focused re-extraction (`refocus.py`); change this policy | approve a draft without opening the annotated PDF; edit a canonical entry outside `promote.py` |
| Portal reviewer (the **Reviewer team**, `portal/reviewers.yaml`) | the email Cloudflare Access verified, mapped to `human:<name>` by `portal/reviewers.yaml` | send screening decisions, per-finding verdicts, field edits, passage marks, comments and PDFs as records (`logs/portal/inbox/`); approve or reject a draft **only if listed with `approver: true`** (then `promote.py` runs under their name when the maintainer applies the record) | write to the register, a draft or a canonical entry directly; approve without being an approver (their approve is kept as an opinion) |

**The Reviewer team.** `portal/reviewers.yaml` is the list of people who
take part through the portal, in two roles. A *reviewer* is listed with
the `human:<name>` their records are applied under; they may do every
step of screening and review, and their verdicts are kept as opinions
the maintainer reads. An *approver* is a reviewer with `approver: true`:
their `approve` or `reject` is executed by `promote.py` under their name,
which makes them the accountable person of principle 3 for that entry.
The explorer's *Get involved* page calls these levels 3 and 4. Someone
joins the team by being added to the portal's Access policy (so they can
sign in) and to this file (so their name is known); approver rights are
granted by the maintainer in the same file, and the git history of the
file is the record of who could approve when.

"Independent" means a different model tag from the extractor. Same
family at a different size counts (`gemma4:31b` reviewing `gemma4:26b`
drafts); the same tag does not. The log line records both.

Machine-prepared drafts may undergo source completion before independent review.
`repair_for_auto_review.py` supplies the entire original PDF text and page images
to the extraction model. Every cleared preparation or untranscribed-field flag
requires a recorded, page-specific resolution; substantive concerns remain held.
The original draft, source hash and correction are retained in the audit. This
step is not approval: the revised draft must pass the normal deterministic checks
and three unanimous reviews by a different model before promotion.

For Dysphagia, `chapter_auto_review.py` applies the same delegated-review principle
to routine current-paper predictor associations and group differences, including
explicitly qualified pooled observational associations. Therapies,
new anatomical proposals, complex prediction claims and unresolved source concerns
remain with people. Three full-paper text-and-image reviews must each resolve every
packet obligation and passage check. The canonical chapter boundary verifies the
current packet digest, original PDF hash, model independence and saved votes; model
identity is preserved in the published finding. An edited finding requires a new
packet and review, rather than an approval that silently incorporates corrections.

Automatic numerical verification must record the current draft value, the source
value, a verbatim quotation and its PDF page. A boolean assertion that numbers
match is insufficient. Missing comparisons, fabricated quotations and disagreement
with the current claim prevent approval. Calibration uses both a valid finding
and a deliberately incorrect numerical copy; calibration copies are never published.

---

## 3. The two review tiers

Every draft is classified **before** review by `auto_review.py` from
its frontmatter. The classification is logged and is not a judgement
call.

### Tier A — an independent model may approve

All of the following must hold:

- every `source_passage` matches the PDF text layer **exactly**
  (`--require-pdf-match`; near-matches are Tier B);
- schema valid with no warnings;
- `provenance.confidence` is `high` or `medium`, and `provenance.flags`
  contains no substantive evidence concerns; the exact workflow labels
  `human_approval_pending`, `model_source_check_not_human_review` and
  `paper_completeness_pending` do not disqualify a finding. These labels remain
  in provenance and do not certify paper completeness;
- the draft appends to an existing entry, or creates a routine predictor or
  impairment entry; new anatomical entries remain Tier B;
- `strength` is `weak` or `moderate`;
- `evidence_quality` is a primary quantitative class (not
  `narrative-review`, not `case-study`);
- the bucket is `regions`, `impairments` or `predictors`.

### Tier B — a person must approve

Anything not Tier A, and always:

- any `therapies/` or `ingredients/` entry — these become
  recommendations downstream;
- `strength: strong` or `definitive`;
- any new anatomical entry, region consolidation, or alias change;
- a finding whose paper and target already occur in the canonical entry, until
  possible duplicate evidence is consolidated;
- `reviews/` entries (narrative synthesis);
- any draft the model reviewer did not fully agree with, on any field;
- any draft where the model reviewer and the deterministic checks
  disagree;
- single-case extractions, and anything with `provenance.flags`.

The converter's generic `relationship-source-check` task may be resolved by a
current unanimous independent Tier A review, with its resolution retained in the
approved record. Human-authored marks and other source tasks remain blocking.

### What the reviewer model must actually do

The model reviewer gets the draft, the full text layer of the paper,
and the schema. For every finding it must report, per field:

| Check | Question answered |
|---|---|
| Passage location | Is each passage present verbatim? On which page? |
| Passage relevance | Does the passage support the field it is tagged for (claim / statistics / sample / limitation …), or only something nearby? |
| Direction and relationship | Does the paper itself make a *causal* claim, or has the draft upgraded a correlation? |
| Strength | Is `strength` at or below what the authors claim for their own result? |
| Numbers | Do n, effect size, thresholds and p-values match the text and tables exactly? |
| Limitations | Are the authors' stated limitations captured, including ones that weaken the finding? |
| Omission | Is there a result in the paper that contradicts or qualifies the finding and was left out? |

Output is schema-constrained (Ollama `format`): per-field
`agree | disagree | cannot_verify` with a one-line reason, and a verdict
`approve | defer | reject`. The reviewer never edits the draft; a
disagreement defers it to a person with the reasons attached. The
sidecar in `logs/auto_review/` keeps the full output.

`approve` is honoured only for Tier A. For Tier B it is recorded as
`agree_defer` and the draft goes to a person with the model's notes,
which is the current guardrail behaviour (`--allow-local-override`
stays off).

---

## 4. Accountability for model approvals

- **Log line.** `MODEL-APPROVED | @Cite | entry | reviewer: model:<tag> |
  extractor: agent:<tag> | tier: A`. Never `APPROVED` and never a
  person's name.
- **Entry stamp.** `reviewer: model:<tag>`, `reviewed_on`, and
  `review_tier: A` (schema v2.5 adds `review_tier` and `audited_by` as
  optional fields; older entries load unchanged).
- **Audit.** After every 20 model approvals, or monthly, whichever
  comes first, a person re-reviews a random 20 % (minimum 3) against
  the annotated PDFs and logs `AUDIT | pass|fail | entries…`. One
  substantive failure (a wrong number, an upgraded relationship, a
  passage that does not support its field) pauses model approval; all
  `MODEL-APPROVED` entries since the last clean audit return to
  `in_review` until a person has read them.
- **Downstream.** `aphasia_kb_rag.py` marks model-approved and
  pre-policy findings in the report and accepts `--human-approved-only`;
  the same switch for code is `KnowledgeBase(..., review_kinds=("human",))`.
  The notebook's clinical-interpretation cell should load the KB with it
  (follow-up: wire and test in Neurodesk).
- **Revocation.** A person can reject any approved entry at any time
  with `promote.py --reject --reviewer human:<name> --reason`; the log
  keeps the history, the file moves back to `drafts/`.

---

## 5. Legacy entries (approved before this policy)

As of 2026-10-16, 33 of the 59 canonical entries with a reviewer field
were approved by `auto-reviewer` or a model without a PDF-verified
second reading, and several more carry `AUTO-APPROVED` log lines under
a person's name. They remain loadable but are tagged
`review_tier: legacy` and are excluded by `--human-approved-only`
until re-reviewed through §3. Order of re-review: `therapies/` first
(they drive recommendations), then entries with `strength: strong`,
then the rest.

The re-review runs through the ordinary draft review: `rereview.py`
moves a legacy entry back into `drafts/`, one draft per paper, with the
old approval kept as `previous_review`, and logs `REREVIEW`. Reviewers
then read it beside the PDF (portal or `review_app.py`) and an approver
promotes it; the first approval re-creates the canonical entry and the
others merge into it. While it is out for re-review the entry is absent
from the approved export.

---

## 6. Sources and rights

- Papers are obtained through the maintainer's institutional access,
  open licences, or a Reviewer-team member's upload through the portal;
  `papers/` is git-ignored. A paper is redistributed only as its licence
  allows: Creative-Commons papers openly on the portal's `cc/` path, all
  others solely to named collaborators behind the portal's sign-in — the
  footing of a shared folder with a lock, for checking claims.
- `source_passages` are short attributed quotations for verification.
  They are not a substitute for the paper and the KB links the DOI.
- Each paper's licence is recorded from metadata (`screen.py licences` →
  `screening/licences.yaml`: Crossref, Unpaywall, the PDF's own licence
  statement) and shown in the explorer. Under a Creative Commons
  licence the passages are reused under that licence's terms (attribution
  is the citation and DOI); for `rights_reserved` and `free_to_read`
  papers they stay short quotations for verification, nothing more.
- Extraction of copyrighted PDFs runs on the local model only; the verified
  open-licence exception above permits cloud source review. The
  cloud-API path is retired; `OLLAMA_HOST` pointing off-machine is a
  configuration error, and the scripts warn.
- Lesion masks used with `aphasia_kb_rag.py` are patient-derived data
  and are processed locally only; nothing about a lesion is written to
  the KB or the log.
- Project-owned KB material is non-commercial under `LICENSE`; see
  `LICENSING.md` for third-party exclusions and earlier MIT grants. Model licences are noted
  in `MODELS.md` (OpenMDW for Nemotron, Apache 2.0 for Granite, Gemma
  terms for Gemma).

---

## 7. Changing this policy

Open a pull request that edits this file and, in the same PR, the code
that enforces it (`auto_review.py` tier classification, `promote.py`
stamps, `aphasia_kb_rag.py` filters). A policy the scripts do not
enforce is not a policy. Record the change and date at the top.

## Automatic approval pause (December 2026)

`config/automatic_approval.json` records the failed-audit pause. Missing, malformed,
paused or unattested state refuses model approval, including interrupted promotion
recovery, automatic chapter review and execution of source repair for automatic
review. Deterministic inspection and human review remain available. Resumption
requires a new explicit human decision recorded with its evidence; this change
records no resumption and grants no approval.

## Source review safeguards (December 2026 follow-up)

Independence covers every recorded content author: entry creator, each finding's
extractor, source repairer, reconstruction author, original mapper, and machine
edit authors. The mechanical relationship converter is not a content author;
its findings must record their extractors. An unversioned agent label is unknown,
not an independent model. No model identity attestation is inferred from a name.
Automatic review checks this lineage and pending human source tasks before model
calls. Explicit opinion-only review still cannot approve while the pause is active.

Exact model-tag profiles in `models.yaml` configure thinking and answer budgets.
The streaming thinking limit uses a conservative estimate (chunks or characters/4,
whichever is larger), because the stream does not expose exact intermediate token
counts. Exhaustion closes the stream and retries once without thinking, preserving
the prompt and seed. Failed or truncated readings are `review_incomplete`, not
scientific disagreements, and remain in the deferred retry queue.

Numerical review records structured field/page problems. Missing operators may be
noted for `n9` sample sizes and explicitly named p thresholds, without inferring an
operator. Missing signs on statistics remain a human PDF-image check. Repairs must
retain notes, author limitations, contradictions and uncontrolled confounders,
including structured values; a removed caveat is a held repair, not permission to
replace it. Historical repair audits do not themselves authorize application.

Core source-check v4 holds conflicting bucket/kind, behavioral imaging, global
predictor and region-target routing. Canonical region IDs and exact unique aliases
are preferred; ambiguous aliases, outcome-specific anatomical slugs and semantic
model-selected anchors require reconciliation. New region proposals stay flagged.
Analysis scope, intervention context and quantity kind remain explicit. A spatial
ROI percentage is not a behavioral effect. Source evidence classified as background
cannot silently become method evidence. These checks prepare drafts only; existing
canonical moves, consolidation and atlas judgments still require exact recorded
human decisions.

A focused portal acknowledgement binds the current blocker payload and supporting
model review as well as the draft content. A changed concern requires a fresh
acknowledgement even if its generic code is unchanged. CLI promotion of a focused
draft requires the current acknowledgement submitted through the portal; it does
not synthesize one. Surplus acknowledgements are retained as opinions, not scientific
resolutions. Detailed source-check records remain in the internal canonical audit;
public exports expose only the selected review identity, dates and tier fields.
Paused model transaction journals remain intact. Human writes may proceed only
when they do not overlap a pending draft or canonical destination.
