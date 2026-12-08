---
id: subacute_naming_recovery
name: Naming recovery in subacute aphasia
kind: impairment
findings:
- id: f1
  target: anomia
  target_kind: impairment
  claim: Naming accuracy significantly improved at the group level between the first
    and second assessments in subacute poststroke aphasia patients.
  direction: likely
  relationship: correlational
  method: behavioral_only
  sample:
    n: 10
    population: participants with aphasia due to first-ever left-hemisphere stroke
    phase: mixed
    time_post_onset: 'First naming assessment: 17–62 days after stroke (mean 39.4).
      Second: 50–96 days (mean 72.8). Enrolment was within 3 months.'
    cohort: convenience subsample from a multicenter RCT on tDCS
  statistics:
    threshold: P = .015
    effect_size: t(9) = -3.0
  confounders_controlled: []
  confounders_not_controlled:
  - tDCS intervention
  region_definition:
    kind: not_reported
    description: not applicable
  author_limitations:
  - small sample size
  - predominantly male
  - varied timing of data collection
  evidence_quality: cohort
  strength: moderate
  notes: The improvement was observed from a mean BNT score of 34.8 to 40.5. Participants
    received naming therapy, with mixed tDCS/sham exposure. This group change is not
    an estimate of untreated natural recovery or a causal treatment effect.
  outcome_timing:
    type: longitudinal
    interval: approximately 1 month
  provenance:
    extracted_by: model:gemma4:31b
    extracted_on: '2026-11-19'
    paper_section: Main PDF, local model source check
    confidence: medium
    flags:
    - human_approval_pending
    - model_source_check_not_human_review
    - paper_completeness_pending
  citation: '@BlomSmink2020'
  source_passages:
  - section: Local model source check; original PDF
    page: 2
    quote: "Methods\nParticipants\nTen participants (7 men; mean age: 61.8 ± 7.8 years)\
      \ with \naphasia due to first-ever left-hemisphere stroke completed \nthe study."
    supports: sample
  - section: Local model source check; original PDF
    page: 2
    quote: "Naming \ntherapy comprised of 2 weeks of daily 45-minute individual \n\
      sessions.13 The naming therapy protocol was based on \nCueing Hierarchy Therapy.14\
      \ For detailed description of the \ntherapy protocol, see Spielmann et al.13\n\
      All participants were within 3 months post onset at the \ntime of the study,\
      \ had Dutch as their native language, were \nright-handed prior to stroke as\
      \ assessed with the Edinburgh \nHandedness Inventory,15 had normal hearing,\
      \ and normal or \ncorrected-to-normal vision."
    supports: sample
  - section: Local model source check; original PDF
    page: 2
    quote: "The participants were a convenience subsample recruited \nfrom a multicenter\
      \ randomized controlled trial (RCT) on \ntranscranial direct current stimulation\
      \ (tDCS) in subacute \naphasia rehabilitation13 that showed no effect of tDCS\
      \ ver-\nsus sham.18 The participants in the present study were all \nrecruited\
      \ from the in- and outpatient rehabilitation clinic of \nRijndam Rehabilitation,\
      \ Rotterdam, The Netherlands, had \n"
    supports: sample
  - section: Local model source check; original PDF
    page: 3
    quote: "The language outcome measure was change in BNT \nscores."
    supports: method
  - section: Local model source check; original PDF
    page: 3
    quote: "The first assessment was performed at a mean of \n39.4 ± 14.1 days post\
      \ onset (range: 17-62 days post onset) \nand the second assessment at a mean\
      \ of 72.8 ± 14.8 days \npost onset (range: 50-96 days post onset)."
    supports: method
  - section: Local model source check; original PDF
    page: 6
    quote: "At the group level, the BNT score improved significantly \nfrom 34.8 (SD\
      \ = 15.7) at the first assessment to 40.5 \n(SD = 15.1) at the second assessment,\
      \ t(9) = −3.0, P = .015."
    supports: claim
  - section: Local model source check; original PDF
    page: 6
    quote: "At the group level, the BNT score improved significantly \nfrom 34.8 (SD\
      \ = 15.7) at the first assessment to 40.5 \n(SD = 15.1) at the second assessment,\
      \ t(9) = −3.0, P = .015."
    supports: statistics
  - section: Local model source check; original PDF
    page: 9
    quote: "A first limitation is the \nsmall sample size."
    supports: limitation
  - section: Local model source check; original PDF
    page: 9
    quote: "Another \nlimitation is that the participants were predominantly male\
      \ \n(7 men, 3 women)."
    supports: limitation
  - section: Local model source check; original PDF
    page: 9
    quote: "A third limitation is that the time post onset at \nwhich the behavioral\
      \ and tractography data were obtained \nvaried across individuals and between\
      \ measurements."
    supports: limitation
  - section: Local model source check; original PDF
    page: 9
    quote: "A fourth limi-\ntation is that some of the participants received tDCS,\
      \ \nwhereas others did not, which might potentially have influ-\nenced the behavioral\
      \ and neural results at the individual \nlevel."
    supports: confounders
  review:
    reviewer: model:qwen3.8:27b
    reviewed_on: '2026-12-07'
    tier: A
    extractor: model:gemma4:31b
  audited_by: human:Michele
  human_audit:
    decision: accept_with_correction
    submission: logs/auto_review/human_audits/2026-12-08/submission.json
    corrected_by: agent:codex
    source_sha256: eced2b5115c01465a6bcf6c63cd51aa6557fe1951db56dbb4a245ddd49aef701
    date: '2026-12-08'
    correction_verified: true
    automatic_eligibility_override: false
schema_version: '2.8'
status: approved
created_by: agent:relationship-converter
created_on: '2026-11-19'
relationship_review:
  paper: BlomSmink2020
  proposal_id: U012
  review_status_sha256: b7df07adba3a8cfe0cae0aa9bcda7dedd479dd60d5b253dbf60ee61134fc5e91
  review_binding:
    version: relationship-review-v4
    input_hashes:
      pdf: eced2b5115c01465a6bcf6c63cd51aa6557fe1951db56dbb4a245ddd49aef701
      A/passages.json: ff4b1c8ed29b3987eae705ee5e6761b8c8f12ffb38bbc70434eebf882719fe2a
      A/raw.json: ced54a95f31911d7f40f4db457e3294a5349395765b250217abc08aded732cac
      A/source-units.json: 7835f71cd5814c23fc9874d12fdd9d58b9cc526532c46e2f0990839c1d1b248f
      A/full-source-units.json: 6d6dc2a753f2ab8ab2acbe0db0b4d9327332aeea4ba726ee5e87f0f46499eaea
      A/meta.json: 2a642ed022a132eca02c7d2234a34eec6fd69e8dfd32a9da9d0948bd051983f5
      A/table-images/TABLE-1-page-3-1.png: 5c9971b3404b4ff7aa7273da0eacf93acfcdcb50427453517b375f1dff205a4a
      A/table-images/page-3.png: f6213235fc137bc6adecdcd6463071e169be07c3e38e2e9413cd2470cb45d18d
      A/table-images/page-6.png: 30255dfc820398fd611fd4d9f05956b62a12609abc668a9d6374a0bed92f810f
      A/table-images/TABLE-3-page-8-1.png: a284ae152a819ffc5a079a6b44217112ede12bfd728a103edae298f289f96c0d
      A/table-images/page-8.png: 373828001e352dc31eaeb9c6baf770e7b428dbfa42accd81462d499edb54e4df
      A/table-images/TABLE-2-page-6-1.png: 139311f4499bdb0434a1a9e444ff1628e72ed9d086a43675d591ed15e91cd8e0
      A/table-images/manifest.json: f74a3ca614deec942b6c0115bc0952b5dc69aea4d99d07290afb4c59b61fb56a
      A/clauses/window-03/raw.json: 4690fb45c37b4b799cb7b3754e9a646e53ea83e3dc9b7b358bbaa2d49b6ccf38
      A/clauses/window-03/prompt.txt: edec749e7f77fa8ebf5b82d00ebb4e9f876806460585ebd220e5920889c57191
      A/clauses/window-03/meta.json: f7e4b2d78ae64b0ba873f67370e27732eafc64c26d08e5fb677c89c434582bd2
      A/clauses/window-04/raw.json: c52834e773f1bc81b55b07daf05d4b3414b400e0c612fc767418852391f2910b
      A/clauses/window-04/prompt.txt: 99d1b16c3b2f5e56c28d7cc05d93dd85260d62362835f1cd6f883dde9df8a0b3
      A/clauses/window-04/meta.json: d47ddac2f52b08d51d0e04e373716144387c26bb47cd065f74094005c38dcb4e
      A/clauses/window-05/raw.json: 8d769cbea1aa29a899f1e7cc1e89afd212d71e57bc99ea843be62cf6c94f1e61
      A/clauses/window-05/prompt.txt: ba2690b5877c2f9548f8efe5ae0e7fbf357b82bc9948e53ee3bfacc962e44c20
      A/clauses/window-05/meta.json: b684fbda9946776c192a7b52567770f32ad87879c8c632255cbd0fa0e2ec21ea
      A/clauses/window-02/raw.json: 7e51600fc6f5b4340c4c2b6a16f71c75bf385c022bf8d243d8d93579b375cecb
      A/clauses/window-02/prompt.txt: 272f64ab805a304d3ff14d4ba5a8b48a1add2f9c1a160d4dbfbc33ba173f7356
      A/clauses/window-02/meta.json: 6815ede29ca10bac7f431e267c0f08d95ac30c866e7cc474a40fb868df518130
      A/clauses/window-01/raw.json: 9eb9555960ec595ca13edcbe8433f94a7cd5dfe44a5e389ce0c38b41b541968f
      A/clauses/window-01/prompt.txt: 1284b56b72ff8cd6eb7ea7ab41306ddbbd30d687d9d025bfeb2b336c9d2d98cc
      A/clauses/window-01/meta.json: 530cb56d351bb18512e298ee6566de00333c254d0d80bca4f2236096f4be8970
      A/clauses/window-06/raw.json: 8de0b2a3c16e3d1a0288a35d98d9658399f701fb39b5e430632d7572f3290ad1
      A/clauses/window-06/prompt.txt: 2cad4a8e00fd665bfb231196c6621cdad8a6608e30a49250eafc3a27dc2aa1cd
      A/clauses/window-06/meta.json: 9a68e46da520e2d162b07b489baa4e89ed936352cf07d1c6260752ed62e45f85
      A/tables/TABLE-3-page-8-3/raw.json: d083050cec82230e91c5ff283d7d31c62059e120279c864ec0e757b570c20c48
      A/tables/TABLE-3-page-8-3/prompt.txt: 397a53b25ea76be54bd32210610265229da4c7bfeee3abf370cf1e851cfba2ac
      A/tables/TABLE-3-page-8-3/meta.json: d2bdabafbc048b4819afaa396505318207fa73c3effa6729329e65e512077199
      A/tables/TABLE-2-page-6-2/raw.json: 83033a295ffe92225dabbb2ea19939b61a2ac06a3f524389f83cece5f987a1f2
      A/tables/TABLE-2-page-6-2/prompt.txt: b9b4c52d02ab309a653ded4edb8ede36b50d3dcf8376d59243f7b646f323821c
      A/tables/TABLE-2-page-6-2/meta.json: 1fa20e9222eb35a43bbc82c2976da2a21294d0359d8ab1f95e1b22872cb89d85
      A/tables/TABLE-1-page-3-1/raw.json: 6875bc166f430d73e1fdd8e07474626b3a00f19b69747a404c96c15b72dc14ba
      A/tables/TABLE-1-page-3-1/prompt.txt: 597aebf9bbc5d02962a8bb758a1bdb9e78da59fc5599a491ff50cfd967044ede
      A/tables/TABLE-1-page-3-1/meta.json: 63ffe73ea10d4ded20a671b8c349154431ca059a7c1b2da9f4a510e06c7fe94c
      B/passages.json: ff4b1c8ed29b3987eae705ee5e6761b8c8f12ffb38bbc70434eebf882719fe2a
      B/raw.json: a6d126bc3f4c460ab01099509dc0ff25af3f5729fb107807c57933103fdbff5e
      B/source-units.json: 7835f71cd5814c23fc9874d12fdd9d58b9cc526532c46e2f0990839c1d1b248f
      B/full-source-units.json: 6d6dc2a753f2ab8ab2acbe0db0b4d9327332aeea4ba726ee5e87f0f46499eaea
      B/meta.json: d67474ab710925e4f2455cb76ce4d6f04ad96b1193153b243dce6ef645162e7c
      B/table-images/TABLE-1-page-3-1.png: 5c9971b3404b4ff7aa7273da0eacf93acfcdcb50427453517b375f1dff205a4a
      B/table-images/page-3.png: f6213235fc137bc6adecdcd6463071e169be07c3e38e2e9413cd2470cb45d18d
      B/table-images/page-6.png: 30255dfc820398fd611fd4d9f05956b62a12609abc668a9d6374a0bed92f810f
      B/table-images/TABLE-3-page-8-1.png: a284ae152a819ffc5a079a6b44217112ede12bfd728a103edae298f289f96c0d
      B/table-images/page-8.png: 373828001e352dc31eaeb9c6baf770e7b428dbfa42accd81462d499edb54e4df
      B/table-images/TABLE-2-page-6-1.png: 139311f4499bdb0434a1a9e444ff1628e72ed9d086a43675d591ed15e91cd8e0
      B/table-images/manifest.json: 7329462efbeb59ad2d6298d10e93c9265b9e3d31d91a672429ee7b1d9441913b
      B/clauses/window-03/raw.json: 64eb64d11a5c0825bf8cec8a5403f3f52deacada99c8287c7f260e345fd2265d
      B/clauses/window-03/prompt.txt: edec749e7f77fa8ebf5b82d00ebb4e9f876806460585ebd220e5920889c57191
      B/clauses/window-03/meta.json: 50c3ad730b3b93676e85f3b5cc113bc557643a2d2cbab69c00d07d169b44aa1b
      B/clauses/window-04/raw.json: 7565769d6243bf67eb5a076c6fcf9c5a5b4b3f6aafa61844505d88eae6685fc4
      B/clauses/window-04/prompt.txt: 99d1b16c3b2f5e56c28d7cc05d93dd85260d62362835f1cd6f883dde9df8a0b3
      B/clauses/window-04/meta.json: 52dd17a6270785e26750232c303225b65a664ee43cb127efbc4cbea947ed8e01
      B/clauses/window-05/raw.json: f5c879eb5cf94040e306ae337b5b281a2592823cb231bd4fafd0fad2ee7f17a9
      B/clauses/window-05/prompt.txt: ba2690b5877c2f9548f8efe5ae0e7fbf357b82bc9948e53ee3bfacc962e44c20
      B/clauses/window-05/meta.json: 11e68f56d908be1b618416c0459212c88578b254fbd9979b9c82b87eedb67c2c
      B/clauses/window-02/raw.json: 60d7363288ec7f10a7906227de6f0fa437730937a8a42fe4e68fa956f23f728e
      B/clauses/window-02/prompt.txt: 272f64ab805a304d3ff14d4ba5a8b48a1add2f9c1a160d4dbfbc33ba173f7356
      B/clauses/window-02/meta.json: bdd8def04a480a08d754c97d72c30610568fe28c27658e268ddddd70e6b8ec5e
      B/clauses/window-01/raw.json: 6a9e98a240a51db298ca84774c0d84af6882db93d7e42a1d0098d416029f1e4c
      B/clauses/window-01/prompt.txt: 1284b56b72ff8cd6eb7ea7ab41306ddbbd30d687d9d025bfeb2b336c9d2d98cc
      B/clauses/window-01/meta.json: 781c542d03a008855260688cab4342db37d5b96832853f34370ca48e72417faf
      B/clauses/window-06/raw.json: c14c9df4b4e6d349dc20204e61fe4ab1213d18e3226f87ab8d577fa0b89b6ae0
      B/clauses/window-06/prompt.txt: 2cad4a8e00fd665bfb231196c6621cdad8a6608e30a49250eafc3a27dc2aa1cd
      B/clauses/window-06/meta.json: 0e5aea106d959af5a01f239ae3827e6381335bbdbf54af5eca9313adc97af216
      B/tables/TABLE-3-page-8-3/raw.json: 219462a6c3aabd0eb918f8330b6765a0c4e22a63c492454a8c0a55f413f40390
      B/tables/TABLE-3-page-8-3/prompt.txt: 397a53b25ea76be54bd32210610265229da4c7bfeee3abf370cf1e851cfba2ac
      B/tables/TABLE-3-page-8-3/meta.json: 6a0c9c2dd3df2089eed6389c836d7cbb222a77f2d28ce339b1146eadde72a3eb
      B/tables/TABLE-2-page-6-2/raw.json: 96a103cd41e7d924b884f19929106f3e14062ca2f92e6a9b72c6e5e8ed27d4bc
      B/tables/TABLE-2-page-6-2/prompt.txt: b9b4c52d02ab309a653ded4edb8ede36b50d3dcf8376d59243f7b646f323821c
      B/tables/TABLE-2-page-6-2/meta.json: b79c050f4b4c9c777192ecbb56024f33c9dc2cc333d626940c9e5825a906daa4
      B/tables/TABLE-1-page-3-1/raw.json: 0911d7edd03a457614408a9668c6a472c5ca03be31e2fc8145d34903795ac586
      B/tables/TABLE-1-page-3-1/prompt.txt: 597aebf9bbc5d02962a8bb758a1bdb9e78da59fc5599a491ff50cfd967044ede
      B/tables/TABLE-1-page-3-1/meta.json: faec968f3ebec9f6481960bca52696a6960ef70e77982a09772532fedd9f3b4e
    code:
      relationship_review.py: e1418d43751ffa47aebde470eca9d70747211671c954e9423a376203ee2281a0
      relationship_evidence.py: 531c8a74f366f92842f315f2722b2ba7dbdbeaf052aefa60cdf0c8365ccd6fbb
      ollama_client.py: 4f76f789470a78483698ab86b038600fc2e8c2281692a370bea05f364cee76ea
      strict_data.py: 1b2d69dbbb3b87e23d461caecf0302db7464712a2b2613624bde4a3512473d0b
    model: gemma4:26b
    model_digest: 48eb98ec778c163d87f69d735fcdd79e345063af9af4685613fd018ae5debf5e
    host: http://localhost:11434
    max_output_tokens: 20000
  proposal:
    evidence_ids:
    - P6-S1-C7
    qualifier_ids: []
    context_ids:
    - P3-S1-C3
    - P3-S1-C2
    table_ids: []
    exposure:
      text: ''
      source_id: ''
    outcome:
      text: BNT
      source_id: P3-S1-C2
    relation: change_over_time
    effect_unit: descriptive
    result_status: reported_detected
    outcome_type: change_from_baseline
    direction: positive
    direction_source_id: P6-S1-C7
    origin: current_study
    label_match_candidates: {}
    id: U012
    flags: []
    linked_tables: []
    approved: false
    status: requires_source_review
    context_candidates:
    - P2-S2-C7
    - P2-S2-C8
    - P2-S3-C6
    - P3-S1-C1
    - P3-S1-C10
    - P3-S1-C11
    - P3-S1-C12
    - P3-S1-C4
    - P3-S1-C5
    - P3-S1-C6
    - P3-S1-C7
    - P3-S1-C8
    - P3-S1-C9
    - P5-S1-C1
    - P5-S1-C3
    - P5-S1-C4
    - P5-S1-C5
    - P6-S1-C10
    - P6-S1-C11
    - P6-S2-C1
    - P9-S2-C10
    - P9-S2-C12
    - P9-S2-C13
    - P9-S2-C5
    - P9-S2-C6
    - P9-S2-C7
    - P9-S2-C8
    - P9-S2-C9
    - P9-S3-C2
    - P9-S3-C5
    context_policy: Script-attached frame, Methods and nearby source passages; candidates
      are not confirmed analysis-specific controls
    conditional_or_conflicting_unit_ids: []
    digest: 7c51d0ca2727f89b2aea687dace55cdedb18100a4c554b952613772726486d89
  audit:
    coverage_issues:
    - Result passage disposed without unit P5-S1-C6
    - Result passage disposed without unit P5-S1-C7
    - Result passage disposed without unit P6-S1-C1
    - Result passage disposed without unit P6-S1-C2
    - Result passage disposed without unit P6-S1-C3
    - Result passage disposed without unit P6-S1-C4
    - Result passage disposed without unit P6-S1-C10
    - Accounting without a linked unit P6-S1-C11
    - Result passage disposed without unit P6-S2-C1
    - Accounting without a linked unit P6-S2-C5
    - Unaccounted source passage P6-S1-C11
    - Unaccounted source passage P6-S2-C5
    - Result passage disposed without unit P9-S1-C1
    - Result passage disposed without unit P9-S1-C2
    - Unresolved source passage P9-S1-C3
    - Result passage disposed without unit P9-S1-C4
    - Accounting without a linked unit P9-S3-C3
    - Accounting without a linked unit P9-S3-C4
    - Unaccounted source passage P9-S3-C4
    - Unaccounted source passage P9-S3-C3
    unattached_null_or_qualifier_ids:
    - P5-S1-C6
    - P6-S1-C10
    - P6-S3-C3
    suppressed_nonrepresented_units: 15
    default_disposition_count_requires_completeness_check: 123
    unselected_timing_passages:
    - P1-S2-C9
    - P2-S2-C3
    - P2-S2-C4
    - P2-S2-C7
    - P2-S2-C10
    - P8-S1-C3
    - P9-S2-C12
    personal_effect_slots_without_result_classification: []
    held_frame_selections:
    - slot: dependent_variable_statement
      source_id: P6-S1-C11
      reason: Requires a Methods outcome definition; model selection retained for
        inspection only
    - slot: validation
      source_id: P2-S3-C3
      reason: No validation-design cue; inspect the source rather than inferring a
        design
    - slot: limitations
      source_ids:
      - P9-S2-C6
      - P9-S2-C7
      - P9-S2-C8
      - P9-S2-C9
      - P9-S2-C10
      - P9-S2-C11
      - P9-S2-C12
      - P9-S2-C13
      - P9-S3-C5
      reason: Runaway selection (>8 passages); entire slot requires source review
    empty_frame_slots_require_confirmation:
    - validation
    - limitations
    - personal_factors
    - tested_personal_effects
    - adjustment_roles
    unclassified_extraction_ids: []
    table_review_required:
    - TABLE-1-page-3-1
    - TABLE-2-page-6-2
    - TABLE-3-page-8-3
    unlinked_tables:
    - TABLE-3-page-8-3
    source_anomalies: []
    visual_review_required:
      scope: All main-paper figures and table crops
      note: Automatic crops and matching transcriptions do not certify visual completeness.
        Figures are not automatically interpreted.
      caption_candidate_units:
      - P2-S3
      - P3-S2
      - P4-S1
      - P5-S1
      - P5-S2
      - P6-S1
      - P6-S2
      - P7-S1
      - P8-S1
      - P9-S3
    approval: Not performed. Structural checks and model selections do not establish
      semantic correctness.
  study_frame:
    slots:
      analysed_sample:
      - P2-S2-C4
      recruited_sample:
      - P2-S2-C10
      eligibility:
      - P2-S2-C7
      - P2-S2-C8
      imaging_provenance:
      - P3-S1-C5
      imaging_timing:
      - P3-S1-C4
      outcome_timing:
      - P3-S1-C3
      outcome_definition:
      - P3-S1-C2
      validation: []
      analysis_restrictions:
      - P5-S1-C5
      dependent_variable_statement:
      - P5-S1-C3
      - P5-S1-C4
      limitations: []
      personal_factors: []
      tested_personal_effects: []
      adjustment_roles: []
      explicitly_not_adjusted:
      - P9-S3-C3
      - P9-S3-C4
      descriptive_personal_factors:
      - P2-S2-C4
      - P3-S2-C12
    outcome_type: change_from_baseline
    imaging_vs_outcome: mixed
    validation_type: none_described
    held_selections:
    - slot: dependent_variable_statement
      source_id: P6-S1-C11
      reason: Requires a Methods outcome definition; model selection retained for
        inspection only
    - slot: validation
      source_id: P2-S3-C3
      reason: No validation-design cue; inspect the source rather than inferring a
        design
    - slot: limitations
      source_ids:
      - P9-S2-C6
      - P9-S2-C7
      - P9-S2-C8
      - P9-S2-C9
      - P9-S2-C10
      - P9-S2-C11
      - P9-S2-C12
      - P9-S2-C13
      - P9-S3-C5
      reason: Runaway selection (>8 passages); entire slot requires source review
    policy: All slots and enums remain unverified. Held selections are not evidence
      of absence. Original response is preserved in frame/raw.json.
  approved: false
  source_check:
    checked_by: model:gemma4:31b
    model_digest: 92808281a855666acf35743d49004bb30c810152cd004baf78f31b4578920e49
    date: '2026-11-19'
    approved: false
    pdf_sha256: eced2b5115c01465a6bcf6c63cd51aa6557fe1951db56dbb4a245ddd49aef701
    scope: One candidate checked against main-PDF text; not visual inspection or paper
      completeness certification
    checks:
      population: supported
      timing: supported
      anatomy: not_applicable
      outcome: supported
      direction: supported
      statistics: supported
      adjustment: not_applicable
      limitations: supported
      current_study: supported
    reason: The study reports a significant improvement in naming accuracy (BNT) at
      the group level between two assessments in subacute poststroke aphasia patients.
      The phase is corrected to 'mixed' as the participants were within 3 months post-onset,
      spanning the subacute period.
    semantic_checker: qwen3.8:27b
    semantic_checker_digest: 47951e4a666180bc2aedfc93c169472f2de783696fe196efbf063f5730ecf163
    binding:
      version: source-check-v9
      model: gemma4:31b
      model_digest: 92808281a855666acf35743d49004bb30c810152cd004baf78f31b4578920e49
      checker_model: qwen3.8:27b
      checker_digest: 47951e4a666180bc2aedfc93c169472f2de783696fe196efbf063f5730ecf163
      pdf_sha256: eced2b5115c01465a6bcf6c63cd51aa6557fe1951db56dbb4a245ddd49aef701
      review_sha256: b7df07adba3a8cfe0cae0aa9bcda7dedd479dd60d5b253dbf60ee61134fc5e91
      code_sha256: c4990b312b89d877f48d77735e70a586b005625965757df1d4ed44455c73c4f5
      converter_sha256: 048f1e35905528676837a00b1b2406b1c97cb1eb47c48d63f121a5c00cc0afeb
      schema_sha256: 09335e2c6adf91057d31449f9743b179f23448be337fedadaa33e9f99fb35500
      max_output_tokens: 6000
      host: http://localhost:11434
    remaining:
    - Human approval
    - Main-paper figure/table and completeness review
    semantic_audit:
      verdict: accept
      checks:
        population: supported
        timing: supported
        anatomy: not_applicable
        outcome: supported
        direction: supported
        statistics: supported
        adjustment: supported
        limitations: supported
        current_study: supported
        target_label: supported
        cohort_identity: supported
      issues: []
    format_normalizations: []
resolved_reviewer_marks:
- id: relationship-source-check
  page: 2
  quote: "Methods\nParticipants\nTen participants (7 men; mean age: 61.8 ± 7.8 years)\
    \ with \naphasia due to first-ever left-hemisphere stroke completed \nthe study."
  status: done
  by: agent:relationship-converter
  date: '2026-11-19'
  note: 'Before approval: verify mapped claim/target, anatomy, timing, personal-factor
    roles, all qualifiers, source audit issues and main-PDF tables/figures; check
    missing results. This model proposal is not verified.'
  resolved_by: model:qwen3.8:27b
reviewer: model:qwen3.8:27b
reviewed_on: '2026-12-07'
review_tier: A
---
# Source review required

This draft is unapproved. The full audit and original proposal are retained in the frontmatter. Resolve the pending source-check mark before approval.
