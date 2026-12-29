"""Audit of the 19 plausible wrong choices of D38. Run from the repository root."""
import json,sys,collections
sys.path.insert(0,'research/multi-agent-recovery')
from mafr import tasks as T, engine as E
rows=[]
for l in open('results/mafr/heldout_clean.jsonl'):
    r=json.loads(l)
    if 'recovery' not in r or r['root'] in('members','interviewer'): continue
    x=r['recs'][r['root']]; t,s=r['task'].rsplit('-',1); task=T.make(t,int(s),'heldout'); n=next(n for n in task.nodes if n.id==r['root'])
    # the executable spec for this step, fed ONLY the step's inputs and the rows its own tools returned
    from mafr.world import World
    w=World({}); 
    for rd in x['reads']:
        c=E.READ_COLL[rd['tool']]
        for q in rd['seen']: w.s[c][q['id']]={k:v for k,v in q.items() if k!='id'}
    try: h,_=n.spec(x['inputs'],w.s); local = all(E.norm((x['handoff'] or {}).get(f))==E.norm(h[f]) for f in E.consumed(task,n.id)) is False or 'contract' in r['detect']['det'][r['root']]
    except Exception as e: local=repr(e)
    ex=r['recovery']['1']; det=r['detect']
    fl=[m for m in('det','sem') if (det['det'][r['root']] if m=='det' else det['sem'][r['root']]['ok'] is False)]
    rows.append(dict(task=r['task'],step=r['root'],why=x['local_why'],visible_locally=local,root_flagged_by=fl,oracle_locate_and_say_wrong=ex['oracle_feedback']['ok'],oracle_output=ex['oracle_repair']['ok'],online_fixed=r['online']['1']['det']['ok']))
for q in rows: print(q)
print(len(rows),collections.Counter(str(q['visible_locally']) for q in rows),'root flagged',sum(bool(q['root_flagged_by']) for q in rows),'repaired if located',sum(q['oracle_locate_and_say_wrong'] for q in rows))
json.dump(rows,open('results/cav/audit_d38_wrong_choices.json','w'),indent=1)
