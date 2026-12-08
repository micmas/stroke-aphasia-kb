---
schema_version: 2.8
id: left_ifg_pars_opercularis
name: Left IFG Pars Opercularis (Broca's area, dorsal stream hub)
kind: classical
status: approved
review_tier: B
created_by: agent:claude-sonnet-4-6
created_on: 2026-05-06
hemisphere: left
aliases:
- BA 44
- Broca's area posterior
- left pars opercularis
- IFG opercularis
notes: 'This finding is from Basilakos2015: 43 chronic left-hemisphere stroke participants,
  with AOS and aphasic speech-error severity analysed separately while accounting
  for the other error-severity measure. Earlier file-level Fridriksson2018 context
  belonged to a different study and is retained in the pre-correction audit snapshot.'
findings:
- id: f1
  target: form_to_articulation
  target_kind: impairment
  claim: IFG pars opercularis contributed only 0.05% of the AOS-related statistical
    cluster (0.14% of the ROI), compared with 2.23% of the aphasia-related cluster
    (33.69% of the ROI), in analyses accounting for the other error-severity measure.
    The authors did not replicate a prominent IFG pars opercularis contribution to
    AOS.
  direction: mixed
  relationship: correlational
  method: LSM
  sample:
    n: 43
    population: patients who incurred a single-event left-hemisphere stroke
    phase: chronic
    time_post_onset: mean 52.5±38.9 months
    cohort: University of South Carolina
  statistics:
    threshold: P<0.05
    effect_size: not_reported
  confounders_controlled:
  - aphasic speech errors
  confounders_not_controlled: []
  region_definition:
    kind: atlas
    description: Johns Hopkins University (JHU) atlas ROI for inferior frontal gyrus
      pars opercularis
  author_limitations:
  - The authors explicitly state that these results do not discount a role for IFG
    or insula in speech production in general.
  evidence_quality: cohort
  strength: moderate
  notes: The percentages in the claim describe spatial overlap, not behavioural effect
    sizes or percentages of patients. The limited IFG pars opercularis contribution
    to the AOS map does not establish a general absence of a role in speech production.
  outcome_timing:
    type: single_point
    interval: chronic
  imaging_details:
    reference_space: other
    reference_space_detail: stroke-control template image included with the Clinical
      Toolbox
    atlases_used:
    - Johns Hopkins University atlas
  lesion_mapping:
    analysis: univariate
    n_analysed: 43
    lesion_volume_correction: none
    multiple_comparisons: permutation_fwe
  provenance:
    extracted_by: model:gemma4:31b
    extracted_on: '2026-11-18'
    paper_section: Main PDF, local model source check
    confidence: medium
    flags:
    - human_approval_pending
    - model_source_check_not_human_review
    - paper_completeness_pending
  citation: '@Basilakos2015'
  source_passages:
  - section: Local model source check; original PDF
    page: 2
    quote: "We hypothesized that (1) speech errors \nunique to AOS are associated\
      \ with damage in cortical motor \nand somatosensory areas16–20 and (2) speech\
      \ errors that can \noccur in aphasia are predominantly represented by patterns\
      \ \nof damage along the ventral stream and dorsal areas that are \nresponsible\
      \ for higher level production processes.24\nMethods\nParticipants\nForty-three\
      \ patients who incurred a single-event left-hemisphere \nstroke (17 women; mean\
      \ age, 59.2±10.7) were included."
    supports: sample
  - section: Local model source check; original PDF
    page: 2
    quote: "All were tested at the chronic phase of recovery (ie, >6 months post \n\
      stroke; mean month post onset, 52.5±38.9)."
    supports: sample
  - section: Local model source check; original PDF
    page: 3
    quote: "Lesion cost-function masking29 was then used for segmentation and \nnormalization30\
      \ with the stroke-control template image included with \nthe Clinical Toolbox."
    supports: method
  - section: Local model source check; original PDF
    page: 3
    quote: "Whole-brain \nanalyses were completed with the threshold for statistical\
      \ significance \nset to P<0.05, using 4000 permutations to control for multiple\
      \ com-\nparisons.36 Threshold-free cluster enhancement (TFCE)37 was used to\
      \ \nimprove signal-to-noise detection of significant clusters using rou-\ntines\
      \ developed by Christian Gaser (http://dbm.neuro.uni-jena.de/\ntfce/)."
    supports: statistics
  - section: Local model source check; original PDF
    page: 3
    quote: "The 200th most significant value (5%) was used \nas the subsequent statistical\
      \ threshold, robustly controlling for fami-\nlywise error."
    supports: statistics
  - section: Local model source check; original PDF
    page: 3
    quote: "The 3 thresholded clusters were subsequently scrutinized \nusing the Johns\
      \ Hopkins University38 atlas and a custom \nMatlab script to identify the extent\
      \ to which each cluster occu-\npied different anatomic brain areas."
    supports: region_definition
  - section: Local model source check; original PDF
    page: 3
    quote: "There was a small region (34 \nvoxels) where damage predicted both AOS\
      \ and aphasic errors \n(after treating the other behavior as a nuisance variable)."
    supports: confounders
  - section: Local model source check; original PDF
    page: 5
    quote: "Finally, this study did not replicate previous work that has \ncredited\
      \ the IFGpo with damage crucial for AOS."
    supports: claim
  - section: Local model source check; original PDF
    page: 5
    quote: "The IFGpo \naccounted for <1% of the AOS cluster (0.05%), with only \n\
      0.14% damage to this ROI; however, the IFGpo accounted \nfor 2.23% of the aphasia\
      \ severity cluster, with 33.69% IFGpo \ndamage associated with aphasia."
    supports: statistics
  review:
    reviewer: human:Michele
    reviewed_on: '2026-12-08'
    tier: B
  review_history:
  - reviewer: model:qwen3.8:27b
    reviewed_on: '2026-12-07'
    tier: A
    extractor: model:gemma4:31b
  audited_by: human:Michele
  human_audit:
    decision: accept_with_correction
    submission: logs/auto_review/human_audits/2026-12-08-completion/submission.json
    followup: null
    source_sha256: 0aab187171d50dda12559003dd6f8fc1b500aa589d5e28c9e9d9814780bff658
    reviewed_entry_sha256: 32faa17c8d81a30212f76fec0bedf41479eca6be74cd67b70874b75fc623f47f
    date: '2026-12-08'
    corrected_by: agent:codex
    correction_verified: true
    automatic_resume: false
source: draft
reviewer: human:Michele
reviewed_on: '2026-12-08'
last_reviewed: '2026-12-07'
---
# Left IFG Pars Opercularis — Fridriksson 2018 Anatomy (RLSM + CLSM)

Fridriksson et al. 2018 "Anatomy of aphasia revisited" (Brain) examined the neural correlates of 16
clinical aphasia tests in 159 chronic LH stroke patients using RLSM and CLSM. Key findings for pars opercularis:

- **f1**: IFG pars opercularis is the strongest single independent predictor of speech fluency in the
  multivariate RLSM (R2=0.40, Table 3). It also ranks as the second-highest Z-score region in the
  univariate RLSM for speech fluency (Z=7.73).
- **f2**: CLSM reveals IFG opercularis as the most frequently damaged hub link for aphasia quotient
  (IFG opercularis <-> IFG triangularis, Z=5.65) and speech fluency (IFG opercularis <-> precentral
  gyrus, Z=6.47 — top link overall).

The paper emphasizes that pars opercularis, SMG/angular gyrus, and posterior STG are the most
important hubs in the cortical speech and language network, with damage to these regions having
disproportionately large negative effects across multiple clinical tests.
