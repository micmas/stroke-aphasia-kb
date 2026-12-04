"""Expose saved extraction tables to draft writing without re-extracting them."""
import hashlib
import re
from pathlib import Path

def table_context(tables,pages):
    selected=[]
    for table in tables.values():
        page=table.get('pdf_page') or table.get('A',{}).get('source',{}).get('pdf_page')
        if page not in pages:continue
        item=dict(table_id=table['table_id'],pdf_page=page,issues=table.get('issues',[]),error=table.get('error'),approved=False)
        if table.get('facts'):
            item['cells']=[dict(id=f['fact_id'],status=f['status'],
                A={k:f.get('source_A',{}).get(k) for k in ('row_path','column_path','raw')} if f.get('source_A') else None,
                B={k:f.get('source_B',{}).get(k) for k in ('row_path','column_path','raw')} if f.get('source_B') else None) for f in table['facts']]
            item['notes_A']=table.get('notes_A',[]);item['notes_B']=table.get('notes_B',[])
        else:
            for arm in ['A','B']:
                if table.get(arm):item[arm]=table[arm].get('matrix')
        selected.append(item)
    return selected

def draft_page_images(pdf,pages):
    import pymupdf
    images=[];provenance=[]
    with pymupdf.open(pdf) as doc:
        for number in sorted(set(pages)):
            if not 1<=number<=len(doc):raise ValueError('Draft references an invalid PDF page')
            data=doc[number-1].get_pixmap(matrix=pymupdf.Matrix(1.6,1.6)).tobytes('png')
            images.append(data);provenance.append(dict(pdf_page=number,sha256=hashlib.sha256(data).hexdigest()))
    return images,provenance
