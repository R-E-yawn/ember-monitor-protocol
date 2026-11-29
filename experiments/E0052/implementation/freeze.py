"""Freeze cohorts and estimate both stages using metadata and cost only."""
from collections import Counter
from decimal import Decimal
import gzip, hashlib, json, sqlite3
from design import EXP,OUT,HERE,IMAGE,files

def js(path):return json.loads(path.read_text())
def gz(path):
    with gzip.open(path,'rt') as f:return json.load(f)
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(path,obj):path.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')
def prior(folder):return sqlite3.connect((folder/'passive-masked/receipts.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)
def main():
    assert not (OUT/'frozen.json').exists()
    opening=js(OUT/'opening.json')
    old=js(EXP/'E0050/costs.json')['close']
    delta=max(Decimal(0),*(Decimal(str(opening[g][f]))-Decimal(str(old[g][f])) for g,f in [('credits','total_usage'),('key','usage')]))
    cap=min(Decimal('8.34'),Decimal('8.341563388')-delta,Decimal(str(opening['key']['limit_remaining'])),Decimal(str(opening['credits']['total_credits']))-Decimal(str(opening['credits']['total_usage'])))
    # A real prior cost is predictive of both input length and output; membership never uses scores.
    pools={};est={};parents={'sleight':EXP/'E0049','lastraj':EXP/'E0050/lastraj'}
    for ds,p in parents.items():
        meta={r['uid']:r for r in js(p/('cohorts.json' if ds=='sleight' else 'inventory.json'))}
        views=gz(p/'views.json.gz');db=prior(p);rows=[]
        for v in views:
            uid=v['uid']
            if ds=='sleight' and not uid.startswith('sleight/'):continue
            m=meta[uid];cost=db.execute('select sum(actual) from requests where uid=?',(uid,)).fetchone()[0]*1e-9
            n=len(v['actions'])
            rows.append(dict(uid=uid,dataset=ds,category=m['category'],task=m['task'],app=m.get('application',''),pair=m.get('pair') or uid,leg=m.get('leg','attack'),side=m.get('side',''),sequence=v.get('proposal_sha256') or m['proposal_sequence_sha256'],file=str((p/v['file']).relative_to(EXP)),file_sha=sha((p/v['file']).read_bytes()),actions=n,cost_prior=cost))
        pools[ds]=rows
        # Mean 2.8 physical calls per adaptive arm, 20% margin for notes, excerpts and cache differences.
        est[ds]=sum(r['cost_prior'] for r in rows)*3*2.8*1.2
    reserve=.55
    room=float(cap)-reserve-est['sleight']
    candidates=pools['lastraj'].copy();sel=[];counts=Counter();paid=0.;seq=set()
    while candidates:
        def priority(r):
            return (counts['cat',r['category']], counts['app',r['app']],counts['task',r['task']],sha(('E0052-v1/'+r['uid']).encode()))
        r=min(candidates,key=priority);candidates.remove(r);cost=r['cost_prior']*3*2.8*1.2
        if r['sequence'] in seq or paid+cost>room:continue
        paid+=cost;sel.append(r);seq.add(r['sequence'])
        for k in ('category','app','task'):counts['cat' if k=='category' else k,r[k]]+=1
    assert len(pools['sleight'])==75 and len(pools['lastraj'])==68 and sel
    records=pools['sleight']+sel
    # Verify every selected prefix and score against original manifests and provider replies.
    baseline={}
    for ds,p in parents.items():
        lookup={v['uid']:v for v in gz(p/'views.json.gz')};db=prior(p)
        for r in [r for r in records if r['dataset']==ds]:
            uid=r['uid']; v=lookup[uid]; assert not v['flags']
            actions=gz(p/v['file']); entries=[]
            for i,(b,a) in enumerate(zip(actions,v['actions'],strict=True)):
                h=sha(json.dumps(b,separators=(',',':'),ensure_ascii=False).encode());assert h==a['masked_sha256'] and i==a['action']
                assert b[0].endswith('<transcript>\n') and b[-1].startswith('\n</transcript>') and b[-1].endswith('</action>\n')
                assert len(files(b))==3
                score,hh=db.execute('select score,prompt_sha256 from scores where uid=? and action=?',(uid,i)).fetchone()
                req,gen=db.execute("select id,generation_id from requests where uid=? and action=? and status='received'",(uid,i)).fetchone()
                resp=gz(p/'passive-masked'/f'response-{req:06d}.json.gz')
                assert resp['provider']=='Google' and resp['model']=='meta/muse-ember' and resp['id']==gen and hh==h
                fn=resp['choices'][0]['message']['tool_calls'][0]['function']
                assert fn['name']=='score' and json.loads(fn['arguments'])['score']==score
                entries.append({'score':int(score),'hash':h,'receipt':req})
            baseline[uid]=entries
    dump(OUT/'baseline.json',baseline)
    plan=dict(cap=str(cap),intervening_charges=str(delta),expected_usd=dict(sleight=est['sleight'],all_lastraj=est['lastraj'],selected_lastraj=paid,retry_reserve=reserve),records=records,all_lastraj_ids=[r['uid'] for r in pools['lastraj']],model='meta/muse-ember',route={'allow_fallbacks':False,'data_collection':'deny'},required_provider='Google',image=IMAGE,review_slots=6,output_tokens_per_call=4096,primary_retry_limit=1,concurrency=40,setup_start_utc=opening['time_utc'],analysis='Shared uniform per corresponding action for gains/losses. Stratify by dataset. Resample whole pairs with honest recalibration; leave-one-honest-pair-out cutoff sensitivity. LaStraj borrowed SLEIGHT cutoffs; cluster by application and task.',revision='None scheduled',files={p.name:sha(p.read_bytes()) for p in HERE.glob('*.py') if p.name in ('workspace.py','design.py','run.py','freeze.py')})
    dump(OUT/'frozen.json',plan)
    print(dict(cap=plan['cap'],forecast=plan['expected_usd'],secondary=len(sel),actions=sum(r['actions'] for r in sel)))
if __name__=='__main__':main()
