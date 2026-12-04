import io,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_open_access as C

def test_transient_timeout_retries_identical_object_request(monkeypatch):
    monkeypatch.setenv('CLOUDFLARE_ACCOUNT_ID','account')
    store=C.R2('bucket');monkeypatch.setattr(store,'auth_token',lambda:'test')
    seen=[]
    def request(req,timeout):
        seen.append(req.full_url)
        if len(seen)==1:raise TimeoutError('temporary')
        return io.BytesIO(b'confirmed bytes')
    monkeypatch.setattr(C.H,'urlopen',request);monkeypatch.setattr(C.time,'sleep',lambda n:None)
    assert store.call('GET','object')==b'confirmed bytes'
    assert len(seen)==2 and seen[0]==seen[1]
