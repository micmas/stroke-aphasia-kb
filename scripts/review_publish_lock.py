"""Serialize supported review publishers across machines, without locking reviewer saves.

No automatic expiry: an interrupted publisher must be checked before its lock is
released. An expiring lease could let a slow, still-running upload overwrite a new one.
"""
import contextlib,datetime,json,os,uuid,urllib.request
DATABASE_ID='2a696351-21cc-4563-81ae-a64ba3d50702'

def database_query(store,sql,params=()):
    url=f'https://api.cloudflare.com/client/v4/accounts/{os.environ["CLOUDFLARE_ACCOUNT_ID"]}/d1/database/{DATABASE_ID}/query'
    req=urllib.request.Request(url,data=json.dumps({'sql':sql,'params':list(params)}).encode(),headers={'Authorization':'Bearer '+store.auth_token(),'Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(req,timeout=60) as response:body=json.load(response)
    if not body.get('success') or any(not r.get('success') for r in body.get('result',[])):
        raise RuntimeError('Could not lock review publication')
    return body['result'][0].get('results',[])

@contextlib.contextmanager
def publication_lock(store,query=None):
    query=query or (lambda sql,params=():database_query(store,sql,params))
    token=uuid.uuid4().hex
    query('CREATE TABLE IF NOT EXISTS review_publication_lock (name TEXT PRIMARY KEY, token TEXT NOT NULL, acquired_at TEXT NOT NULL)')
    query('INSERT OR IGNORE INTO review_publication_lock (name,token,acquired_at) VALUES (?,?,?)',('review-aids',token,datetime.datetime.now(datetime.timezone.utc).isoformat()))
    rows=query('SELECT token FROM review_publication_lock WHERE name=?',('review-aids',))
    if not rows or rows[0]['token']!=token:
        raise RuntimeError('Another review publisher holds the lock. Reviewer saves still work. If an earlier publisher crashed, confirm it has stopped before clearing review_publication_lock.')
    try:yield
    finally:query('DELETE FROM review_publication_lock WHERE name=? AND token=?',('review-aids',token))
