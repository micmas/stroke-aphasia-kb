---
schema_version: 2.3
id: time_post_onset
name: Time post-stroke onset
aliases:
- time post-onset
- time since stroke
- time post-stroke
- chronicity
- post-stroke interval
kind: predictor
predictor_type: clinical
short_definition: Time elapsed between the patient's stroke event and the measurement
  of interest (imaging, behavioural assessment, or therapy onset), typically reported
  in days or months.
assessment:
- Stroke onset date (chart review)
- Symptom-onset interview (when chart unavailable)
units: days or months (specify per finding)
typical_range: <7 days (acute) | 7–30 days (subacute) | >6 months (chronic)
direction_of_severity: not_applicable
status: approved
reviewer: human:Michele
reviewed_on: '2026-12-08'
created_by: human:michele
created_on: 2026-05-01
findings:
- id: f1
  target: form_to_meaning
  target_kind: impairment
  claim: In the speech-and-language-therapy-exposed subgroup enrolled more than 6
    months after aphasia onset (243 participants from 9 RCT datasets, within the broader
    auditory-comprehension dataset of 1056 participants), estimated mean change at
    first follow-up was +1.4 correct AAT Token Test responses (95% CI -1.9 to 4.7).
  direction: mixed
  relationship: correlational
  method: meta-analysis
  sample:
    n: 243
    population: poststroke aphasia participants enrolled more than 6 months after
      onset, with access to speech and language therapy during the study period; auditory-comprehension
      subgroup from 9 RCT datasets
    phase: chronic
    time_post_onset: more than 6 months
    cohort: RELEASE RCT auditory-comprehension subgroup
  statistics:
    threshold: not_reported
    effect_size: +1.4 correct (95% CI [−1.9 to 4.7])
  confounders_controlled:
  - study (random effect)
  confounders_not_controlled:
  - handedness
  - education level
  - socioeconomic status
  region_definition:
    kind: not_reported
    description: not_reported
  author_limitations:
  - unable to account for spontaneous recovery
  - several potentially important covariates were inconsistently available across
    datasets
  evidence_quality: meta-analysis
  strength: weak
  notes: 'The reported confidence interval includes zero. Direction is recorded as
    unclear (mixed): the point estimate is positive but the interval includes zero,
    so the estimate does not establish a nonzero gain and does not prove absence of
    recovery or therapy benefit. The authors described gains as evident. The n=243
    is the >6-month RCT subgroup, not all 1056 auditory-comprehension participants.
    The model included study as a random effect; candidate demographic covariates
    entered multivariable analysis only if significant at univariable P<0.1. Time
    since stroke was observational, not randomized, so this finding does not establish
    a causal effect of delaying treatment.'
  outcome_timing:
    type: follow-up
    interval: first follow-up; overall analysed data median 10 weeks from baseline,
      subgroup-specific interval not reported
  provenance:
    extracted_by: model:gemma4:31b
    extracted_on: '2026-11-18'
    paper_section: Main PDF, local model source check
    confidence: medium
    flags:
    - human_approval_pending
    - model_source_check_not_human_review
    - paper_completeness_pending
  citation: '@Ali2021'
  source_passages:
  - section: Local model source check; original PDF
    page: 4
    quote: "More correct responses \nwere observed for enrollment within 1 month of\
      \ stroke \n(+5.3 correct, 95% CI [1.7–8.8], IPD=139, 6 RCTs); \ngains were also\
      \ evident >6 months post aphasia onset \n(+1.4 correct, 95% CI [−1.9 to 4.7]\
      \ IPD=243, 9 RCTs)."
    supports: claim
  - section: Local model source check; original PDF
    page: 4
    quote: "More correct responses \nwere observed for enrollment within 1 month of\
      \ stroke \n(+5.3 correct, 95% CI [1.7–8.8], IPD=139, 6 RCTs); \ngains were also\
      \ evident >6 months post aphasia onset \n(+1.4 correct, 95% CI [−1.9 to 4.7]\
      \ IPD=243, 9 RCTs)."
    supports: statistics
  - section: Local model source check; original PDF
    page: 4
    quote: "More correct responses \nwere observed for enrollment within 1 month of\
      \ stroke \n(+5.3 correct, 95% CI [1.7–8.8], IPD=139, 6 RCTs); \ngains were also\
      \ evident >6 months post aphasia onset \n(+1.4 correct, 95% CI [−1.9 to 4.7]\
      \ IPD=243, 9 RCTs)."
    supports: sample
  - section: Local model source check; original PDF
    page: 3
    quote: "The absolute change \nin language domain scores from baseline to first\
      \ follow-up was \nregressed onto stroke, aphasia, and demographic covariates\
      \ \nspecified a priori (baseline language impairment score, age, \nsex, lesioned\
      \ hemisphere, stroke type, handedness, language \nof data collection, and time\
      \ since stroke)."
    supports: method
  - section: Local model source check; original PDF
    page: 3
    quote: "The absolute change \nin language domain scores from baseline to first\
      \ follow-up was \nregressed onto stroke, aphasia, and demographic covariates\
      \ \nspecified a priori (baseline language impairment score, age, \nsex, lesioned\
      \ hemisphere, stroke type, handedness, language \nof data collection, and time\
      \ since stroke)."
    supports: confounders
  - section: Local model source check; original PDF
    page: 4
    quote: "Education, \nhandedness, and socioeconomic status were therefore \nexcluded\
      \ as covariates from our analyses."
    supports: confounders
  - section: Local model source check; original PDF
    page: 7
    quote: "We were unable to account for spontaneous recovery \nin our study."
    supports: limitation
  - section: Local model source check; original PDF
    page: 1
    quote: "RESULTS: Assessments at baseline (median=43.6 weeks poststroke; interquartile\
      \ range [4–165.1]) and first-follow-up \n(median=10 weeks from baseline; interquartile\
      \ range [3–26]) were available for n=943 on overall-language ability, \nn=1056\
      \ on auditory comprehension, n=791 on naming and n=974 on functional-communication."
    supports: sample
  - page: 3
    quote: "Only variables that \nwere significant at univariable level (P<0.1) were\
      \ included in \nthe multivariable analysis. Each multivariable analysis included\
      \ \nthe study as a random covariate to account for possible vari-\nability in\
      \ the outcome measure between studies, with the demo-\ngraphic variables modeled\
      \ jointly."
    supports: confounders
    section: PDF source check, 2026-12-07 repair
  - page: 4
    quote: "Data \nare therefore presented on those who had access to SLT \nduring\
      \ the study intervention period."
    supports: sample
    section: PDF source check, 2026-12-07 repair
  - page: 7
    quote: "We were unable to account for spontaneous recovery \nin our study. Many\
      \ potentially important covariates such \nas language stimulation in the living\
      \ environment, other \nconcomitant rehabilitation interventions, education \n\
      level, initial stroke severity, mood disorders, co-existing \ncognitive impairments,\
      \ and socioeconomic status were \ninconsistently available across the datasets,\
      \ and there-\nfore could not inform our planned analyses."
    supports: limitation
    section: PDF source check, 2026-12-07 repair
  edits:
  - by: agent:codex
    date: '2026-12-07'
    fields:
    - claim
    - sample
    - outcome_timing
    - notes
    - confounders_controlled
    - author_limitations
    - source_passages
    note: Checked original CC BY PDF pages 3, 4 and 7; clarified subgroup and uncertainty
      without changing the reported estimate. Pending independent review.
  - by: agent:codex
    date: '2026-12-07'
    fields:
    - claim
    - direction
    - notes
    note: Clarified uncertainty rather than asserting no effect; made SLT exposure
      and subgroup denominator explicit in the claim after independent review. Reported
      numerical estimates unchanged.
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
    decision: pass
    submission: logs/auto_review/human_audits/2026-12-08-completion/submission.json
    followup: null
    source_sha256: e892d43e338ecd29cd3f64363943450b6e1a22e1bb59f948bd635d56d9f8b6cb
    reviewed_entry_sha256: 1dd9df8ad14c9647b67c3e4412494001c82ed9616bb16c26e7367b0ee41b3d3f
    date: '2026-12-08'
    corrected_by: null
    correction_verified: true
    automatic_resume: false
notes: 'Starter entry for schema v2.3. Time post-onset gates almost every other prediction
  in the aphasia literature: acute findings (oedema, diaschisis) rarely generalise
  to chronic stages, and chronic-stage prognostic relationships have already absorbed
  most spontaneous recovery. Findings attached here should specify the exact window
  being reported and whether any patients changed window during follow-up.'
last_reviewed: '2026-12-07'
review_tier: A
---
# Time post-stroke onset

Time post-onset is best thought of as a *moderator* rather than a simple
predictor — most lesion-symptom and therapy-response relationships in
the literature are conditional on the chronicity stage. Conventional
windows in the aphasia literature:

- **Hyperacute** (<24 h): rare for aphasia studies; mostly stroke-unit work
- **Acute** (1–7 d): substantial oedema, ongoing thrombolysis effects
- **Subacute** (7–30 d): peak spontaneous recovery
- **Early chronic** (1–6 mo): residual recovery slows, therapy is most active
- **Chronic** (>6 mo, often ≥12 mo): considered the stable platform for
  lesion-symptom mapping and most published aphasia therapy trials

`direction_of_severity` is `not_applicable` because the relationship to
outcome is U-shaped or stage-dependent — a longer interval can mean
more spontaneous recovery (good) or more atrophy and decreased
plasticity (bad).
