"""Pinned B10 ground-net experiment. Edit fresh copies only."""
import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HOME = ROOT / 'benchmark/results/LQ14F'
sys.path[:0] = [str(HERE.parent), str(ROOT/'scripts')]
from lq14_board import documents, table, pinmap, measure
from lq14_quality import analyze

BOARDS = {
    'H': ('native-01/work', '48d0898d81eb2bffd120ee984b6779e5e098d73aa7400b74021f0be50d48ee79'),
    'C': ('astra63-test01/C2/native', '9c916fdc111c68370a4df9beb156ba9f11e400664926674ca5ce237466ac4005'),
    'V': ('order13/V245L', '602b2d151677df27896e7d945f2b75be0b98d2c263f1fe7e8b3c4b4079e7c1cd')
}
PCB = 'pcb/PCB.epcb2'
MM = .0254


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf8'))


def save(path, value):
    with path.open('x', encoding='utf8') as fh:
        json.dump(value, fh, ensure_ascii=False, indent=2)


class BoardRows(list):
    """Keep each PCB's footprint definitions with its editable primitive list."""

    def __init__(self, docs):
        super().__init__(docs[-1][1])
        self.footprints = {h['uuid']: r for h,r in docs if h['docType']=='FOOTPRINT'}


def read(path):
    return BoardRows(documents(path.read_text(encoding='utf-8-sig')))


def original(tag):
    folder, digest = BOARDS[tag[0]]
    src = HOME/folder
    check(sha(src/PCB) == digest, 'source changed')
    return src


def geometry(path):
    try:
        return analyze(path)
    except ValueError as exc:
        if str(exc) != 'Unsupported match topology or missing path: USB_DN1':
            raise
        return dict(geometry='BLOCK', error=str(exc), board_sha256=sha(path))


def frozen(rows):
    data = {}
    for head, body in rows:
        typ = head['type']
        if typ == 'POURED' or (typ in ('LINE','VIA') and body.get('netName')=='GND' and not body.get('locked')):
            continue
        data[(typ,head['id'])] = body
    return data


def copper(rows):
    return Counter(json.dumps(b,sort_keys=True) for t in ('LINE','ARC','VIA') for _,b in table(rows,t))


def build(dest, tag, remove=(), lines=(), vias=()):
    check(re.fullmatch('(?:H0|[CV][a-zA-Z0-9]+)', tag), 'invalid tag')
    src = original(tag)
    check(tag!='H0' or not (remove or lines or vias),'human is a read-only control')
    raw = (src/PCB).read_text(encoding='utf8')
    rows = read(src/PCB)
    ox,oy = (table(rows,'CANVAS')[0][1][key] for key in ('originX','originY'))
    def coord(x,y):
        return round(ox+x/MM,5),round(oy+y/MM,5)
    skip = set(remove)
    check(skip <= {k for k,b in table(rows,'LINE') if b['netName']=='GND' and not b['locked']},'protected geometry')
    index = raw.rindex('{"type":"DOCHEAD"')
    retained = []
    for record in raw[index:].splitlines():
        head = json.loads(record.split('||',1)[0])
        if head['type']=='POURED' or (head['type']=='LINE' and head['id'] in skip):
            continue
        retained.append(record.removesuffix('|'))
    ticket = max(h['ticket'] for h,_ in rows)
    def append(kind,**kw):
        nonlocal ticket
        ticket += 1
        header = dict(type=kind,ticket=ticket,id=hashlib.sha256(f'{tag}-{ticket}'.encode()).hexdigest()[:16])
        body = dict(partitionId='',groupId=0,netName='GND',locked=False,zIndex=ticket,**kw)
        retained.append('||'.join(json.dumps(a,separators=(',',':')) for a in (header,body)))
    for l,a,b in lines:
        x,y = coord(*a)
        u,v = coord(*b)
        check(l in (1,2) and (x,y)!=(u,v),'invalid trace')
        append('LINE',layerId=l,startX=x,startY=y,endX=u,endY=v,width=9)
    for pos in vias:
        x,y = coord(*pos)
        append('VIA',centerX=x,centerY=y,ruleName='',holeDiameter=15,viaDiameter=25,viaType='NORMAL',
               topSolderExpansion=-3937,bottomSolderExpansion=-3937,unusedInnerLayers=[],propagationDelay=0)
    folder = dest/tag
    folder.mkdir()
    shutil.copytree(src, folder/'project')
    board = folder/'project'/PCB
    board.write_text(raw[:index]+'|\n'.join(retained),encoding='utf8',newline='\n')
    check(frozen(read(board))==frozen(rows),'unauthorized change')
    save(folder/'changes.json',dict(source=sha(src/PCB),remove=sorted(skip),lines=lines,vias=vias))
    shutil.copyfile(board,folder/'trial.epcb2')
    save(folder/'trial.json',geometry(board))
    return folder


def cli(*args):
    res = subprocess.run([str(ROOT/'.local/lceda-pro/lceda-pro.exe'),*args],capture_output=True,timeout=220)
    reply = json.loads((res.stdout or res.stderr).decode('utf8'))
    if not reply.get('ok'):
        raise RuntimeError(str(reply.get('error'))[:500])
    return reply['value']


def native(folder, *, expected_routes=None):
    proj = folder/'project'
    board = proj/PCB
    src = original(folder.name)
    check(sha(board)==sha(folder/'trial.epcb2'),'not a fresh trial')
    check(load(folder/'trial.json')['board_sha256']==sha(board),'trial mismatch')
    before = read(board)
    expected = frozen(read(src/PCB))
    if expected_routes:
        check(folder.name in ('V5','V5control','V6','V6control') and len(expected_routes)==5,'unexpected local trial')
        for k,b in expected_routes.items():
            old = expected['LINE',k]
            check(old['netName']=='M_SCL' and old['layerId']==2 and not old['locked'],'protected object')
            check(all(b.get(field)==v for field,v in old.items() if field not in ('startX','endX')),'unexpected change')
            expected['LINE',k] = b
    check(frozen(before)==expected,'frozen primitives changed')
    run_checked(folder,before)


def native_script(src):
    # Only opening the document may repeat. All changes, DRC and exports run once.
    begin='const tab=await eda.dmt_EditorControl.openDocument(pcb.uuid);'
    end='if (!ready || ready.ok===false) throw Error("board not ready");'
    check(src.count(begin)==src.count(end)==1 and src.index(begin)<src.index(end),'unexpected readiness script')
    prefix,rest=src.split(begin)
    waiting,suffix=rest.split(end)
    check(waiting.strip()=='const ready=await eda.dmt_EditorControl.waitForDocumentReady(tab || pcb.uuid, 60000);',
          'unexpected readiness operation')
    # openDocument may return no tab while the project itself is still loading.
    # The sentinel occurs strictly before any board operation.
    return (prefix+begin+waiting.replace('60000','15000')+
            'if (!ready || ready.ok===false) return {clawDocumentPending:true};'+
            suffix.replace('getRatlines()', 'getRatlines({limit:1000})'))


def invoke_ready(sid,script):
    for delay in (3,4,6,10,15):
        time.sleep(delay)
        result=cli('invoke','--session',sid,'--timeout','170000','--code-file',str(script))
        if result!={'clawDocumentPending':True}:return result
    raise RuntimeError('document did not become ready before any board operation')


def run_checked(folder,before):
    # The edit-specific verifier in the caller has already checked the trial scope.
    proj = folder/'project'
    board = proj/PCB
    check(sha(board)==sha(folder/'trial.epcb2')==load(folder/'trial.json')['board_sha256'],'stale trial')
    check(before==read(board),'trial not bound to board')
    results = {}
    for step,script in [('save','rebuild-direct'),('reopen','export')]:
        code = native_script((HOME/f'phase3/{script}.js').read_text())
        f = folder/(step+'.js')
        with f.open('x') as fh:
            fh.write(code)
        sid = cli('open','--path',str(next(proj.glob('*.eprj3'))),'--headless','true')['sessionId']
        try:
            # The editor checks its own readiness before touching the design.
            resp = invoke_ready(sid,f)
        finally:
            cli('session','close','--session',sid)
        if step=='reopen':
            with (folder/'gerber.zip').open('xb') as fh:
                fh.write(base64.b64decode(resp.pop('data'),validate=True))
        else:
            check(resp['saved'] and resp['rebuilt']==2,'pour/save failure')
        save(folder/(step+'.json'),resp)
        drc = resp['drc']
        check(drc['totalCount']==len(drc['violations']) and not drc['failedItems'],'incomplete DRC')
        for a in (resp['ratlines'],resp['second']):
            check(not a['hasMore'] and a['total']==len(a['items'])==resp['ratlines']['total'],'incomplete ratlines')
        pn = {v['props']['Designator']:{k:i['net'] for k,i in v['pinInfoMap'].items()}
              for v in json.loads(resp['netlist'])['components'].values()}
        check(pn==pinmap(before) and len(pn)==125,'netlist mismatch')
        summary = dict(sha=sha(board),drc=drc['totalCount'],state=drc['state'],ratlines=a['total'],
                       nets=dict(Counter(i['net'] for i in a['items'])),receipt=sha(folder/(step+'.json')))
        print(folder.name, step, summary,flush=True)
        results[step] = summary
    check(results['save']['sha']==results['reopen']['sha'],'changed on reopen')
    rows = read(board)
    check(frozen(rows)==frozen(before) and copper(rows)==copper(before),'saved board differs')
    check(len(table(rows,'POURED'))==2 and all(b['pourFill'] for _,b in table(rows,'POURED')),'missing copper')
    save(folder/'saved.json',geometry(board))
    results['gerber'] = sha(folder/'gerber.zip')
    stats = measure(rows)
    stats['reference_sha256'] = stats['sha256']
    stats['sha256'] = sha(board)
    results['stats'] = stats
    save(folder/'native.json',results)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name')
    parser.add_argument('tags',nargs='+')
    args=parser.parse_args()
    check(re.fullmatch('ground[0-9]+',args.name),'use a new groundNN directory')
    dest = HOME/args.name
    dest.mkdir(exist_ok=True)
    for tag in args.tags:
        check(re.fullmatch('(?:H0|[CV][a-zA-Z0-9]+)', tag),'invalid tag')
        if tag in ('H0','C0','V0','Vstrip'):
            ids = [k for k,b in table(read(original(tag)/PCB),'LINE') if b['netName']=='GND'] if tag=='Vstrip' else []
            build(dest,tag,ids)
        native(dest/tag)
