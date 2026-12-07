---
schema_version: 2.7
id: left_angular_gyrus
name: Left Angular Gyrus
kind: classical
hemisphere: left
aliases:
- left AG
- Brodmann area 39 (left)
status: approved
created_by: agent:claude-sonnet-4-6
created_on: 2026-05-06
findings:
- id: f1
  target: syntactic_processing
  target_kind: impairment
  claim: Lesions to the left angular gyrus (a portion of the inferior parietal lobule)
    are associated with impaired comprehension of passive sentences.
  direction: likely
  relationship: correlational
  method: LSM
  sample:
    n: 131
    population: left hemisphere stroke survivors
    phase: chronic
    time_post_onset: at least 6 months
    cohort: Biondo2024
  statistics:
    threshold: P = 0.05
    effect_size: null
  confounders_controlled:
  - age
  - years of education
  - months post-stroke
  - lesion size
  confounders_not_controlled: []
  region_definition:
    kind: atlas
    description: Left angular gyrus within the IPL, identified in the univariate voxelwise
      LSM result; covered parcels are reported using the Brainnetome Atlas, not a
      manually drawn angular-gyrus ROI.
  author_limitations:
  - small number of CYCLE-R items per subtest and non-exhaustive sentence types
  - sentence length not controlled
  - no error-type information for detailed error-based analyses
  - generalizability limited by the studied population, including language
  - tract-disconnection results use indirect atlas-based estimates because participant
    diffusion imaging was only available for a subset
  evidence_quality: cohort
  strength: moderate
  notes: This angular-gyrus observation is reported in the Lesion-symptom mapping
    Results section (page 10, Fig. 3), before the separate tract-disconnection Results
    heading. It concerns passive sentences within a broader temporal-parietal LSM
    pattern. In the separate tract analysis, dorsal SLF/AF disconnection was not significantly
    associated with passive comprehension; these are different analyses and do not
    make the angular-gyrus LSM finding a tract-disconnection result.
  outcome_timing:
    type: single_point
    interval: at least 6 months post-stroke
  imaging_details:
    reference_space: other
    reference_space_detail: MNI (exact variant unspecified). montreal neurological
      institute (MNI) template
    atlases_used:
    - Brainnetome Atlas (anatomical reporting of LSM results)
  lesion_mapping:
    analysis: univariate
    n_analysed: 131
    lesion_volume_correction: covariate
    multiple_comparisons: fwe
  provenance:
    extracted_by: model:gemma4:31b
    extracted_on: '2026-11-19'
    paper_section: Main PDF, local model source check
    confidence: medium
    flags:
    - human_approval_pending
    - model_source_check_not_human_review
    - paper_completeness_pending
  citation: '@Biondo2024'
  source_passages:
  - section: Local model source check; original PDF
    page: 10
    quote: "A portion \nof the IPL, the angular gyrus, was also found to be relevant\
      \ \nfor the comprehension of passive sentences."
    supports: claim
  - section: Local model source check; original PDF
    page: 4
    quote: "Materials and methods\nParticipants and measures\nParticipants included\
      \ 131 individuals (32 females and 99 \nmales) who sustained a single left hemisphere\
      \ stroke at least \n6 months before being tested and scanned."
    supports: sample
  - section: Local model source check; original PDF
    page: 7
    quote: "Lesion–symptom mapping\nBoth univariate and multivariate LSM analyses\
      \ were con­\nducted to relate auditory comprehension performance on \nthe CYCLE-R\
      \ to underlying lesion data, using methods de­\nscribed in detail in the study\
      \ by Ivanova et al.51 Univariate \nLSM1 provides a statistical comparison of\
      \ behaviour across \npatients with and without a lesion on a voxel-by-voxel\
      \ basis."
    supports: method
  - section: Local model source check; original PDF
    page: 7
    quote: "In order to account for false positive results \ndue to the large number\
      \ of voxels being sampled, permuta­\ntion testing was applied.48,49,69 In particular,\
      \ we used a con­\ntinuous permutation-based family-wise error rate (FWER) \n\
      correction set to the 125th largest t-value with 1000 permu­\ntations (T-nu\
      \ = 125; n = 125 corresponds to 1 cm3 when \nworking with 2-mm-sided voxels),\
      \ with a final threshold \nset at P = 0.05.49,51 The same data were also analysed\
      \ with \nmultivariate LSM, consistent with current recommendations \nin the\
      \ literature.51 Multivariate LSM considers the effects of \nall lesioned voxels\
      \ jointly in a unified model."
    supports: statistics
  - section: Local model source check; original PDF
    page: 7
    quote: "For the multi­\nvariate analysis, we used the support vector regression–based\
      \ \n(SVR) method with standard hyper-parameter values com­\nmonly used in the\
      \ field.70,71\nIn all LSM analyses, we included the following demo­\ngraphic\
      \ variables as covariates: age, years of education, \nmonths post-stroke and\
      \ lesion size.51,52 Analyses that \ndid not include lesion size as a covariate\
      \ are reported in \nSupplementary Table 2 and Fig. 2."
    supports: confounders
  - section: Local model source check; original PDF
    page: 13
    quote: "The current study utilized the CYCLE-R, which was devel­\noped to test\
      \ comprehension on a wide range of syntactic \nstructures but has a small number\
      \ of test stimuli per subtest \nand a non-exhaustive set of sentence types."
    supports: limitation
  - section: Local model source check; original PDF
    page: 5
    quote: "Lesions, whose extents \nwere confirmed using T2-weighted and fluid-attenuated\
      \ in­\nversion recovery (FLAIR) images, were manually delineated \ndirectly\
      \ on the T1 digital MRI images utilizing MRIcro soft­\nware.57 These lesion\
      \ reconstructions were then aligned with \nthe montreal neurological institute\
      \ (MNI) template using the \nstandard non-linear spatial normalization procedure\
      \ from \nSPM2 incorporating a cost function masking procedure to \nmitigate\
      \ distortions due to the presence of lesions.58 In cases \nwhere 3D digital\
      \ MRI images were unavailable, lesions were \ntraced from hard-copy CT (n =\
      \ 31) or MRI films (n = 22)."
    supports: imaging_details
  - page: 13
    quote: "This study, while illuminating the neural correlates of syn­\ntactic comprehension,\
      \ has a number of specific limitations. \nThe current study utilized the CYCLE-R,\
      \ which was devel­\noped to test comprehension on a wide range of syntactic\
      \ \nstructures but has a small number of test stimuli per subtest \nand a non-exhaustive\
      \ set of sentence types. Also, although \nthe CYCLE-R controls for a number\
      \ of linguistic variables \nacross sentence types (e.g. word frequency), other\
      \ variables \nare not controlled (e.g. sentence length), thus limiting the \n\
      ability of creating controlled minimal pairs.9 Another limita­\ntion is that\
      \ our disconnection analyses relied on indirect \nmeasures of structural disconnection,\
      \ as diffusion tensor im­\naging data were only available for a subset of participants.\
      \ \nDiffusion tensor imaging data collection is now a part of \nour standard\
      \ protocol, and we hope we can offer more reli­\nable diffusion tensor imaging–based\
      \ disconnection analyses \nin the future."
    supports: limitation
    section: PDF source check, 2026-12-07 repair
  - page: 14
    quote: "Finally, the generalizability of these findings is subject to \ncertain\
      \ limitations related to the specific population studied. \nFuture research\
      \ should aim to test such finer-grained levels of \nsyntactic complexity in\
      \ more diverse populations. For in­\nstance, conducting similar studies in non-English\
      \ speaking \npopulations would help determine if our findings are consist­\n\
      ent across languages with different syntactic structures and \nlinguistic features."
    supports: limitation
    section: PDF source check, 2026-12-07 repair
  - page: 8
    quote: "Parcels from the Brainnetome \nAtlas73 that were covered by the results\
      \ of each LSM analysis \nare reported in the Supplementary Table 1."
    supports: region_definition
    section: PDF source check, 2026-12-07 repair
  edits:
  - by: agent:codex
    date: '2026-12-07'
    fields:
    - author_limitations
    - source_passages
    - region_definition
    - imaging_details.atlases_used
    - notes
    note: Verified CC BY PDF Methods, Results, Fig. 3 and limitations; pending independent
      review.
  review:
    reviewer: model:qwen3.8:27b
    reviewed_on: '2026-12-07'
    tier: A
    extractor: model:gemma4:31b
source: extracted
notes: 'PPA EXCLUSION: This paper includes both acute stroke (N=37 with imaging) and
  primary progressive

  aphasia (N=31 with imaging, N=138 behaviorally). Per extraction rules, PPA is a
  non-stroke

  etiology and is excluded from this draft. Only the acute stroke findings (Table
  5) are extracted.

  This is documented in provenance.flags on both findings.


  The paper also reports left middle temporal gyrus associated with object naming
  only (LASSO

  value=−0.121, p=.397, not independently significant) and left insula + total lesion
  volume

  associated with action naming only. These are not independently statistically significant

  findings and are partially covered in f2 notes above. If desired, a separate draft
  for

  left_middle_temporal_gyrus__Breining2022 and left_insula__Breining2022 could be
  added.


  Method coded as MLPA (multivariate lesion-symptom — LASSO regression) rather than
  VLSM

  (univariate). The MRICloud ROI pipeline is atlas-based not voxel-wise.


  Citation info verified from paper: Aphasiology. 2022, Vol. 36, No. 6, 732–760.

  DOI: 10.1080/02687038.2021.1907291'
reviewer: michele
reviewed_on: '2026-05-06'
last_reviewed: '2026-12-07'
---
