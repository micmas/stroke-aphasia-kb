"""Conservative routing and canonical region anchors. Never reclassifies science."""
import re
from pathlib import Path
import yaml
from aphasia_kb import parse_markdown


def route_conflicts(card, patient_measurement=None):
    anatomical = card.get('kind') in {'network', 'tract', 'atlas', 'classical'}
    regions = anatomical or card.get('bucket') == 'regions'
    reasons = []
    if regions:
        if card.get('method') == 'behavioral_only':
            reasons.append('route_conflict:behavioral_region')
        if card.get('target_kind') not in {'impairment', 'prognosis'}:
            reasons.append('route_conflict:region_target')
        identifier = card.get('entity_id', '')
        if re.search(r'^(?:(?:total_|overall_)?lesion_(?:volume|size)|total_lesion|age|sex|gender|time_(?:since|post)(?:_(?:stroke|onset))?|education|handedness|stroke_severity|initial_aphasia)(?:_|$)', identifier):
            reasons.append('route_conflict:global_predictor')
        if patient_measurement == 'non_imaging':
            reasons.append('route_conflict:non_imaging_region')
    if card.get('method') == 'behavioral_only':
        if card.get('predictor_type') == 'imaging_metric' or patient_measurement not in {None, 'non_imaging'}:
            reasons.append('route_conflict:behavioral_imaging_analysis')
        if re.search(
            r'\b(MRI|fMRI|DTI|DWI|FLAIR|CT|PET|SPECT|EEG|MEG|ASL|T1[- ]?weighted|T2[- ]?weighted|'
            r'Fazekas|leukoaraiosis|white[- ]matter hyperintensit\w*|WMH|'
            r'lesion overlap|lesion load|lesion volume|lesion size|'
            r'disconnection|tractography|fractional anisotropy|cortical thickness|brain atrophy|voxel|neuroimaging)\b',
            card.get('definition', ''),
            re.I,
        ):
            reasons.append('route_conflict:behavioral_imaging_definition')
    return reasons


def region_catalog(root):
    result = {}
    for path in sorted((Path(root) / 'regions').glob('*.md')):
        fm, _ = parse_markdown(path)
        result[fm['id']] = {'id': fm['id'], 'name': fm.get('name', ''), 'aliases': fm.get('aliases') or [], 'canonical_file': True}
    mapping = Path(root) / 'atlas_mapping/kb_regions.yaml'
    if mapping.exists():
        data = yaml.safe_load(mapping.read_text()) or {}
        for key in (data.get('regions') or {}):
            result.setdefault(key, {'id': key, 'name': key.replace('_', ' '), 'aliases': [], 'canonical_file': False})
    return result


def anchor_region(card, catalog):
    """Exact unique matches only. Outcome suffixes and collisions need a person."""
    if card.get('bucket') != 'regions':
        return []
    norm = lambda s: re.sub(r'[^a-z0-9]+', '_', str(s).lower()).strip('_')
    matches = set()
    for key, row in catalog.items():
        labels = {norm(key), norm(row.get('name', ''))} | {norm(a) for a in row.get('aliases', [])}
        labels.discard('')
        if norm(card.get('entity_id')) in labels or norm(card.get('name', '')) in labels:
            matches.add(key)
    identifier = card.get('entity_id', '')
    if identifier not in catalog and any(identifier.startswith(key + '_') for key in catalog):
        return ['outcome_specific_region_slug']
    if len(matches) > 1:
        return ['region_anchor_ambiguous']
    if matches:
        key = next(iter(matches))
        card['entity_id'] = key
        card['region_anchor'] = key
    elif card.get('region_anchor') in catalog:
        # A semantic guess must not silently attach to a canonical entity.
        return ['region_anchor_model_selected:' + card['region_anchor']]
    elif card.get('region_anchor') == 'new':
        card.setdefault('_routing_flags', []).append('proposed_region:' + identifier)
    else:
        return ['region_anchor_unresolved']
    return []
