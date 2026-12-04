import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import intake_cache as C

def test_only_new_changed_unfinished_or_changed_identity_reenter_intake(tmp_path):
    old=tmp_path/'old.pdf';new=tmp_path/'new.pdf';failed=tmp_path/'failed.pdf'
    for p in [old,new,failed]:p.write_bytes(b'PDF content')
    contexts={p.name:{'candidate':'C1'} for p in [old,new,failed]}
    receipts={old.name:C.fingerprint(old,contexts[old.name])}
    assert C.pending([old,new,failed],receipts,contexts)==[new,failed]
    old.write_bytes(b'Replaced PDF')
    assert old in C.pending([old],receipts,contexts)
    old.write_bytes(b'PDF content');contexts[old.name]={'candidate':'C2'}
    assert C.pending([old],receipts,contexts)==[old]
    assert C.pending([old],receipts,{old.name:{'candidate':'C1'}},force=True)==[old]

def test_completion_receipts_roundtrip_and_corrupt_receipts_do_not_skip(tmp_path):
    path=tmp_path/'.intake-state.json';records={'paper.pdf':{'sha256':'a','context':None}}
    C.save(path,records);assert C.load(path)==records
    path.write_text('incomplete');assert C.load(path)=={}

def test_unchanged_completed_file_is_not_reopened(monkeypatch,tmp_path):
    pdf=tmp_path/'done.pdf';pdf.write_bytes(b'complete')
    receipts={pdf.name:C.fingerprint(pdf,None)}
    monkeypatch.setattr(Path,'read_bytes',lambda self:(_ for _ in ()).throw(AssertionError('unchanged PDF reopened')))
    assert C.pending([pdf],receipts,{})==[]

def test_ocr_selection_does_not_probe_completed_files(monkeypatch,tmp_path):
    import batch_ocr as B
    for name in ['old.pdf','new.pdf']:(tmp_path/name).write_bytes(b'placeholder')
    seen=[]
    monkeypatch.setattr(B,'is_candidate',lambda p,threshold:(seen.append(p.name) or (False,1000)))
    B.main(['--papers-dir',str(tmp_path),'--all','--files','new.pdf'])
    assert seen==['new.pdf']

def test_completed_batch_skips_all_pdf_processors(monkeypatch,tmp_path):
    import intake_papers as I
    import screening as S
    papers=tmp_path/'papers';papers.mkdir();pdf=papers/'Old2020.pdf';pdf.write_bytes(b'original')
    monkeypatch.setattr(I,'ROOT',tmp_path)
    monkeypatch.setattr(S,'load_candidates',lambda:[])
    monkeypatch.setattr(I.match_papers,'read_citations',lambda p:{'@Old2020':{'doi':'10.1/old'}})
    ctx={'candidate':None,'citation':{'doi':'10.1/old'},'ocr':False,'register':False}
    C.save(papers/'.intake-state.json',{pdf.name:C.fingerprint(pdf,ctx)})
    def forbidden(*a,**k):raise AssertionError('Completed PDF reprocessed')
    monkeypatch.setattr(I.strip_cover_pages,'_cli',forbidden)
    monkeypatch.setattr(I.batch_ocr,'main',forbidden)
    monkeypatch.setattr(I,'screening_pdfs',forbidden)
    monkeypatch.setattr(I.match_papers,'_cli',forbidden)
    monkeypatch.setattr(I.kb_status,'collect',lambda p:{'papers':{}})
    assert I._cli(['--papers-dir',str(papers),'--execute','--no-sync','--no-ocr','--no-register'])==0
