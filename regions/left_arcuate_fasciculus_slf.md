---
schema_version: 2.7
id: left_arcuate_fasciculus_slf
name: Left Arcuate Fasciculus and Superior Longitudinal Fascicle (Dorsal Language
  Pathway)
kind: tract
status: approved
review_tier: B
created_by: agent:claude-sonnet-4-6
created_on: 2026-05-06
aliases:
- left AF/SLF
- left dorsal language pathway
- left arcuate fascicle
- left SLF/AF system
- Superior longitudinal fasciculus L
- Superior longitudinal fasciculus left
hemisphere: left
members:
- left_posterior_superior_temporal_gyrus
- left_anterior_superior_temporal_gyrus
- left_ifg_pars_opercularis
- left_dorsal_premotor_cortex
networks:
- dorsal_language
findings:
- id: f1
  target: syntactic_processing
  target_kind: impairment
  claim: Disconnection of both the left superior longitudinal fasciculus (SLF) and
    the arcuate fasciculus (AF) was associated with impaired comprehension of sentences
    containing object extraction.
  direction: likely
  relationship: correlational
  method: disconnectome
  sample:
    n: 129
    population: left-hemisphere stroke survivors from a cohort of 131; two lacked
      subject- and object-extraction accuracy scores and analyses used pairwise deletion
    phase: chronic
    time_post_onset: at least 6 months
    cohort: Biondo2024
  statistics:
    threshold: P < 0.0038
    effect_size: not_reported
  confounders_controlled: []
  confounders_not_controlled: []
  region_definition:
    kind: atlas
    description: HCP-842 atlas streamlines
  author_limitations:
  - small number of CYCLE-R items per subtest and non-exhaustive sentence types
  - sentence length not controlled
  - no error-type information for detailed error-based analyses
  - generalizability limited by the studied population, including language
  - tract-disconnection results use indirect atlas-based estimates because participant
    diffusion imaging was only available for a subset
  evidence_quality: cohort
  strength: moderate
  notes: Separate Pearson correlations related each tract's atlas-estimated disconnection
    to comprehension; the claim does not imply a combined-tract interaction or causal
    effect. SLF disconnection also related to subject extraction, whereas neither
    dorsal tract significantly related to passive comprehension. The object-extraction
    analysis has 129 available accuracy scores, derived from 131 participants minus
    the two reported missing scores; the full study cohort was 131. Lesion-size adjustment
    reported for LSM must not be attributed to these simple tract correlations.
  outcome_timing:
    type: single_point
    interval: at least 6 months post-stroke
  imaging_details:
    reference_space: other
    reference_space_detail: MNI (exact variant unspecified). standard MNI space with
      a 2-mm isovoxel resolution
    atlases_used:
    - HCP-842 atlas
  lesion_mapping:
    analysis: not_reported
    n_analysed: 129
    lesion_volume_correction: none
    multiple_comparisons: bonferroni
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
    page: 4
    quote: "Materials and methods\nParticipants and measures\nParticipants included\
      \ 131 individuals (32 females and 99 \nmales) who sustained a single left hemisphere\
      \ stroke at least \n6 months before being tested and scanned."
    supports: sample
  - section: Local model source check; original PDF
    page: 7
    quote: "The Toolkit is based on the HCP-842 atlas, \nwhich was built by using\
      \ high-resolution diffusion MRI \ndata collected from 842 healthy participants.66\
      \ Each par­\nticipant’s lesion and the atlas’ tracts were first embedded \n\
      in the same space to identify the subset of streamlines that \npass through\
      \ the lesion-occupied volume."
    supports: region_definition
  - section: Local model source check; original PDF
    page: 7
    quote: "All LSM analyses were implemented with the freely \navailable CLSM Matlab\
      \ package.72\nTract disconnection analyses\nTo evaluate the impact of tract-level\
      \ disconnection \nseverity on auditory sentence comprehension, we performed\
      \ \nPearson correlations analyses, Bonferroni corrected for the \nnumber of\
      \ tracts (alpha = 0.0038)."
    supports: statistics
  - section: Local model source check; original PDF
    page: 10
    quote: "Interestingly, the disconnection of the left \nSLF and AF only affected\
      \ the comprehension of certain types \nof complex sentence structures: the disconnection\
      \ of the SLF \nimpacted the comprehension of sentences with subject extrac­\n\
      tion, while the disconnection of both the SLF and the AF af­\nfected the comprehension\
      \ of sentences containing object \nextraction."
    supports: claim
  - section: Local model source check; original PDF
    page: 13
    quote: "Also, although \nthe CYCLE-R controls for a number of linguistic variables\
      \ \nacross sentence types (e.g. word frequency), other variables \nare not controlled\
      \ (e.g. sentence length), thus limiting the \nability of creating controlled\
      \ minimal pairs.9 Another limita­\ntion is that our disconnection analyses relied\
      \ on indirect \nmeasures of structural disconnection, as diffusion tensor im­\n\
      aging data were only available for a subset of participants."
    supports: limitation
  - section: Local model source check; original PDF
    page: 7
    quote: "Indirect structural disconnection mapping\nThe Lesion Quantification Toolkit54\
      \ was used to model \nthe effects of each lesion on the typical white matter\
      \ con­\nnectome to estimate the degree of white matter tract dis­\nconnection."
    supports: method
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
  - page: 7
    quote: "Two of 131 participants \ndid not have accuracy scores for the subject\
      \ extraction and \nobject extraction sentence groups. Pairwise deletion was\
      \ \nchosen to preserve as much information as possible for \neach analysis."
    supports: sample
    section: PDF source check, 2026-12-07 repair
  - page: 10
    quote: "Interestingly, the disconnection of the left \nSLF and AF only affected\
      \ the comprehension of certain types \nof complex sentence structures: the disconnection\
      \ of the SLF \nimpacted the comprehension of sentences with subject extrac­\n\
      tion, while the disconnection of both the SLF and the AF af­\nfected the comprehension\
      \ of sentences containing object \nextraction. Comprehension of passive sentences\
      \ was not sig­\nnificantly affected by the disconnection of any dorsal tracts."
    supports: claim
    section: PDF source check, 2026-12-07 repair
  edits:
  - by: agent:codex
    date: '2026-12-07'
    fields:
    - author_limitations
    - source_passages
    - sample
    - lesion_mapping.n_analysed
    - notes
    note: Verified CC BY PDF Methods, Results, Fig. 3 and limitations; pending independent
      review.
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
    decision: pass
    submission: logs/auto_review/human_audits/2026-12-08-completion/submission.json
    followup: null
    source_sha256: 95c7ba0fbcae47fa0a2b9e4464989b20bd28acf6336150aaa28d95ac1d563b83
    reviewed_entry_sha256: 7355adf01521f33e59726e75494d1043cf98155952bd7c503f03298db32fea42
    date: '2026-12-08'
    corrected_by: null
    correction_verified: true
    automatic_resume: false
reviewer: human:Michele
reviewed_on: '2026-12-08'
last_reviewed: '2026-12-07'
---
# Left Arcuate Fasciculus / Superior Longitudinal Fascicle (Dorsal Language Pathway)

Saur et al. (2008) identify this composite fiber bundle as the structural backbone of the
dorsal language stream, connecting the superior temporal gyrus (posterior and anterior) to
the premotor cortex (BA44 pars opercularis and BA6 dorsal premotor). The pathway was defined
by combining fMRI activation seeds (from pseudoword > word repetition contrast) with
probabilistic DTI tractography using a novel Monte Carlo random-walk method.

The dorsal pathway is proposed to subserve auditory-motor mapping (mapping phonemic
representations onto articulatory representations). A speculative clinical implication offered
by the authors is that disruption of this pathway may underlie conduction aphasia.
