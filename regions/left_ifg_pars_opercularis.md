---
schema_version: 2.8
id: left_ifg_pars_opercularis
name: Left IFG Pars Opercularis (Broca's area, dorsal stream hub)
kind: classical
status: in_review
review_tier: legacy
created_by: agent:claude-sonnet-4-6
created_on: 2026-05-06
hemisphere: left
aliases:
- BA 44
- Broca's area posterior
- left pars opercularis
- IFG opercularis
notes: "Fridriksson 2018 \"Anatomy of aphasia revisited\" (Brain) uses RLSM and CLSM\
  \ (connectome-LSM)\nin 159 chronic LH stroke patients to map clinical aphasia test\
  \ performance to dual-stream damage.\nThis draft focuses on left IFG pars opercularis\
  \ (dorsal stream hub):\n  f1: pars opercularis as strongest single predictor of\
  \ speech fluency (multivariate RLSM R2=0.40)\n  f2: pars opercularis in the network\
  \ underlying aphasia severity (AQ), primarily via CLSM\nSee companion draft left_posterior_stg__Fridriksson2018Anatomy.md\
  \ for ventral stream findings.\nCohort overlaps with @Fridriksson2018 (same USC\
  \ lab).\nThe paper also reports PCA-derived speech production component (Component\
  \ 1) primarily mapped to\ndorsal stream including precentral gyrus; speech comprehension\
  \ component (Component 2) to ventral\nstream including posterior STG — these PCA-derived\
  \ findings are in a separate draft."
findings:
- id: f1
  target: form_to_articulation
  target_kind: impairment
  claim: Damage to the inferior frontal gyrus pars opercularis (IFGpo) did not predict
    the severity of speech errors characteristic of apraxia of speech (AOS).
  direction: no_effect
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
    effect_size: IFGpo accounted for 0.05% of the AOS cluster and 0.14% of the ROI
      was damaged
  confounders_controlled:
  - aphasic speech errors
  confounders_not_controlled: []
  region_definition:
    kind: atlas
    description: Johns Hopkins University (JHU) atlas ROI for inferior frontal gyrus
      pars opercularis
  author_limitations: []
  evidence_quality: cohort
  strength: moderate
  notes: The IFGpo was found to be a significant predictor for speech errors that
    can occur in aphasia, but not for those characteristic of AOS.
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
    reviewer: model:qwen3.8:27b
    reviewed_on: '2026-12-07'
    tier: A
    extractor: model:gemma4:31b
source: draft
reviewer: auto-reviewer
reviewed_on: '2026-05-06'
last_reviewed: '2026-12-07'
audit_hold:
  reason: Batch human audit remediation; source review required
  date: '2026-12-08'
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
