"""Local completion receipts for PDF intake; changed bytes/identity require a new pass."""
import hashlib,json,os
from pathlib import Path

def signature(path):
    s=path.stat()
    return {'size':s.st_size,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'inode':s.st_ino}

def fingerprint(path, context=None):
    return {'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'context':context,'stat':signature(path)}

def load(path):
    try:
        value=json.loads(path.read_text())
        return value.get('files',{}) if value.get('version')==1 else {}
    except (OSError,ValueError):
        return {}

def pending(paths, receipts, contexts, force=False):
    selected=[]
    for p in paths:
        old=receipts.get(p.name)
        if not force and old and old.get('context')==contexts.get(p.name):
            stat=signature(p)
            if old.get('stat')==stat:
                continue  # Do not hydrate/re-read an unchanged cloud-backed PDF.
            if old.get('sha256')==hashlib.sha256(p.read_bytes()).hexdigest():
                receipts[p.name]={**old,'stat':stat}
                continue
        selected.append(p)
    return selected

def save(path, receipts):
    path=Path(path);temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps({'version':1,'files':receipts},sort_keys=True,indent=2)+'\n')
    os.replace(temp,path)
