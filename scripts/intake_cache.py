"""Local completion receipts for PDF intake; changed bytes/identity require a new pass."""
import hashlib,json,os
from pathlib import Path

def fingerprint(path, context=None):
    return {'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'context':context}

def load(path):
    try:
        value=json.loads(path.read_text())
        return value.get('files',{}) if value.get('version')==1 else {}
    except (OSError,ValueError):
        return {}

def pending(paths, receipts, contexts, force=False):
    return [p for p in paths if force or receipts.get(p.name)!=fingerprint(p,contexts.get(p.name))]

def save(path, receipts):
    path=Path(path);temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps({'version':1,'files':receipts},sort_keys=True,indent=2)+'\n')
    os.replace(temp,path)
