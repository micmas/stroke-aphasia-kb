---
schema_version: 2.7
id: initial_aphasia_severity
name: Initial aphasia severity (acute WAB composite)
aliases:
- WABinitial
- baseline WAB
- acute aphasia severity
- admission aphasia severity
- initial severity
- WAB at admission
kind: predictor
predictor_type: behavioural
short_definition: Composite WAB score (comprehension + repetition + naming subtests,
  0–30) obtained within 24–72 hours of stroke onset; lower scores indicate more severe
  aphasia.
assessment:
- Western Aphasia Battery (WAB) — comprehension, repetition, and naming subtests
- WAB composite score (0–30)
units: score 0–30 (lower = more severe)
typical_range: 0–30; cut-off for aphasia ≤28; mild-to-moderate range 14–28 in this
  sample
direction_of_severity: lower_is_worse
status: approved
review_tier: A
created_by: agent:claude-sonnet-4-6
created_on: 2026-05-06
findings:
- id: f1
  target: prognosis
  target_kind: prognosis
  claim: In the 73-person development cohort, a stepwise logistic-regression model
    combining ART at day 7 with MRI-derived infarct volume ≥50 mL or temporoparietal
    white-matter intersection ≥20% correctly classified 89% of patients as having
    good (AHS 0–2) versus poor aphasia outcome at three months. This was in-sample
    performance.
  direction: likely
  relationship: correlational
  method:
  - behavioral_only
  - structural_MRI
  sample:
    n: 73
    population: patients with ischemic stroke in the left middle cerebral artery territory
      and persistent aphasia at day 1
    phase: mixed
    time_post_onset: day 7
    cohort: Pitié-Salpêtrière Hospital
  statistics:
    threshold: not_reported
    effect_size: 89% accuracy
  confounders_controlled: []
  confounders_not_controlled:
  - amount of Speech and Language Therapy
  region_definition:
    kind: manual_ROI
    description: left temporo-parietal white matter (TPWM) region-of-interest as defined
      in Rosso et al. 2015
  author_limitations:
  - single center study
  - in-sample analysis
  - missing data reduced sample size to one-third of eligible patients
  evidence_quality: cohort
  strength: moderate
  notes: 'Stepwise logistic regression with clinical and MRI predictors: ART at day
    7 and the combined imaging variable. These predictors are not a general confounder-adjustment
    set. The model explained 62.8% of variance. Overall classification: 41/46 good
    plus 24/27 poor outcomes (65/73). The paper internally differs: Table 1 gives
    47 good outcomes while the model paragraph gives 46; this discrepancy is retained,
    not reconciled by assumption. Independent validation is needed.'
  outcome_timing:
    type: follow-up
    interval: 3 months
  imaging_details:
    reference_space: other
    reference_space_detail: MNI space using the Echo-planar imaging (EPI) template
      provided in SPM12
    atlases_used: []
  lesion_mapping:
    analysis: multivariate
    n_analysed: 73
    lesion_volume_correction: none
    multiple_comparisons: not_reported
  provenance:
    extracted_by: model:gemma4:31b
    extracted_on: '2026-11-19'
    paper_section: Main PDF, local model source check
    confidence: medium
    flags:
    - human_approval_pending
    - model_source_check_not_human_review
    - paper_completeness_pending
  citation: '@Benghanem2019'
  source_passages:
  - section: Local model source check; original PDF
    page: 2
    quote: "Materials and methods\nPatients\nWe enrolled 73 patients admitted to the\
      \ stroke unit of the \nPitié-Salpêtrière Hospital who consecutively met the\
      \ follow-\ning criteria: (1) ischemic stroke in the left middle cerebral \n\
      artery (MCA) territory, (2) persistent aphasia at day 1 post \nstroke (≥ 1 point\
      \ in the language items of the NIHSS), (3) \nage ≥ 18 years, (4) MRI performed\
      \ at 1–2 days post stroke \nand suitable for spatial normalization, (5) no severe\
      \ white \nmatter lesions (Fazekas score < 3), (6) an available ART \nscore at\
      \ day 7 post-stroke and Aphasia Handicap Score \n(AHS) at 3 months post-stroke."
    supports: sample
  - section: Local model source check; original PDF
    page: 2
    quote: "Language scoring\nThe initial severity of aphasia was assessed at day\
      \ 7 post-stroke \nusing the ART, which is a standardized bedside assessment\
      \ \nto rate aphasia severity in stroke patients in less than 3 min \n[8]."
    supports: method
  - section: Local model source check; original PDF
    page: 2
    quote: "The ART is a 26-point scale with higher scores indicating \ngreater impairment."
    supports: method
  - section: Local model source check; original PDF
    page: 2
    quote: "Here, good \noutcome was defined as an AHS 0–2, which has a concordance\
      \ \nof 95% with an ASRS 3–5."
    supports: claim
  - section: Local model source check; original PDF
    page: 3
    quote: "To this purpose, the diffusion image of \neach subject was normalized\
      \ to MNI space using the Echo-\nplanar imaging (EPI) template provided in SPM12\
      \ (http://\nwww.fil.ion.ucl.ac.uk/spm) similar to previous studies [30, \n31]."
    supports: imaging_details
  - section: Local model source check; original PDF
    page: 4
    quote: "It retained ART D7 with an OR of 0.744 \n(95% CI 0.636–0.871, p < 0.0002)\
      \ and the combined vari-\nable “volume ≥ 50 ml or intersection index ≥ 20%”\
      \ with an \nOR of 0.11 (95% CI 0.02–0.61, p: 0.01)."
    supports: statistics
  - section: Local model source check; original PDF
    page: 4
    quote: "The model cor-\nrectly classified 89% of the patients (41/46 with good\
      \ out-\ncome and 24/27 with poor outcome), and explained 62.8% \nof the variance."
    supports: statistics
  - section: Local model source check; original PDF
    page: 5
    quote: "Multivariate prediction of outcome\nThe stepwise logistic regression retained\
      \ ART at D7 and \nthe combined “size or site” variable as independent predic-\n\
      tors and the model correctly classified 89% of the patients."
    supports: claim
  - section: Local model source check; original PDF
    page: 6
    quote: "Limitations\nFirst, this is a single center study based on data acquired\
      \ \nduring routine care."
    supports: limitation
  - section: Local model source check; original PDF
    page: 6
    quote: "The missing data (especially MRI at \n24–48 h and language assessment\
      \ at 3 months) explained \nthat we included only about one-third of the potentially\
      \ eli-\ngible patients."
    supports: limitation
  - section: Local model source check; original PDF
    page: 6
    quote: "We did not control (nor reliably monitor) the \namount of Speech and Language\
      \ Therapy, which, neverthe-\nless, is systematically given to our patients at\
      \ least twice a \nweek."
    supports: confounders
  - section: Local model source check; original PDF
    page: 6
    quote: "Fourth, our analy-\nses are an in-sample analysis and should be confirmed\
      \ by \nindependent out-of-sample studies, as an external validation."
    supports: limitation
  review:
    reviewer: human:Michele
    reviewed_on: '2026-12-08'
    tier: A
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
    source_sha256: de74f7cd268421bddcb9fb6c0342ce9097101bb93fa6984b50ad91bc1fcc285b
    reviewed_entry_sha256: d3b8c05ff6b20ea8b1420a0c8074e0dea22e679aa40f130d4a7ce93ff1ad0b81
    date: '2026-12-08'
    corrected_by: agent:codex
    correction_verified: true
    automatic_resume: false
source: curated
last_reviewed: '2026-12-07'
notes: 'Lazar et al. 2010 (Stroke) is a 4-page paper using n=21 mild-to-moderate aphasic

  stroke patients from the PARIS database. The key finding is that initial WAB composite

  score (WABinitial, 0–30) predicts 81% of variance in 90-day change score, and that

  recovery is proportional (0.73 of maximum potential recovery) regardless of whether

  patients received speech-language therapy. The proportionality is interpreted as
  evidence

  for a domain-general spontaneous biological recovery mechanism in the first 90 days

  post-stroke. Lesion volume and age are not significant predictors when WABinitial
  is

  in the model.


  Note: imaging used DWI for lesion volume estimation only; not a lesion-symptom mapping
  paper.

  Method coded as behavioral_only; imaging: none for this finding.'
reviewer: human:Michele
reviewed_on: '2026-12-08'
---
# Initial aphasia severity as predictor of 90-day recovery (Lazar 2010)

## Predictor definition

Initial WAB composite score measured at 24–72 hours post-stroke using three standardised
WAB subtests: comprehension (0–10), repetition (0–10), and naming (0–10), yielding a
composite score of 0–30 (WABmax). A score ≤28 was the operational definition of aphasia
in this study.

## Key finding

In a regression model with WABinitial, age, and lesion volume as predictors of
90-day WAB change:
- WABinitial alone R² = 0.81 (p<0.001)
- Full model R² = 0.83
- Age: not significant (p=0.818)
- Lesion volume: not significant (p=0.236)

The proportional recovery relation (achieved ΔWAB ≈ 0.73 × potential ΔWAB) was found
for both therapy-treated (R²=0.76) and untreated (R²=0.90) subgroups.

## Clinical implication

A new therapy within the first 90 days post-stroke should produce a WAB change score
*greater* than that predicted by the 0.73 proportionality model to be considered
more effective than current modalities.

## Scope limitation

Severe aphasia was excluded (consent restriction). The proportionality constant and
R² values apply only to mild-to-moderate aphasia. Whether the model holds for severe
aphasia remains untested.
