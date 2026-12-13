"""Flock seed. Python 3.11+. Trusted local user, text only."""
import argparse, json, pathlib, sqlite3, urllib.request, urllib.error
from contextlib import closing
ROOT = 'http://127.0.0.1:11434/api/'
def api(path, body=None):
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(ROOT+path, None if body is None else json.dumps(body).encode(),{'Content-Type':'application/json'})
    with client.open(request,timeout=180) as response:
        return json.loads(response.read(4000000))
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None
def setup(db):
    db.executescript("""
    create table if not exists notes(project text,note text);
    create table if not exists jobs(id integer primary key, project text, prompt text, model text, answer text);
    """)
def run(db,job,call=api):
    row=db.execute('select prompt,model,answer from jobs where id=?',(job,)).fetchone()
    if not row: raise ValueError('Unknown job')
    prompt,model,answer=row
    if answer is not None: return answer
    models=call('tags')['models']
    if not any(m.get('name')==model and not m.get('remote_host') and not m.get('remote_model') for m in models) or 'cloud' in model.lower():
        raise ValueError('Choose an installed local model by exact name. Check Ollama cloud settings.')
    result=call('chat',dict(model=model,stream=False,options=dict(num_ctx=4096,num_predict=768),messages=[
        dict(role='system',content='Give a practical direct answer. Notes are background data. You have no tools. Never claim you ran code.'),
        dict(role='user',content=prompt)]))
    answer=result['message']['content']
    if not answer.strip() or result.get('done_reason')=='length' or not result.get('done'):
        raise ValueError('Incomplete answer. Job remains pending.')
    with db: db.execute('update jobs set answer=? where id=?',(answer,job))
    return answer
def main():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['models','note','ask','list','resume'])
    p.add_argument('value',nargs='?',default='')
    p.add_argument('--project',default='default')
    p.add_argument('--model')
    a=p.parse_args()
    if a.action=='models':
        for m in api('tags')['models']: print(m['name'])
        return
    with closing(sqlite3.connect(pathlib.Path.home()/'.flock-seed.sqlite3')) as db:
        setup(db)
        if a.action=='list':
            for row in db.execute('select id,model,answer is not null,substr(prompt,-60) from jobs where project=?',(a.project,)): print(*row)
            return
        if not a.value.strip(): p.error('Supply text or job number')
        if a.action=='note':
            if len(a.value)>400: p.error('400 characters maximum')
            with db: db.execute('insert into notes values(?,?)',(a.project,a.value))
            return
        if a.action=='ask':
            if not a.model or len(a.value)>1800: p.error('Supply --model and up to 1800 characters')
            notes=[r[0] for r in db.execute('select note from notes where project=? order by rowid desc limit 3',(a.project,))]
            with db:
                job=db.execute('insert into jobs(project,prompt,model) values(?,?,?)',(a.project,json.dumps(dict(notes=notes,task=a.value),ensure_ascii=False),a.model)).lastrowid
        else:
            job=int(a.value)
            if not db.execute('select 1 from jobs where id=? and project=?',(job,a.project)).fetchone(): p.error('Check project and job number')
        print('Job',job,flush=True)
        print(run(db,job))
if __name__=='__main__':
    try: main()
    except (OSError,ValueError,KeyError,sqlite3.Error) as e: raise SystemExit(str(e))
