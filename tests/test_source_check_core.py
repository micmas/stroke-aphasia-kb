"""Core conversion boundaries; scientific quality is assessed on source pilots."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import jsonschema
import source_check_core as core


class CoreTests(unittest.TestCase):
    def test_every_question_requires_evidence_and_can_hold(self):
        names=['analysis_identity','direction','construct','qualifications','missing_material_caveat']
        audit={'source_result':'A null association.', 'own_result_source_ids':['result'],
            'result_status':'not_detected','patient_measurement':'regional_lesion_load','checks':{
            key:{'answer':'fits','reason':'The source supports the qualified null.','source_ids':['result']}
            for key in names}, 'optional_pending':[]}
        schema=core.review_schema({'result'})
        jsonschema.validate(audit,schema)
        self.assertEqual(core.review_decision(audit)['verdict'],'draft')
        for status in ['robustness_only','unresolved_source_conflict','unclear']:
            bad=copy.deepcopy(audit);bad['result_status']=status
            self.assertEqual(core.review_decision(bad)['verdict'],'hold')
        bad=copy.deepcopy(audit);bad['patient_measurement']='template_lesion_overlap'
        self.assertEqual(core.review_decision(bad,{'direction':'no_effect','method':'DTI'})['verdict'],'hold')
        for name in names:
            bad=copy.deepcopy(audit);bad['checks'][name]['answer']='unclear'
            self.assertEqual(core.review_decision(bad)['verdict'],'hold')
        for ids in [[], ['invented']]:
            bad=copy.deepcopy(audit);bad['checks']['direction']['source_ids']=ids
            with self.assertRaises(jsonschema.ValidationError):jsonschema.validate(bad,schema)

    def test_context_is_allowed_but_cannot_replace_primary_result(self):
        rows={'passages':[{'evidence_id':sid,'source':{'text':text}} for sid,text in
            [('result','An association was detected.'),('context','Fifty participants were studied.')]]}
        card={'decision':'draft','kind':'predictor','bucket':'predictors','sample_n':51,
            'population':'Selected cohort','timing':'Concurrent',
            'claim':'Qualified association','qualifications':['Only in the selected population'],
            'optional_pending':[], 'passages':[
                {'source_id':'result','supports':'claim'}, {'source_id':'context','supports':'claim'},
                {'source_id':'context','supports':'sample'},{'source_id':'context','supports':'method'}]}
        original=copy.deepcopy(card)
        prepared,changes=core.prepare_card(card,{'evidence_ids':['result']},rows)
        self.assertEqual(card,original)
        self.assertEqual(prepared['claim'],card['claim'])
        self.assertEqual(prepared['qualifications'],card['qualifications'])
        self.assertIsNone(prepared['sample_n'])
        self.assertEqual(changes[0]['action'],'not_transcribed')
        with self.assertRaisesRegex(ValueError,'primary evidence'):
            core.prepare_card(card,{'evidence_ids':['another_result']},rows)

    def test_image_reading_supersedes_bad_numbers_without_changing_quote(self):
        rows={'passages':[{'evidence_id':'result','source':{'text':'Minimum 41 months after stroke; Thirty-six participants.'}}],
            'visual_readings':{'result':{'status':'agreed_model_transcription','transcription':'Minimum >1 month after stroke; Thirty-six participants.'}}}
        card={'decision':'draft','kind':'predictor','bucket':'predictors','sample_n':36,
            'population':'Thirty-six participants','timing':'Minimum 41 months after stroke',
            'claim':'Association','qualifications':[],'optional_pending':[],
            'passages':[{'source_id':'result','supports':role} for role in ['claim','sample','method']]}
        original=copy.deepcopy(rows)
        prepared,changes=core.prepare_card(card,{'evidence_ids':['result']},rows)
        self.assertEqual(prepared['sample_n'],36)
        self.assertIn('sample.time_post_onset',prepared['_pending_fields'])
        self.assertNotIn('41',prepared['timing'])
        self.assertEqual(rows,original)

    def test_disagreeing_table_boundaries_remain_visible_to_both_models(self):
        cell=lambda boundary:{'row_path':['Tract',boundary],'column_path':['Adjusted OR (95% CI)'],'raw':'4 (2–8)'}
        evidence={'tables':[{'table_id':'T1','pdf_page':2,'facts':[{'source_A':cell('>15%'),'source_B':cell('≥15%')}]}]}
        hints=core.table_hints(evidence)
        self.assertIn('>15%',hints);self.assertIn('≥15%',hints)
        self.assertIn('UNVERIFIED',hints)

    def test_optional_placeholders_are_explicit_and_never_approval(self):
        card={'entity_id':'test_predictor','name':'Test predictor','kind':'predictor',
            'predictor_type':'clinical','definition':'Measured predictor','assessment':[],
            'target':'anomia','target_kind':'impairment','claim':'No association detected after adjustment.',
            'direction':'no_effect','relationship':'correlational','method':'LSM','therapy':None,
            'sample_n':None,'population':'Selected stroke cohort','timing':'Concurrent',
            'qualifications':['After adjustment','Selected cohort'], 'limitations':[],
            'optional_pending':[],'evidence_quality':'cohort'}
        entry,pending=core.make_entry(card,'2026-11-19','mapper')
        finding=entry['findings'][0]
        self.assertEqual(finding['claim'],card['claim'])
        self.assertIn('After adjustment; Selected cohort.',finding['notes'])
        flags=finding['provenance']['flags']
        for field in ['statistics','sample.n','sample.phase','strength','author_limitations']:
            self.assertIn('not_transcribed:'+field,flags)
        self.assertIn('human_approval_pending',flags)
        self.assertTrue(pending)

    def test_make_entry_conditional_flags_and_schema_validity(self):
        from aphasia_kb import _validate_v2_entry

        def check_valid(entry, bucket):
            wrapped = dict(
                entry,
                schema_version=2.9,
                status='draft',
                created_by='agent:relationship-converter',
                created_on='2026-12-12',
            )
            wrapped['findings'][0]['citation'] = '@Test2026'
            wrapped['findings'][0]['source_passages'] = [
                {'section': 'Results', 'page': 1, 'quote': 'Measured association reported.', 'supports': 'claim'}
            ]
            issues = []
            _validate_v2_entry(wrapped, f'drafts/{bucket}/{wrapped["id"]}__Test2026__R001.md', issues)
            self.assertEqual(issues, [], f'{bucket} issues: {issues}')

        base = dict(
            entity_id='age', name='Age', kind='predictor', predictor_type='demographic',
            definition='Age in years', assessment=[], target='anomia', target_kind='impairment',
            claim='Age was not associated with naming.', direction='no_effect',
            relationship='correlational', therapy=None, sample_n=40,
            population='Stroke cohort', timing='Chronic', qualifications=[], limitations=[],
            optional_pending=[], evidence_quality='cohort',
        )

        # 1. behavioral_only predictor: no imaging_details, lesion_mapping, or region_definition flags
        beh, _ = core.make_entry({**base, 'bucket': 'predictors', 'method': 'behavioral_only'}, '2026-12-12', 'mapper')
        beh_f = beh['findings'][0]
        beh_flags = beh_f['provenance']['flags']
        self.assertNotIn('imaging_details', beh_f)
        self.assertNotIn('lesion_mapping', beh_f)
        self.assertEqual(beh_f['region_definition']['kind'], 'not_reported')
        self.assertFalse(any(fl.startswith(('not_transcribed:imaging_details', 'not_transcribed:lesion_mapping', 'not_transcribed:region_definition')) for fl in beh_flags))
        check_valid(beh, 'predictors')

        # 2. fMRI_activation predictor: has imaging_details flags, not lesion_mapping or region_definition
        fmri, _ = core.make_entry({**base, 'bucket': 'predictors', 'method': 'fMRI_activation', 'predictor_type': 'imaging_metric'}, '2026-12-12', 'mapper')
        fmri_f = fmri['findings'][0]
        fmri_flags = fmri_f['provenance']['flags']
        self.assertIn('imaging_details', fmri_f)
        self.assertNotIn('lesion_mapping', fmri_f)
        self.assertIn('not_transcribed:imaging_details.reference_space', fmri_flags)
        self.assertIn('not_transcribed:imaging_details.atlases_used', fmri_flags)
        self.assertNotIn('not_transcribed:lesion_mapping', fmri_flags)
        self.assertNotIn('not_transcribed:region_definition', fmri_flags)
        check_valid(fmri, 'predictors')

        # 3. LSM region: has imaging_details, lesion_mapping, and region_definition flags
        reg, _ = core.make_entry({**base, 'bucket': 'regions', 'entity_id': 'left_stg', 'name': 'Left STG', 'kind': 'atlas', 'method': 'LSM'}, '2026-12-12', 'mapper')
        reg_f = reg['findings'][0]
        reg_flags = reg_f['provenance']['flags']
        self.assertIn('imaging_details', reg_f)
        self.assertIn('lesion_mapping', reg_f)
        for req in ('not_transcribed:imaging_details.reference_space', 'not_transcribed:imaging_details.atlases_used', 'not_transcribed:lesion_mapping', 'not_transcribed:region_definition'):
            self.assertIn(req, reg_flags)
        check_valid(reg, 'regions')

        # 4. narrative_review: minimal omitted flags
        rev, _ = core.make_entry({**base, 'bucket': 'reviews', 'entity_id': 'aphasia_review', 'name': 'Aphasia review', 'kind': 'review', 'method': 'narrative_review', 'relationship': 'synthesis', 'evidence_quality': 'narrative-review'}, '2026-12-12', 'mapper')
        rev_f = rev['findings'][0]
        rev_flags = rev_f['provenance']['flags']
        self.assertNotIn('imaging_details', rev_f)
        self.assertNotIn('lesion_mapping', rev_f)
        self.assertIn('not_transcribed:strength', rev_flags)
        self.assertIn('not_transcribed:author_limitations', rev_flags)
        self.assertFalse(any(fl in rev_flags for fl in ('not_transcribed:statistics', 'not_transcribed:confounders_controlled', 'not_transcribed:sample.phase')))
        check_valid(rev, 'reviews')

if __name__=='__main__':unittest.main()

class CoreConflictTests(unittest.TestCase):
    def test_adjusted_ratio_conflict_is_exposure_specific_and_conservative(self):
        from unittest.mock import patch
        card={'direction':'no_effect','claim':'Age was not independently associated with aphasia.',
              'qualifications':[],'definition':'Age in years'}
        unit={'evidence_ids':['result'],'exposure':{'text':'Age'},'outcome':{'text':'aphasia'}}
        a={'row_path':['Age'],'column_path':['Adjusted OR (95% CI)'],'raw':'3.97 (1.02–15.46)'}
        table={'caption':'Aphasia','table_id':'T1','pdf_page':7,'agreed_readings':[{'reading_A':a,'reading_B':copy.deepcopy(a)}]}
        with patch('source_check_facets.table_context',return_value=[table]):
            self.assertEqual(len(core.ratio_null_conflicts(card,unit,{})),1)
            for field,value in [('row_path',['Gender']),('column_path',['Crude OR (95% CI)']),
                                ('column_path',['Adjusted OR (90% CI)']),('raw','3.97 (1.00–15.46)')]:
                old=a[field];a[field]=value
                self.assertEqual(core.ratio_null_conflicts(card,unit,{}),[])
                a[field]=old
            table['agreed_readings']=[]
            self.assertEqual(core.ratio_null_conflicts(card,unit,{}),[])

    def test_ranking_cannot_drop_a_tie(self):
        card={'direction':'likely','claim':'RS had the best performance.','qualifications':[]}
        unit={'evidence_ids':['result']}
        evidence={'passages':[{'evidence_id':'result','source':{'text':'Three equally optimal models were found.'}}]}
        review={'own_result_source_ids':['result']}
        self.assertEqual(len(core.source_conflicts(card,unit,evidence,review)),1)
        card['qualifications']=['Three models tied for best performance.']
        self.assertEqual(core.source_conflicts(card,unit,evidence,review),[])


class CardinalGroundingTests(unittest.TestCase):
    def test_complete_cardinals_not_suffixes(self):
        for text, components in [
            ('Thirty-six participants', [6, 30]),
            ('Thirty six participants', [6, 30]),
            ('One hundred and thirty-six participants', [1, 6, 30, 36]),
            ('One hundred thirty six participants', [1, 6, 30, 36]),
            ('Two thousand and thirty-six participants', [2, 6, 30, 36]),
            ('Two thousand one hundred and thirty six participants', [1, 2, 6, 30, 36]),
        ]:
            for n in components:
                with self.subTest(text=text, n=n):
                    self.assertFalse(core.number_present(n, text))
        for text in ['Thirty-six participants', 'Thirty six participants']:
            self.assertTrue(core.number_present(36, text))
        self.assertTrue(core.number_present(6, 'Thirty-six patients and six controls'))
        self.assertTrue(core.number_present(36, 'One hundred participants; thirty-six controls'))
        self.assertTrue(core.number_present(136, 'There were 136 participants'))
        for text in ['−36 participants', '36.5 participants', '136 participants', '3.6e2 participants']:
            self.assertFalse(core.number_present(36, text))

    def test_only_selected_sample_evidence_can_ground_n_without_invention(self):
        for text, n, supported in [
            ('Thirty-six participants were studied.', 6, False),
            ('One hundred and thirty-six participants were studied.', 36, False),
            ('One thousand and thirty six participants were studied.', 36, False),
            ('Thirty six participants were studied.', 36, True),
            ('Thirty-six patients and six controls were studied.', 6, True),
            ('Thirty-six participants were studied.', None, False),
        ]:
            for selected in [True, False]:
                with self.subTest(text=text, n=n, selected=selected):
                    rows = {'passages': [
                        {'evidence_id': 'result', 'source': {'text': 'An association was detected.'}},
                        {'evidence_id': 'sample', 'source': {'text': text}},
                        {'evidence_id': 'unselected', 'source': {'text': 'Six and thirty-six participants.'}},
                    ]}
                    card = {'decision': 'draft', 'kind': 'predictor', 'bucket': 'predictors',
                            'sample_n': n, 'population': 'Selected cohort', 'timing': 'Concurrent',
                            'claim': 'An association', 'qualifications': [], 'optional_pending': [],
                            'passages': [{'source_id': 'result', 'supports': 'claim'},
                                         {'source_id': 'sample', 'supports': 'sample' if selected else 'method'},
                                         {'source_id': 'result', 'supports': 'method' if selected else 'sample'}]}
                    original = copy.deepcopy(card)
                    prepared, changes = core.prepare_card(card, {'evidence_ids': ['result']}, rows)
                    self.assertEqual(card, original)
                    self.assertEqual(prepared['sample_n'], n if supported and selected else None)
                    if n is not None and not (supported and selected):
                        self.assertTrue(any(c['field'] == 'sample.n' and c['action'] == 'not_transcribed' for c in changes))
                        self.assertTrue(prepared['optional_pending'])


class RegionCatalogAndRoutingTests(unittest.TestCase):
    def test_resolve_region_catalog_falls_back_to_root_for_staging_repo(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'repo'
            staging = Path(tmp) / 'staging'
            (root / 'regions').mkdir(parents=True)
            staging.mkdir(parents=True)
            (root / 'regions/left_stg.md').write_text('---\nid: left_stg\nname: Left STG\n---\n')

            with patch.object(core, 'ROOT', root):
                catalog = core._resolve_region_catalog(staging)
                self.assertIn('left_stg', catalog)

                (staging / 'regions').mkdir(parents=True)
                (staging / 'regions/custom_roi.md').write_text('---\nid: custom_roi\nname: Custom ROI\n---\n')
                own_catalog = core._resolve_region_catalog(staging)
                self.assertIn('custom_roi', own_catalog)
                self.assertNotIn('left_stg', own_catalog)

    def test_behavioral_only_flags_visual_mri_ct_and_lesion_volume_definitions(self):
        from source_routing import route_conflicts

        imaging_defs = [
            'Total Fazekas score on T2-weighted MRI',
            'Leukoaraiosis visual rating',
            'White-matter hyperintensity (WMH) burden',
            'Visual inspection of CT scans',
            'Lesion volume segmented on MRI',
        ]
        for definition in imaging_defs:
            card = {
                'bucket': 'predictors',
                'kind': 'predictor',
                'entity_id': 'test_pred',
                'method': 'behavioral_only',
                'predictor_type': 'clinical',
                'target_kind': 'impairment',
                'definition': definition,
            }
            with self.subTest(definition=definition):
                self.assertIn('route_conflict:behavioral_imaging_definition', route_conflicts(card, 'non_imaging'))

        for definition in ('Age in years', 'Boston Naming Test score', 'WAB-AQ severity'):
            card = {
                'bucket': 'predictors',
                'kind': 'predictor',
                'entity_id': 'test_pred',
                'method': 'behavioral_only',
                'predictor_type': 'behavioural',
                'target_kind': 'impairment',
                'definition': definition,
            }
            with self.subTest(definition=definition):
                self.assertEqual(route_conflicts(card, 'non_imaging'), [])


class CoreRoleAndRulesTests(unittest.TestCase):
    def _base_card(self, passages):
        return {
            'decision': 'draft',
            'kind': 'predictor',
            'bucket': 'predictors',
            'method': 'DTI',
            'predictor_type': 'imaging_metric',
            'entity_id': 'af_fa',
            'target_kind': 'impairment',
            'sample_n': 36,
            'population': 'Thirty-six patients',
            'timing': 'Chronic',
            'claim': 'AF integrity correlated with naming.',
            'direction': 'likely',
            'qualifications': [],
            'optional_pending': [],
            'passages': passages,
        }

    def test_limitation_role_accepts_explicit_author_caveats_and_blocks_misuse(self):
        accepted_rows = [
            ('indirect', {'A': 'author_interpretation', 'B': 'methods'}, False,
             'Probability of disconnection is an indirect estimate that may reduce validity due to mismatch.'),
            ('single_fiber', {'A': 'methods', 'B': 'author_interpretation'}, False,
             'Single fiber modeling can cause errors may occur with crossing fibers, and we did not use lesion masks.'),
            ('excluded_dev', {'A': 'population_or_timing', 'B': 'methods'}, False,
             'Assessment times showed large deviations, and we excluded six patients whose tracts were not reconstructed.'),
            ('flagged', {'A': 'author_interpretation', 'B': 'author_interpretation'}, True,
             'Generalizability across hospital centers remains uncertain.'),
        ]
        for sid, cls, contains_lim, text in accepted_rows:
            evidence = {'passages': [
                {'evidence_id': 'res', 'source': {'text': 'Thirty-six patients showed an association.'},
                 'classifications': {'A': 'current_result', 'B': 'current_result'}},
                {'evidence_id': 'meth', 'source': {'text': 'DTI was acquired at 3T.'},
                 'classifications': {'A': 'methods', 'B': 'methods'}},
                {'evidence_id': sid, 'source': {'text': text},
                 'classifications': cls, 'contains_limitation': contains_lim},
            ]}
            card = self._base_card([
                {'source_id': 'res', 'supports': 'claim'},
                {'source_id': 'res', 'supports': 'sample'},
                {'source_id': 'meth', 'supports': 'method'},
                {'source_id': sid, 'supports': 'limitation'},
            ])
            with self.subTest(accepted=sid):
                prepared, _ = core.prepare_card(card, {'evidence_ids': ['res']}, evidence)
                self.assertEqual(prepared['decision'], 'draft')

        rejected_rows = [
            ('prior', {'A': 'prior_study', 'B': 'prior_study'}, True,
             'Prior studies noted sample size limitations.'),
            ('result_only', {'A': 'current_result', 'B': 'current_result'}, False,
             'Mean FA decreased in the excluded group due to restricted range.'),
            ('routine_meth', {'A': 'methods', 'B': 'methods'}, False,
             'Patients underwent 4 weeks of individualized speech rehabilitation.'),
            ('plain_interp', {'A': 'author_interpretation', 'B': 'author_interpretation'}, False,
             'These findings align with dual-stream models of language processing.'),
        ]
        for sid, cls, contains_lim, text in rejected_rows:
            evidence = {'passages': [
                {'evidence_id': 'res', 'source': {'text': 'Thirty-six patients showed an association.'},
                 'classifications': {'A': 'current_result', 'B': 'current_result'}},
                {'evidence_id': 'meth', 'source': {'text': 'DTI was acquired at 3T.'},
                 'classifications': {'A': 'methods', 'B': 'methods'}},
                {'evidence_id': sid, 'source': {'text': text},
                 'classifications': cls, 'contains_limitation': contains_lim},
            ]}
            card = self._base_card([
                {'source_id': 'res', 'supports': 'claim'},
                {'source_id': 'res', 'supports': 'sample'},
                {'source_id': 'meth', 'supports': 'method'},
                {'source_id': sid, 'supports': 'limitation'},
            ])
            with self.subTest(rejected=sid):
                prepared, _ = core.prepare_card(card, {'evidence_ids': ['res']}, evidence)
                self.assertEqual(prepared['decision'], 'hold')
                self.assertIn('evidence_role_conflict:limitation:' + sid, prepared['reason'])

    def test_method_role_allows_population_or_timing_and_blocks_non_methods(self):
        evidence = {'passages': [
            {'evidence_id': 'res', 'source': {'text': 'Thirty-six patients showed an association.'},
             'classifications': {'A': 'current_result', 'B': 'current_result'}},
            {'evidence_id': 'm_timing', 'source': {'text': 'MRI scanning on a 3.0T scanner occurred at 1 and 6 months.'},
             'classifications': {'A': 'population_or_timing', 'B': 'population_or_timing'}},
            {'evidence_id': 'm_prior', 'source': {'text': 'Schlaug et al. reported AF changes.'},
             'classifications': {'A': 'prior_study', 'B': 'prior_study'}},
            {'evidence_id': 'm_res', 'source': {'text': 'FA decreased in 23 patients.'},
             'classifications': {'A': 'current_result', 'B': 'current_result'}},
            {'evidence_id': 'm_interp', 'source': {'text': 'This pattern reflects plasticity.'},
             'classifications': {'A': 'author_interpretation', 'B': 'author_interpretation'}},
        ]}
        ok_card = self._base_card([
            {'source_id': 'res', 'supports': 'claim'},
            {'source_id': 'res', 'supports': 'sample'},
            {'source_id': 'm_timing', 'supports': 'method'},
        ])
        prepared, _ = core.prepare_card(ok_card, {'evidence_ids': ['res']}, evidence)
        self.assertEqual(prepared['decision'], 'draft')

        for bad_sid in ('m_prior', 'm_res', 'm_interp'):
            bad_card = self._base_card([
                {'source_id': 'res', 'supports': 'claim'},
                {'source_id': 'res', 'supports': 'sample'},
                {'source_id': bad_sid, 'supports': 'method'},
            ])
            with self.subTest(bad_sid=bad_sid):
                prepared, _ = core.prepare_card(bad_card, {'evidence_ids': ['res']}, evidence)
                self.assertEqual(prepared['decision'], 'hold')
                self.assertIn('evidence_role_conflict:method:' + bad_sid, prepared['reason'])

    def test_rules_prompt_clarifies_bucket_kind_and_region_anchor(self):
        self.assertNotIn('preferring entries with canonical_file=true', core.RULES)
        self.assertIn('bucket and kind MUST match', core.RULES)
        self.assertIn('region_anchor MUST be an existing CANONICAL REGIONS id or "new"', core.RULES)
        self.assertIn('Never use region_anchor="not_applicable" for a region or cluster', core.RULES)

    def test_limitation_role_handles_ligatures_flagged_limitations_and_discussion_continuations(self):
        base_passages = [
            {'evidence_id': 'res', 'source': {'text': 'Thirty-six patients showed an association.'},
             'classifications': {'A': 'current_result', 'B': 'current_result'}},
            {'evidence_id': 'meth', 'source': {'text': 'DTI was acquired at 3T.'},
             'classifications': {'A': 'methods', 'B': 'methods'}},
            {'evidence_id': 'P9-S2-C6', 'source': {'text': 'Several limitations merit discussion.', 'source_id': 'P9-S2'},
             'classifications': {'A': 'author_interpretation', 'B': 'methods'},
             'contains_limitation': True, 'discussion_location': True},
            {'evidence_id': 'P9-S2-C7', 'source': {'text': 'First, only one center was sampled.', 'source_id': 'P9-S2'},
             'classifications': {'A': 'population_or_timing', 'B': 'population_or_timing'},
             'contains_limitation': False, 'discussion_location': True},
        ]

        accepted_cases = [
            ('ligature_single_fibre', {
                'evidence_id': 'ligature_single_fibre',
                'source': {'text': 'These included the inherent assumption of a single\n\ufb01bre population within each voxel, and consequent inability to\nresolve \ufb01bre crossings.'},
                'classifications': {'A': 'methods', 'B': 'methods'},
                'contains_limitation': False,
                'discussion_location': True,
            }),
            ('flagged_result_heading', {
                'evidence_id': 'flagged_result_heading',
                'source': {'text': 'Limitations\nThe main limitation is the small, heterogeneous sample size; tumor grade did not affect outcome.'},
                'classifications': {'A': 'current_result', 'B': 'current_result'},
                'contains_limitation': True,
                'discussion_location': True,
            }),
            ('result_risk_of_bias', {
                'evidence_id': 'result_risk_of_bias',
                'source': {'text': 'Risk of bias\nThere is a high risk of bias for reviewed studies.'},
                'classifications': {'A': 'current_result', 'B': 'current_result'},
                'contains_limitation': False,
                'discussion_location': False,
            }),
            ('mixed_prior_flagged_disc', {
                'evidence_id': 'mixed_prior_flagged_disc',
                'source': {'text': 'DTI cannot determine cortical terminations with certainty (Hagmann et al., 2006).'},
                'classifications': {'A': 'methods', 'B': 'prior_study'},
                'contains_limitation': True,
                'discussion_location': True,
            }),
            ('P9-S2-C8', {
                'evidence_id': 'P9-S2-C8',
                'source': {'text': 'Second, DTI was performed using four different 3.0 T MRI devices.', 'source_id': 'P9-S2'},
                'classifications': {'A': 'methods', 'B': 'methods'},
                'contains_limitation': False,
                'discussion_location': True,
                'preceding_passage_ids': ['P9-S2-C6', 'P9-S2-C7'],
            }),
        ]
        for sid, row in accepted_cases:
            evidence = {'passages': base_passages + [row]}
            card = self._base_card([
                {'source_id': 'res', 'supports': 'claim'},
                {'source_id': 'res', 'supports': 'sample'},
                {'source_id': 'meth', 'supports': 'method'},
                {'source_id': sid, 'supports': 'limitation'},
            ])
            with self.subTest(accepted=sid):
                prepared, _ = core.prepare_card(card, {'evidence_ids': ['res']}, evidence)
                self.assertEqual(prepared['decision'], 'draft')

        rejected_cases = [
            ('pure_prior_flagged', base_passages, {
                'evidence_id': 'pure_prior_flagged',
                'source': {'text': 'Prior studies noted sample size limitations.'},
                'classifications': {'A': 'prior_study', 'B': 'prior_study'},
                'contains_limitation': True,
                'discussion_location': True,
            }),
            ('mixed_prior_unflagged', base_passages, {
                'evidence_id': 'mixed_prior_unflagged',
                'source': {'text': 'DTI cannot determine cortical terminations with certainty (Hagmann et al., 2006).'},
                'classifications': {'A': 'methods', 'B': 'prior_study'},
                'contains_limitation': False,
                'discussion_location': True,
            }),
            ('mixed_prior_outside_disc', base_passages, {
                'evidence_id': 'mixed_prior_outside_disc',
                'source': {'text': 'DTI cannot determine cortical terminations with certainty (Hagmann et al., 2006).'},
                'classifications': {'A': 'methods', 'B': 'prior_study'},
                'contains_limitation': True,
                'discussion_location': False,
            }),
            ('plain_current_result', base_passages, {
                'evidence_id': 'plain_current_result',
                'source': {'text': 'Mean FA was lower in the severe group than in the mild group.'},
                'classifications': {'A': 'current_result', 'B': 'current_result'},
                'contains_limitation': False,
                'discussion_location': False,
            }),
            ('continuation_outside_disc', base_passages, {
                'evidence_id': 'continuation_outside_disc',
                'source': {'text': 'Second, DTI was performed using four different 3.0 T MRI devices.', 'source_id': 'P9-S2'},
                'classifications': {'A': 'methods', 'B': 'methods'},
                'contains_limitation': False,
                'discussion_location': False,
                'preceding_passage_ids': ['P9-S2-C6', 'P9-S2-C7'],
            }),
            ('P9-S3-C8', [
                row for row in base_passages if not row['evidence_id'].startswith('P9-')
            ] + [
                {'evidence_id': 'P9-S3-C6', 'source': {'text': 'DTI data were acquired.', 'source_id': 'P9-S3'},
                 'classifications': {'A': 'methods', 'B': 'methods'},
                 'contains_limitation': False, 'discussion_location': True},
            ], {
                'evidence_id': 'P9-S3-C8',
                'source': {'text': 'Second, DTI was performed using four different 3.0 T MRI devices.', 'source_id': 'P9-S3'},
                'classifications': {'A': 'methods', 'B': 'methods'},
                'contains_limitation': False,
                'discussion_location': True,
                'preceding_passage_ids': ['P9-S3-C6'],
            }),
        ]
        for sid, extra_base, row in rejected_cases:
            evidence = {'passages': extra_base + [row]}
            card = self._base_card([
                {'source_id': 'res', 'supports': 'claim'},
                {'source_id': 'res', 'supports': 'sample'},
                {'source_id': 'meth', 'supports': 'method'},
                {'source_id': sid, 'supports': 'limitation'},
            ])
            with self.subTest(rejected=sid):
                prepared, _ = core.prepare_card(card, {'evidence_ids': ['res']}, evidence)
                self.assertEqual(prepared['decision'], 'hold')
                self.assertIn('evidence_role_conflict:limitation:' + sid, prepared['reason'])

    def test_limitation_role_accepts_author_hedges_and_discussion_contrasts(self):
        def decide(row):
            evidence = {'passages': [
                {'evidence_id': 'res', 'source': {'text': 'Thirty-six patients showed an association.'},
                 'classifications': {'A': 'current_result', 'B': 'current_result'}},
                {'evidence_id': 'meth', 'source': {'text': 'DTI was acquired at 3T.'},
                 'classifications': {'A': 'methods', 'B': 'methods'}},
                {'evidence_id': 'lim', **row},
            ]}
            card = self._base_card([
                {'source_id': 'res', 'supports': 'claim'},
                {'source_id': 'res', 'supports': 'sample'},
                {'source_id': 'meth', 'supports': 'method'},
                {'source_id': 'lim', 'supports': 'limitation'},
            ])
            return core.prepare_card(card, {'evidence_ids': ['res']}, evidence)[0]['decision']

        def row(text, labels, flagged=False, discussion=False):
            return {'source': {'text': text}, 'classifications': dict(zip('AB', labels)),
                    'contains_limitation': flagged, 'discussion_location': discussion}

        accepted = {
            'hedge_outside_discussion': row(
                'Thus, it should be recognized that our tests may have missed subtle apraxia of speech.',
                ['author_interpretation', 'author_interpretation']),
            'indirect_measure_outside_discussion': row(
                'Neither tract disconnection nor lesion load are direct measures of white matter integrity.',
                ['author_interpretation', 'methods']),
            'ignored_factor': row(
                'Measures such as lesion load do not take into account surrounding grey matter damage.',
                ['author_interpretation', 'methods']),
            'discussion_contrast': row(
                'Ideally, we should use k-fold cross-validation, but we used leave-one-out cross-validation.',
                ['methods', 'methods'], discussion=True),
            'discussion_missing_information': row(
                'Unfortunately, we did not have information regarding education for all participants.',
                ['methods', 'population_or_timing'], discussion=True),
            'cued_result_in_discussion': row(
                'The analysis did not indicate an influence of aphasia type; however, the study was underpowered.',
                ['current_result', 'current_result'], discussion=True),
            'flagged_own_interpretation_citing_reference': row(
                'Since adaptation changes over time,5 these findings also cannot be extrapolated to acute aphasia.',
                ['author_interpretation', 'prior_study'], flagged=True),
        }
        for name, item in accepted.items():
            with self.subTest(accepted=name):
                self.assertEqual(decide(item), 'draft')

        rejected = {
            'contrast_outside_discussion': row(
                'Patients were scanned at 3T, but controls were scanned at 1.5T.', ['methods', 'methods']),
            'cued_result_outside_discussion': row(
                'The study was underpowered for the interaction.', ['current_result', 'current_result']),
            'plain_method_in_discussion': row(
                'A normal human brain was dissected for comparison.', ['methods', 'methods'], discussion=True),
            'contrast_result_in_discussion': row(
                'Naming improved, but repetition did not.', ['current_result', 'current_result'], discussion=True),
            'unflagged_interpretation_citing_reference': row(
                'These findings cannot be extrapolated to acute aphasia (Smith, 2001).',
                ['author_interpretation', 'prior_study']),
            'pure_prior_with_cue': row(
                'However, the effect size was small and limited.', ['prior_study', 'prior_study'],
                flagged=True, discussion=True),
        }
        for name, item in rejected.items():
            with self.subTest(rejected=name):
                self.assertEqual(decide(item), 'hold')


class CoreRecoveryTests(unittest.TestCase):
    def _saved(self, root, prompt='PROMPT', text='{"decision": "hold"}', truncated=False):
        unit = root / 'prior' / 'R001'
        unit.mkdir(parents=True)
        (unit / 'mapping.json').write_text(text)
        (unit / 'mapping.prompt.txt').write_text(prompt)
        core.write(unit / 'mapping.meta.json', {
            'binding': {'code_sha256': 'old'}, 'seconds': 40,
            'inference': {'truncated_output': truncated}, 'sha256': core.digest(unit / 'mapping.json')})
        return unit

    def test_recovery_reuses_only_intact_identical_prompt_responses(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            unit = self._saved(root)
            new = root / 'new' / 'R001'
            new.mkdir(parents=True)
            binding = {'code_sha256': 'new'}
            core.recovered_mapping(unit, new, 'PROMPT', binding)
            meta = core.read(new / 'mapping.meta.json')
            self.assertEqual((new / 'mapping.json').read_text(), '{"decision": "hold"}')
            self.assertEqual(meta['binding'], binding)
            self.assertEqual(meta['original_binding'], {'code_sha256': 'old'})
            self.assertEqual(meta['recovered_sha256'], core.digest(unit / 'mapping.json'))
            schema = {'type': 'object'}
            # The saved response is read back without any model call.
            self.assertEqual(core.call('PROMPT', schema, 'unused-model', new / 'mapping.json', binding, 100),
                             {'decision': 'hold'})
            with self.assertRaisesRegex(ValueError, 'prompt differs'):
                core.recovered_mapping(unit, root / 'other', 'CHANGED PROMPT', binding)
            (unit / 'mapping.json').write_text('{"decision": "draft"}')
            with self.assertRaisesRegex(ValueError, 'response changed'):
                core.recovered_mapping(unit, root / 'other', 'PROMPT', binding)

    def test_recovery_refuses_truncated_responses(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            unit = self._saved(Path(tmp), truncated=True)
            with self.assertRaisesRegex(ValueError, 'Truncated'):
                core.recovered_mapping(unit, Path(tmp) / 'new', 'PROMPT', {})
