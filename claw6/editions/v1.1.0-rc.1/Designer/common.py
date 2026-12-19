from pathlib import Path
import hashlib,json
D=Path(__file__).resolve().parent
def load(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def save(f,x):
 with f.open('x',encoding='utf8') as h:h.write(x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def need(test,msg):
 if not test:raise ValueError(msg)
def source(d,t):
    folder=d/'input'
    need(t.get('version')=='fullpcb-v1' and t.get('movable') and any(not p['locked'] for p in t['parts']),'full board with movable components required')
    sheets={p.relative_to(folder).as_posix():sha(p) for p in folder.rglob('*.kicad_sch') if p.is_file() and p.stat().st_size}
    need(t.get('schematic') in sheets and (folder/t['pcb']).is_file() and (folder/t['project']).is_file(),'missing schematic or project, never fall back to routing')
    return sheets

def circuit(d,t,s,*,exact_pages=True):
    sheets=source(d,t)
    c=s.get('circuit',{})
    need(c.get('sheets')==sheets,'bind all schematic sheets by file and SHA256 before layout')
    for field in ('function','power','interfaces','return','decoupling','mechanical'):
        need(isinstance(c.get(field),str) and c[field].strip(),'circuit review missing '+field)
    nets={p['net'] for f in t['parts'] for p in f['pads'] if p['net']}
    need(isinstance(c.get('critical'),dict) and c['critical'] and all(n in nets and isinstance(v,str) and v.strip() for n,v in c['critical'].items()),'critical nets must be grounded in this schematic')
    log=d/'.vision/lead/events.jsonl'
    if __package__:
        from .evidence import receipts, schematic_pages
    else:
        from evidence import receipts, schematic_pages
    pages=schematic_pages(*receipts(log))
    complete = (set(load(d/'source.json')['pages'])<=pages if exact_pages else len(pages)>=len(sheets))
    need(complete,'review schematic pages via see.js before proposing placements')
    return sheets
