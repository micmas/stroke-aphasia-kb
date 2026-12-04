"""Conservative triage of candidate results, not scientific verification or approval."""
import re
import copy

VERSION = 'dysphagia-clinical-result-v3'
STATEMENT_FIELDS = ('result_ids', 'population_ids', 'comparison_ids', 'timing_ids', 'qualification_ids')
BLOCKING_CODES = {'secondary_result', 'outcome_separation', 'methodological_endpoint', 'candidate_structure', 'comparison_separation', 'result_attribution', 'statement_scope', 'study_characteristics', 'predictor_list'}


def statement_schema(ids):
    fields = {'text': {'type': 'string', 'maxLength': 2000}}
    fields.update({key: {'type': 'array', 'maxItems': 8, 'uniqueItems': True,
                         'items': {'type': 'string', 'enum': sorted(ids)}} for key in STATEMENT_FIELDS})
    fields['missing_details'] = {'type': 'array', 'uniqueItems': True, 'items': {
        'enum': ['population', 'comparison', 'timing', 'magnitude', 'uncertainty', 'measurement_definition']}}
    return {'type': 'object', 'additionalProperties': False, 'required': list(fields), 'properties': fields}


STATEMENT_PROMPT = """
For each Dysphagia candidate supply clinical_statement: a provisional, readable
result sentence and its result_ids, population_ids, comparison_ids, timing_ids,
qualification_ids and missing_details. This is never an approval. Use ONLY the
supplied sources, not the relationship labels as truth. State who was studied,
the tested treatment/exposure, ONE measured outcome, what changed or did not,
the actual comparison and assessment timing where located. Preserve effect size
and uncertainty when reported in securely readable prose. State missing details
explicitly; never invent them. No arrows, endpoint lists or treatment advice.
Select exact source IDs supporting each part; result_ids must intersect evidence_ids.
Keep trial dose/duration separate from outcome assessment timing. Active/real rTMS
means actual stimulation, not proof of efficacy. Distinguish pre/post change in an
uncontrolled series from a comparison against sham; a reduction is not automatically
clinically meaningful. Do not transfer a sham comparator from a different table row.
Separate timing, airway invasion, residue, oral intake and patient-reported outcomes;
only an explicitly analysed composite total remains one outcome. Different bolus
conditions, groups, adjustments and assessment times require distinct results where
separately analysed. Do not infer PAS or any scale version from 'AP scores'.
Sample counts, demographics, eligibility criteria and protocol descriptions are context, not standalone clinical findings. Do not emit empty endpoint placeholders. Split independently analysed comparisons as well as outcomes; one endpoint tested against several separate predictors is several results, not a combined finding. Expand opaque scale abbreviations only when the source defines them; otherwise mark measurement_definition as missing.
For observational studies, write an association, never a causal or treatment effect.
Do not call candidate-screening P<0.1 an independently significant adjusted effect.
A diagnostic AUC on the development sample is apparent discrimination, not validated
prediction of future recovery. State whether the outcome is current dysphagia status
or subsequent change. A combination model is ONE joint model result; never assign
its AUC or odds ratio to each constituent predictor. A list of independently tested
risk factors is NOT a joint model finding: extract each adjusted coefficient separately.
If the abstract, text, table, figure, denominator, confidence interval or P value
conflict, preserve the conflict explicitly and withhold the disputed interpretation.
Review syntheses may be extracted as current_study with relation descriptive or
intervention_contrast as appropriate, but clinical_statement MUST identify the pooled
review result, outcome, comparison, estimate, uncertainty and heterogeneity if supplied.
Do not create units from cited-study rows in a review or a primary paper's background.
Account for them as prior_study and retain their sources. A review's own synthesis
is distinct from its cited studies and must be explicitly identified as synthesis.
If table geometry, attribution or mixed outcomes prevents a faithful statement,
leave text empty and retain the unresolved source disposition. Do not smooth over
uncertainty by writing a plausible sentence.
"""


def statement_sources(unit):
    statement = unit.get('clinical_statement') or {}
    return list(dict.fromkeys(sid for key in STATEMENT_FIELDS for sid in statement.get(key, [])))


def valid_statement(unit, sources):
    """Only verifies reference structure. A human must verify scientific meaning."""
    statement = unit.get('clinical_statement') or {}
    text = statement.get('text', '')
    ids = statement_sources(unit)
    return bool(isinstance(text, str) and len(text.split()) >= 6 and not re.search(r'→|->', text)
                and set(statement.get('result_ids', [])) & set(unit.get('evidence_ids', []))
                and ids and all(sid in sources for sid in ids))


def issues(unit, sources):
    found = []
    def add(code, note):
        found.append({'id': code, 'note': note})
    if not valid_statement(unit, sources):
        add('clinical_statement', 'Write a source-supported result sentence: population, one measured outcome, direction or null result, actual comparison and timing. State material missing details explicitly. A pair of labels is not a finding.')
    if unit.get('statement_scope_status') in {'needs_split','not_current_result','unresolved'}:
        add('statement_scope','The draft writer could not establish one current-study result: '+unit['statement_scope_status']+'. '+' '.join(unit.get('statement_source_concerns',[])))
    statement_details = unit.get('clinical_statement') or {}
    from clinical_statistics import statistical_conflicts
    for note in statistical_conflicts(statement_details.get('text','')):
        add('statistical_conflict',note)
    if valid_statement(unit, sources):
        missing = statement_details.get('missing_details', [])
        for detail, field in [('population', 'population_ids'), ('timing', 'timing_ids')]:
            if not statement_details.get(field) and detail not in missing:
                add('statement_context', f'No {detail} source was selected and the statement does not declare it missing. Locate its source or explicitly retain it as unresolved.')
    if unit.get('origin') == 'prior_study':
        add('secondary_result', 'This is a result attributed to a cited study. Keep it as a secondary-source lead; check and extract the original study before approving it as primary evidence. Do not count the review and its cited trial as independent evidence.')
    elif unit.get('origin') != 'current_study':
        add('unclear_result_origin', 'Establish whether this is the current study result, a review synthesis, or a cited-study result.')
    evidence = [sources.get(sid, {}) for sid in unit.get('evidence_ids', [])]
    nonresults = {'methods', 'population_or_timing', 'author_interpretation', 'prior_study', 'other'}
    if (evidence and all(row.get('classifications') for row in evidence)
            and all(set(row['classifications'].values()) <= nonresults for row in evidence)):
        add('result_attribution', 'Both extractors classified the supporting passages as context, interpretation or cited evidence rather than a current result. Reconcile this source-attribution disagreement before treating the candidate as a clinical finding. The passage is preserved; these classifications may themselves need correction.')
    outcome = unit.get('outcome', {}).get('text', '').lower()
    statement = (unit.get('clinical_statement') or {}).get('text', '').lower()
    exposure = unit.get('exposure', {}).get('text', '').lower()
    if unit.get('relation')=='incremental_added_set' and statement and not re.search(r'differ|compar|versus|\bvs\b|than|adding|added|increment',statement):
        add('statement_scope','This proposal is a comparison or incremental analysis, but the rewritten sentence only describes a standalone result. Preserve the actual comparison, including its null result, instead of substituting a model performance estimate.')
    if re.search(r'(?:several|multiple|various|following|key|independent) (?:independent )?risk factors|risk factors (?:included|include|were)', statement) and unit.get('relation') != 'prediction_performance':
        add('predictor_list', 'This sentence bundles separate predictors. Extract each tested coefficient as its own result with its estimate, uncertainty and adjustment, or retain the explicitly tested joint model as one model result.')
    if not outcome.strip() or outcome == 'outcome requires source review':
        add('candidate_structure', 'This candidate has no identified clinical endpoint. Sample counts and study descriptions belong in study context, not as standalone clinical findings.')
    if len(re.findall(r'\b(?:versus|vs)\b', exposure)) > 1:
        add('comparison_separation', 'This candidate combines separately described comparisons. Split the comparisons and link each result to its own groups, estimate and uncertainty before approval.')
    if re.search(r'^(?:(?:mean|median|average)\s+)?age(?:\s|$)|sex distribution|percentage of males|proportion of males', outcome):
        add('study_characteristics', 'This endpoint describes sample characteristics. Retain it as study context; an age or sex predictor of a swallowing outcome is a different clinical result.')
    families = [r'reaction time|transit time|kinematic|hyoid',
                r'\bpas\b|\bap scores?\b|penetration|aspiration',
                r'residue|clearance', r'\bfois\b|oral intake|tube depend',
                r'self.rat|quality of life|\beat.?10\b']
    scores = [r'\bpas\b', r'\bpr\b', r'\bmss\b|murray secretion', r'\bwst\b', r'\bvfss\s+scores?\b']
    components = [r'lip closure', r'tongue control', r'oral residue', r'initiation of (?:the )?pharyngeal swallow',
                  r'laryngeal elevation', r'tongue base retraction', r'oral (?:phase|transit) time', r'pharyngeal (?:phase|transit) time']
    if (sum(bool(re.search(pattern, outcome)) for pattern in families) > 1
            or sum(bool(re.search(pattern, outcome)) for pattern in scores) > 1
            or sum(bool(re.search(pattern, outcome)) for pattern in components) > 1
            or re.search(r'\b(?:vfss\s*(?:and|/|,)\s*wst|wst\s*(?:and|/|,)\s*vfss)\b', outcome)
            or ('swallowing function' in outcome and 'feeding and daily function' in outcome)):
        add('outcome_separation', 'Several swallowing outcome domains appear in this label. Split separately analysed results, or verify that the paper explicitly analysed a named composite. Shared wording or examination does not make them one endpoint.')
    if (sum(bool(re.search(pattern, statement)) and not re.search(pattern, exposure) for pattern in scores) > 1
            or len(re.findall(r'\b(?:versus|vs)\b', statement)) > 1
            or (re.search(r'\b(?:whereas|while|as well as)\b', statement)
                and len(re.findall(r'\b(?:compared to|compared with|between)\b', statement)) > 1)):
        add('statement_scope', 'The result sentence appears to combine separately analysed outcomes or comparisons. Correct it to the single source-supported result represented by this candidate, preserving other results separately.')
    if re.search(r'random sequence generation|allocation concealment|selective reporting|blinding of outcome assessment', outcome):
        add('methodological_endpoint', 'This describes study methods or risk of bias. Check whether it belongs in evidence-quality context rather than as an independent clinical finding.')
    if unit.get('table_ids') or unit.get('linked_tables'):
        add('table_result_scope', 'Verify the exact table row, study, arm, comparator and bolus condition visually. A page-level table passage may contain multiple studies; its other rows cannot supply this result’s context.')
    if unit.get('relation') == 'intervention_contrast':
        add('treatment_comparison', 'Identify the actual comparison for this result. An uncontrolled before/after series is change over time, not a sham-controlled treatment effect. Preserve dose, co-treatment, timing and uncertainty when reported.')
    return found


def screen_candidates(data, sources=None):
    """Retain cited-study guesses in audit, never as current-study candidates.

    A shared passage can support both a retained and a withheld unit. Its accounting
    remains represented in that case; it is never silently excluded from coverage.
    """
    result = copy.deepcopy(data)
    held, retained = [], []
    for u in result['units']:
        holds = [x for x in issues(u, sources or {}) if x['id'] in BLOCKING_CODES]
        if holds:
            u['quality_holds'] = holds
            held.append(u)
        else:
            retained.append(u)
    result['units'] = retained
    represented = {sid for u in result['units'] for key in ('evidence_ids', 'qualifier_ids') for sid in u.get(key, [])}
    for u in held:
        for sid in u.get('evidence_ids', []):
            if sid not in represented and sid in result['accounting']:
                result['accounting'][sid] = 'prior_study' if u.get('origin') == 'prior_study' else 'unresolved'
    return result, held


def audit_batch(batch):
    """Review candidate structure and source links without changing saved decisions."""
    import hashlib
    import json
    from collections import Counter
    records = []
    for path in sorted((batch/'review').glob('*/proposals.json')):
        directory = path.parent
        evidence = json.loads((directory/'evidence.json').read_text())
        sources = {p['evidence_id']: p['source'] for p in evidence['passages']}
        source_records = {p['evidence_id']: p for p in evidence['passages']}
        state = json.loads((directory/'status.json').read_text())
        changed = [name for name in ('proposals.json', 'evidence.json')
                   if state.get('output_hashes', {}).get(name) != hashlib.sha256((directory/name).read_bytes()).hexdigest()]
        for unit in json.loads(path.read_text())['units']:
            records.append({'paper': directory.name, 'unit': unit['id'],
                'candidate': f"{unit.get('exposure', {}).get('text', '')} → {unit.get('outcome', {}).get('text', '')}",
                'origin': unit.get('origin'), 'relation': unit.get('relation'),
                'source_pages': sorted({sources[sid]['page'] for sid in unit.get('evidence_ids', []) if sid in sources}),
                'issues': issues(unit, source_records), 'changed_review_outputs': changed,
                'original_status': unit.get('status'), 'approved': False})
    counts = Counter(issue['id'] for r in records for issue in r['issues'])
    return {'version': VERSION, 'scope': 'Structural and source-link audit of saved proposals; not a full clinical source review or approval.',
            'batch': str(batch), 'papers': len({r['paper'] for r in records}), 'candidates': len(records),
            'issue_counts': dict(counts), 'records': records, 'approved': False}


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    report = audit_batch(args.batch)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'records'}, indent=2))
