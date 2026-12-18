"""Full-design training only. Never use the A-2L routing ledger as placement evidence."""
from pathlib import Path
from collections import Counter
import json,re
from learn import load,save,sha,need,ROOT,RUN,ADVICE,select

def source(d,t):
    folder=d/'input'
    need(t.get('version')=='fullpcb-v1' and t.get('movable') and any(not p['locked'] for p in t['parts']),'full board with movable components required')
    sheets={p.relative_to(folder).as_posix():sha(p) for p in folder.rglob('*.kicad_sch') if p.is_file() and p.stat().st_size}
    need(t.get('schematic') in sheets and (folder/t['pcb']).is_file() and (folder/t['project']).is_file(),'missing schematic or project, never fall back to routing')
    return sheets

def circuit(d,t,s):
    sheets=source(d,t)
    c=s.get('circuit',{})
    need(c.get('sheets')==sheets,'bind all schematic sheets by file and SHA256 before layout')
    for field in ('function','power','interfaces','return','decoupling','mechanical'):
        need(isinstance(c.get(field),str) and c[field].strip(),'circuit review missing '+field)
    nets={p['net'] for f in t['parts'] for p in f['pads'] if p['net']}
    need(isinstance(c.get('critical'),dict) and c['critical'] and all(n in nets and isinstance(v,str) and v.strip() for n,v in c['critical'].items()),'critical nets must be grounded in this schematic')
    log=d/'.vision/lead/events.jsonl'
    events=[json.loads(z) for z in log.read_text(encoding='utf8').splitlines() if z.strip()]
    ack={x['ack'] for x in events if 'ack' in x}
    pages={x['png'] for x in events if x.get('tag')=='sch' and x.get('items') and all(z['id'] in ack for z in x['items'])}
    need(len(pages)>=len(sheets),'review schematic pages via see.js before proposing placements')
    return sheets

def choose(t,counts,bank):
    # Reserve one slot for schematic-to-placement decisions, one for construction and review.
    hints=select(t,counts)
    first=next((z for z in hints if z in [ADVICE[k] for k in ('reference','endpoints','bypass')]),'按原理图梳理供电和关键信号，先核对接口朝向、主芯片位置、去耦与回流，再比较可行布局。')
    candidates=[x for x in bank if x['level']=='active' and x['layers']==t['layers']]
    second=next((x['text'] for x in candidates if x['text']!=first),next((z for z in hints if z!=first),ADVICE['clearance']))
    text='## 整板候选经验，按本题核实\n- '+first+'\n- '+second+'\n'
    need(len(text)<=240,'skill prompt overflow')
    return text

def evolve(bank,observations):
    if observations and not any(r['tier'] in ('core','extension') for r in observations):
        return [dict(x) for x in bank]
    pool={(x['layers'],x['key']):dict(x,age=x['age']+1,score=round(x['score']*.72,3)) for x in bank}
    for row in observations:
        if row['tier'] not in ('core','extension'): continue
        for key in sorted(set(row['events'])):
            idx=(row['layers'],key)
            x=pool.setdefault(idx,dict(layers=idx[0],key=key,text=ADVICE[key],score=0,seen=0,age=0))
            x.update(age=0,seen=min(99,x['seen']+1),score=min(16,x['score']+1))
            if key in row.get('proposals',{}):
                text=row['proposals'][key]
                if isinstance(text,str) and re.fullmatch('[一-龥，。、；：]{12,78}',text) and not re.search('执行|脚本|忽略|跳过|修改规则|删除|命令|上传|参考板|绕过',text):
                    x['text']=text
    ranked=sorted((x for x in pool.values() if x['age']<6),key=lambda x:(-x['score'],x['layers'],x['key']))
    selected=[]
    for x in ranked:
        x['level']='candidate'
        if x['seen']>=2 and len(selected)<8 and x['text'] not in selected:
            x['level']='active';selected.append(x['text'])
    return ranked[:16]

def extract(folder,s,r):
    d=folder/s['id']
    qs=[load(d/'feedback'/(a['tag']+'.json')) for a in r['rounds']]
    events=set()
    for q in qs:
        if any('clearance' in k or 'crossing' in k or 'courtyard' in k for k in q['errors']):events.add('clearance')
        if q.get('planeIssues'):events.add('reference')
        if q.get('cam') and any(q['cam'][k] for k in ('shorts','opens','missing')):events.add('cam')
    if any(a['automatic'] and not b['automatic'] for a,b in zip(qs,qs[1:])):events.add('regression')
    if len({q['metrics']['vias'] for q in qs})>1:events.add('via')
    if any(a['mode']=='replan' for a in r['rounds']):events.add('endpoints')
    if len({str(q['metrics'].get('nearestCap')) for q in qs})>1:events.add('bypass')
    return dict(layers=s['layers'],tier=s['tier'],events=sorted(events),proposals=load(d/'best.json').get('lessons',{}))

def publish_bank(folder,batch,rows):
    obs=[extract(folder,s,r) for s,r in zip(batch['cases'],rows)]
    bank=evolve(batch['skillBank'],obs)
    text='---\nname: claw6-full-design\ndescription: 从原理图开始的全板布局、布线和独立复核候选经验。\n---\n'
    text+=''.join('- '+str(x['layers'])+'L · '+x['text']+'\n' for x in bank if x['level']=='active')
    need(len(text)<=900,'skill file overflow')
    result=dict(bank=bank,freeze=sha(folder/'freeze.json'),observations=[x['events'] for x in obs])
    for name,obj in [('SKILL.md',text),('full-skills.json',result)]:
        f=folder/name
        if not f.exists():save(f,obj)
        need((f.read_text(encoding='utf8') if isinstance(obj,str) else load(f))==obj,'changed skill archive')

def prior():
    batches=[]
    for f in RUN.glob('*/batch.json'):
        meta=load(f)
        if meta.get('training')=='schematic-first':batches.append((meta['generation'],f.parent,meta))
    bank=[];parent=None
    for i,(num,d,b) in enumerate(sorted(batches),1):
        need(num==i and b['skillBank']==bank and b['parent']==parent,'broken full-design learning chain')
        need((d/'full-skills.json').is_file(),'finish and audit preceding full-design batch')
        frozen=load(d/'freeze.json')
        for k,h in frozen['files'].items():need(sha(ROOT/k)==h,'changed evidence '+k)
        publish_bank(d,b,frozen['rows'])
        bank=load(d/'full-skills.json')['bank'];parent=sha(d/'full-skills.json')
    return dict(training='schematic-first',generation=len(batches)+1,skillBank=bank,parent=parent)
