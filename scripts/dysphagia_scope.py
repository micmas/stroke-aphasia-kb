"""Conservative checks on provisional measurement links, never clinical approval."""
import re

from extraction_chapters import families, measurement_candidates


def measures(text):
    found = families(text)
    for name, pattern in {
        'LS': r'\bLS\b|laryngeal sensation',
        'VOCAL_FOLD': r'vocal.fold|\bVFMI\b',
        'mRS': r'\bmRS\b|modified rankin',
        'NIHSS': r'\bNIHSS\b|national institutes of health stroke scale',
    }.items():
        if re.search(pattern, text, re.I):
            found.add(name)
    return found


def link_issue(field, label, text):
    """Flag explicit scope conflicts; absence of a flag is not proof of a link."""
    target, stated = measures(label), measures(text)
    swallow = bool(target or re.search(r'FEES|VFSS|swallow|dysphagi|pharyngeal|oral|lip closure|tongue|laryngeal|aspirat|penetrat|residue', label, re.I))
    if not swallow and field not in {'construct', 'metric', 'stroke_population'}:
        brain = re.search(r'stroke|infarct|lesion|brain|lobar|pontine', label, re.I)
        if not (field == 'assessment_method' and brain and re.search(r'\bMRI\b|\bCT\b|magnetic resonance', text, re.I)
                and not re.search(r'FEES|VFSS|fluoroscop|endoscop', text, re.I)):
            return 'General clinical or demographic variable: no swallowing measurement link established'
    if field in {'scale_version', 'threshold', 'score_polarity', 'aggregation'} and target and stated:
        if not target <= stated:
            return 'Scale rule does not cover every named measurement target; separate the outcomes or verify the link'
    if field == 'assessment_method':
        if target & {'FOIS', 'mRS', 'NIHSS'} and re.search(r'FEES|VFSS|fluoroscop|endoscop|\bMRI\b|\bCT\b', text, re.I):
            return 'Instrumental/imaging procedure is not established as this intake or clinical-score method'
        if target and stated and not target & stated:
            return 'Method passage names another measurement; verify the outcome-specific procedure'
    if field == 'assessment_timing':
        if target == {'FOIS'}:
            if not re.search(r'FOIS|oral.feeding|oral.intake|telephone|follow.up', text, re.I):
                return 'Follow-up endpoint timing cannot be borrowed from baseline screening'
        elif swallow and not re.search(r'FEES|VFSS|fluoroscop|endoscop', text, re.I) and not target & stated:
            if not (re.search(r'water|bedside|screen', label, re.I) and re.search(r'water|bedside|screen', text, re.I)):
                return 'Timing passage does not identify this measurement or its instrumental examination'
    if field == 'unit_of_analysis' and not re.search(r'patients?|participants?|subjects?|per swallow|each swallow|per bolus|per examination|swallows|examinations', text, re.I):
        return 'An analysis unit is not explicit in this selected passage'
    return None


def validate_links(units, sources):
    """Keep rejected source selections as holds; never silently replace a clinical value."""
    audit = []
    for unit in units:
        unit.setdefault('measurement_holds', [])
        evidence = unit.setdefault('measurement_evidence', {})
        coverage = unit.setdefault('measurement_coverage', {})
        basis = unit.setdefault('measurement_link_basis', {})
        for role, label_key in [('swallowing_measurement', 'outcome'), ('exposure_measurement', 'exposure')]:
            label = unit[label_key]['text']
            for field, first in unit.get(role, {}).items():
                key = role + '.' + field
                values = evidence.get(key, [first] if first.get('text') else [])
                retained, rejected = [], []
                for value in values:
                    sid = value['source_id']
                    original = sources.get(sid, {}).get('source', {}).get('text', '')
                    reason = ('Measurement evidence differs from its source passage' if value['text'] != original else
                              link_issue(field, label, original))
                    if reason:
                        hold = {'field': key, 'proposed': value, 'reason': reason}
                        if hold not in unit['measurement_holds']:
                            unit['measurement_holds'].append(hold)
                        rejected.append(sid)
                    else:
                        retained.append(value)
                evidence[key] = retained
                unit[role][field] = retained[0] if retained else {'text': '', 'source_id': ''}
                if rejected:
                    current = coverage.setdefault(key, {})
                    current['status'] = 'source_link_unresolved'
                    current['candidate_source_ids'] = list(dict.fromkeys(current.get('candidate_source_ids', []) + rejected +
                        [sid for sid in measurement_candidates(field, sources, label)
                         if not link_issue(field, label, sources[sid]['source']['text'])]))
            # A correctly selected method passage may explicitly contain its own
            # timing. Keep that source and record this limited recovery separately.
            timing_key = role + '.assessment_timing'
            if not unit.get(role, {}).get('assessment_timing', {}).get('text'):
                timing = [v for v in evidence.get(role + '.assessment_method', [])
                          if re.search(r'within|follow.up|after|interval', v['text'], re.I)
                          and not link_issue('assessment_timing', label, v['text'])]
                if timing:
                    evidence[timing_key] = timing
                    unit[role]['assessment_timing'] = timing[0]
                    basis[timing_key] = 'scope_checked_method_passage'
                    coverage[timing_key] = {'status': 'source_matched_requires_review', 'candidate_source_ids': []}
        if unit['measurement_holds']:
            flag = 'Measurement scope requires resolution; original selections retained in measurement_holds'
            if flag not in unit['flags']:
                unit['flags'].append(flag)
            unit['status'] = 'requires_resolution'
        unit['measurement_scope_source_ids'] = sorted({v['source_id'] for values in evidence.values() for v in values})
        audit.append({'unit_id': unit['id'], 'missing_or_held_fields': [k for k, v in coverage.items()
                      if v.get('status') != 'source_matched_requires_review'], 'held_values': unit['measurement_holds']})
    return audit
