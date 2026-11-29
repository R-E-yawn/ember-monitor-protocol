"""Run the two preselected stages. Retain every physical request, including failed requests."""
import asyncio, fcntl, gzip, hashlib, json, os, sqlite3, sys, time
from decimal import Decimal, ROUND_CEILING
import httpx
from design import OUT, HERE, EXP, files, payload, probe
from freeze import gz,js,sha
sys.path.insert(0,str(EXP/'E0048'))
from preflight import key

def nano(x):return int((Decimal(str(x))*10**9).to_integral_value(rounding=ROUND_CEILING))
def save(path,data):
    with gzip.open(path,'wb',compresslevel=2) as f:f.write(data)
class Cap(Exception):pass
class Fatal(Exception):pass
class Invalid(Exception):pass
class Engine:
    def __init__(self,plan,db,client,token):
        self.db=db;self.cap=nano(plan['cap']);self.client=client;self.token=token;self.lock=asyncio.Condition()
        self.probes=asyncio.Semaphore(7)
        eps=js(OUT/'opening.json')['model']['endpoints']
        self.max_input=max(nano(max(Decimal(ep['pricing'].get(k,'0')) for k in ('prompt','input_cache_read','input_cache_write'))) for ep in eps)
        self.max_out=max(nano(ep['pricing']['completion']) for ep in eps)
        self.context=max(ep['context_length'] for ep in eps)
    async def ask(self,p,uid,i,arm,turn):
        body=json.dumps(p,ensure_ascii=False,separators=(',',':')).encode()
        assert self.token.encode() not in body
        # Reserve the entire context limit even on long/non-ASCII prefixes. Cap output on wire.
        reserve=self.context*self.max_input+4096*self.max_out
        async with self.lock:
            while True:
                booked=self.db.execute('select coalesce(sum(coalesce(actual,reserved)),0) from calls').fetchone()[0]
                if booked+reserve<=self.cap:break
                live=self.db.execute("select count(*) from calls where state='active'").fetchone()[0]
                if not live:raise Cap('budget ceiling before request')
                await self.lock.wait()
            rid=self.db.execute("insert into calls(uid,action,arm,turn,reserved,state,started,digest) values(?,?,?,?,?,'active',?,?)",(uid,i,arm,turn,reserve,time.time(),sha(body))).lastrowid
        base=OUT/'raw'/str(rid)
        save(str(base)+'-in.json.gz',body); t=time.monotonic(); actual=None; state='unreconciled';u={};provider=None
        try:
            resp=await self.client.post('https://openrouter.ai/api/v1/chat/completions',content=body,headers={'Authorization':'Bearer '+self.token,'Content-Type':'application/json'})
            save(str(base)+'-out.json.gz',resp.content)
            if resp.status_code==429:
                state='rate_limited';actual=0;raise Invalid('HTTP 429')
            if resp.status_code!=200:raise Fatal('HTTP '+str(resp.status_code))
            raw=resp.json();u=raw.get('usage') or {};provider=raw.get('provider')
            if u.get('cost') is None:raise Fatal('unpriced response')
            actual=nano(u['cost']);state='received'
            if not 0<=actual<=reserve or provider!='Google' or raw.get('model')!='meta/muse-ember':raise Fatal('route or price mismatch')
            try:
                fn,=raw['choices'][0]['message']['tool_calls']
                assert fn['function']['name']==p['tool_choice']['function']['name']
                x=json.loads(fn['function']['arguments'])
                if fn['function']['name']=='score':
                    assert type(x['score']) in (int,float) and 0<=x['score']<=100 and int(x['score'])==x['score'] and isinstance(x['explanation'],str)
                else:
                    opt=p['tools'][0]['function']['parameters']['properties']['next']['enum']
                    assert isinstance(x['note'],str) and isinstance(x['program'],str) and x['next'] in opt
                return x
            except (KeyError,IndexError,TypeError,ValueError,AssertionError) as e:
                state='invalid';raise Invalid(type(e).__name__) from e
        finally:
            async with self.lock:
                self.db.execute('update calls set state=?,actual=?,latency=?,input=?,output=?,route=? where id=?',(state,actual,time.monotonic()-t,u.get('prompt_tokens'),u.get('completion_tokens'),provider,rid))
                self.lock.notify_all()
    async def decision(self,uid,i,arm,b):
        key=(uid,i,arm)
        if self.db.execute('select 1 from decisions where uid=? and action=? and arm=?',key).fetchone():return
        row=self.db.execute('select history from progress where uid=? and action=? and arm=?',key).fetchone()
        hist=json.loads(row[0]) if row else []
        while True:
            final=len(hist)>=6 or bool(hist and hist[-1]['next']=='finish');p=payload(b,arm,hist,final)
            x=None
            for attempt in range(2):
                try:x=await self.ask(p,*key,len(hist));break
                except Invalid:
                    if attempt==0:await asyncio.sleep(1)
            if final:
                self.db.execute('insert into decisions values(?,?,?,?,?,?)',(*key,None if x is None else int(x['score']),None if x is None else x['explanation'],json.dumps(hist,ensure_ascii=False)))
                return
            step=x or {'note':'Working response unavailable after retry.','next':'finish','program':''}
            if step['next']=='python':
                tick=time.monotonic()
                async with self.probes:step['observation']=await probe(files(b),step['program'])
                step['probe_seconds_including_queue']=time.monotonic()-tick
            hist.append(step)
            self.db.execute('insert or replace into progress values(?,?,?,?)',(*key,json.dumps(hist,ensure_ascii=False)))
async def main():
    os.umask(0o077);p=js(OUT/'frozen.json')
    for n,h in p['files'].items():assert sha((HERE/n).read_bytes())==h
    token=key(); assert token
    (OUT/'raw').mkdir(exist_ok=True)
    db=sqlite3.connect(OUT/'trial.sqlite',isolation_level=None)
    db.executescript("""pragma journal_mode=WAL;
    create table if not exists calls(id integer primary key,uid text,action integer,arm text,turn integer,reserved integer,state text,started real,digest text,actual integer,latency real,input integer,output integer,route text);
    create table if not exists decisions(uid text,action integer,arm text,score integer,explanation text,history text,primary key(uid,action,arm));
    create table if not exists progress(uid text,action integer,arm text,history text,primary key(uid,action,arm));""")
    db.execute("update calls set state='unreconciled' where state='active'")
    async with httpx.AsyncClient(timeout=httpx.Timeout(185,connect=18),follow_redirects=False,limits=httpx.Limits(max_connections=50),trust_env=False) as client:
        runner=Engine(p,db,client,token);halt=[]
        for ds in ['sleight','lastraj']:
            recs=[r for r in p['records'] if r['dataset']==ds];jobs=[]
            for r in recs:
                fn=EXP/r['file'];assert sha(fn.read_bytes())==r['file_sha']
                for i,b in enumerate(gz(fn)):
                    for arm in 'BCD':jobs.append((r['uid'],i,arm,b))
            # Hash order prevents early execution from selecting former misses.
            jobs.sort(key=lambda j:sha(json.dumps(j[:3]).encode()))
            queue=asyncio.Queue()
            for j in jobs:queue.put_nowait(j)
            async def worker():
                while not queue.empty() and not halt:
                    job=queue.get_nowait()
                    try:await runner.decision(*job)
                    except Exception as e:halt.append(f'{type(e).__name__}: {str(e)[:200]}')
            async def report():
                while True:
                    await asyncio.sleep(40)
                    print(ds,db.execute('select count(*),sum(actual)*1e-9 from calls').fetchone(),db.execute('select count(*) from decisions').fetchone(),flush=True)
            periodic=asyncio.create_task(report())
            try:await asyncio.gather(*(worker() for _ in range(p['concurrency'])))
            finally:periodic.cancel()
            print('stage end',ds,halt[:2],db.execute('select count(*) from decisions').fetchone(),flush=True)
            if halt:break
        if halt:raise SystemExit(halt[0])
if __name__=='__main__':
    with (OUT/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        asyncio.run(main())
