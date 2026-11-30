"""Chapter interpretation rules and source-bound swallowing measurement records."""
from pathlib import Path
import hashlib
import re

ROOT=Path(__file__).resolve().parents[1]
CHAPTERS={'aphasia','dysphagia'}
FIELDS=('assessment_method','construct','scale_version','metric','threshold','score_polarity',
        'unit_of_analysis','aggregation','denominator','bolus_volume','bolus_consistency',
        'iddsi_level','delivery','trial_count','posture_maneuver','cueing','acquisition',
        'rater_blinding','reliability','assessment_timing','stroke_population','index_reference_test')

def rules(chapter='aphasia'):
    if chapter not in CHAPTERS: raise ValueError('Unknown extraction chapter')
    if chapter=='aphasia': return ''
    return (ROOT/'docs/extraction/dysphagia.md').read_text().split('## References')[0]

def identity(chapter):
    return {'chapter':chapter,'chapter_profile':'dysphagia-v1' if chapter=='dysphagia' else 'aphasia-existing',
            'rules_sha256':hashlib.sha256(rules(chapter).encode()).hexdigest()}

def apply_rules(prompt, chapter='aphasia'):
    guidance = rules(chapter)
    if not guidance:
        return prompt
    prompt = prompt.replace('clinical neuroimaging literature knowledge base', 'post-stroke dysphagia literature knowledge base')
    prompt = prompt.replace('neuroimaging clinical KB', 'post-stroke dysphagia KB')
    return prompt + '\n' + guidance

def measurement_schema(ids):
    label={'type':'object','additionalProperties':False,'required':['text','source_id'],
           'properties':{'text':{'type':'string','maxLength':600},'source_id':{'type':'string','enum':['']+sorted(ids)}}}
    return {'type':'object','additionalProperties':False,'required':list(FIELDS),
            '$defs':{'swallowing_source_label':label},
            'properties':{field:{'$ref':'#/$defs/swallowing_source_label'} for field in FIELDS}}

def measurement_issues(measurement, sources):
    issues=[]
    if not isinstance(measurement,dict) or set(measurement)!=set(FIELDS):return ['Dysphagia measurement fields missing or changed']
    for field,value in measurement.items():
        if not isinstance(value,dict) or set(value)!={'text','source_id'}:
            issues.append(field+': invalid source label');continue
        text,sid=value['text'],value['source_id']
        if text=='' and sid=='':continue  # Not located, never an inferred absence.
        if not isinstance(text,str) or not text.strip() or not isinstance(sid,str) or sid not in sources or text not in sources[sid]['source']['text']:
            issues.append(field+': not literal text in the declared source')
    return issues

CUES={'instrumental_assessment':r'\bFEES(?:ST)?\b|\bVFSS\b|endoscopic.{0,40}swallow|video[ -]?fluoro',
      'swallowing_safety':r'aspirat|penetrat|\bPAS\b|airway invasion',
      'swallowing_efficiency':r'residue|clearance|vallecul|pyriform',
      'swallowing_protocol':r'bolus|viscos|\bIDDSI\b|frame rate|pulse rate|white.?out',
      'oral_intake':r'\bFOIS\b|oral intake|tube depend|tube feed',
      'swallowing_measure':r'\bFEDSS\b|\bDIGEST\b|\bMBSImP\b|\bDOSS\b|\bVDS\b|\bFDS\b'}

def annotate(rows):
    for row in rows:
        text=row['source']['text']
        tags=[name for name,pattern in CUES.items() if re.search(pattern,text,re.I)]
        row['search_tags']=list(dict.fromkeys(row.get('search_tags',[])+tags))
    return rows
