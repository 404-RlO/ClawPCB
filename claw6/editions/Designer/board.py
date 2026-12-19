"""Claw6 Designer. Each command operates on one explicitly specified directory."""
import argparse,os,re,shutil,subprocess,sys,tempfile
from common import D,json,load,save,sha,need,source,Path
from dispatch import screen
from layout import checkcase,verify,texts
BIN=Path(os.environ.get('KICAD_BIN',r'C:\Program Files\KiCad\10.0\bin')).resolve()
KPY=BIN/'python.exe'
CLI=BIN/'kicad-cli.exe'
ASSETS=['vision.cjs','see.js','VISION.md','DISPATCH.md','brief.md']
def run(*cmd,cwd):
    subprocess.run(cmd,cwd=cwd,check=True,timeout=600)
def doctor():
    import shapely,gerbonara
    run(CLI,'version',cwd=D)
    run(KPY,'-B','-c','import pcbnew,wx;print(pcbnew.GetBuildVersion())',cwd=D)
    run('pdftoppm','-v',cwd=D)
    run('node','-e',"try{require('sharp')}catch{require(require('path').join(require('os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp'))}",cwd=D)
    print('Designer dependencies OK')
def init(project,w):
    need(project.suffix=='.kicad_pro' and not w.exists(),'pass .kicad_pro and a new working directory')
    for ext in ['.kicad_pro','.kicad_pcb','.kicad_sch']:
        need(project.with_suffix(ext).is_file(),'missing '+ext)
    w.mkdir(parents=True)
    inp=w/'input'
    inp.mkdir()
    for f in [project,project.with_suffix('.kicad_pcb'),project.with_suffix('.kicad_dru'),*project.parent.rglob('*.kicad_sch')]:
        if not f.is_file() or w in f.parents:continue
        need(f.resolve().is_relative_to(project.parent),'external schematic')
        target=inp/f.relative_to(project.parent)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(f,target)
    run(KPY,'-B',D/'intake.py',inp/project.with_suffix('.kicad_pcb').name,cwd=w)
    t=load(inp/'task.json')
    run(CLI,'sch','export','pdf','-o',w/'schematic.pdf',t['schematic'],cwd=inp)
    # KiCad can create an editor-local preference file on export. It isn't a constraint.
    (inp/project.with_suffix('.kicad_prl').name).unlink(missing_ok=True)
    run('pdftoppm','-png','-r','150','schematic.pdf','sheet',cwd=w)
    pages=sorted(f.name for f in w.glob('sheet-*.png'))
    need(pages,'schematic render failed')
    for n in ASSETS:shutil.copyfile(D/n,w/n)
    save(w/'dispatch.json',screen(w))
    save(w/'source.json',dict(pages=pages,sheets=source(w,t),files={
        f.relative_to(w).as_posix():sha(f) for f in [*inp.rglob('*'),w/'dispatch.json',*[w/n for n in pages+ASSETS]] if f.is_file()}))
    print(w,'Read brief.md, DISPATCH.md and VISION.md')
def tag(s):
    need(re.fullmatch(r'R(?:0|[1-9]\d*)',s),'expected R number')
    return s
def verify_source(w):
    info=load(w/'source.json')
    verify(w,info['files'])
    need({p.relative_to(w).as_posix() for p in (w/'input').rglob('*') if p.is_file()}==
         {n for n in info['files'] if n.startswith('input/')},'input changed')
    return load(w/'input/task.json')
def check(w,r):
    t=verify_source(w)
    checkcase(w)
    a=w/tag(r)
    verify(a,load(a/'receipt.json')['hashes'])
    pcb=a/'project'/t['pcb']
    for f in (w/'input').rglob('*'):
        if f.is_file() and f.name!=t['pcb']:
            need(sha(f)==sha(a/'project'/f.relative_to(w/'input')),'changed project file '+f.name)
    out=w/'checks'/r
    out.parent.mkdir(exist_ok=True)
    if out.exists():
        result=load(out/'result.json')
        verify(out,result['files'])
        need(result['pcb']==sha(pcb) and result['receipt']==sha(a/'receipt.json'),'version mismatch')
        return result
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        v=Path(tmp)
        cand=v/'grade/candidate'
        cand.mkdir(parents=True)
        for file in (a/'project').iterdir():
            if file.suffix in ('.kicad_pro','.kicad_pcb','.kicad_dru'):
                shutil.copyfile(file,cand/('board'+file.suffix))
        run(KPY,'-B',D/'geometry.py',w/'input'/t['pcb'],pcb,w/'input/task.json',v/'geometry.json',cwd=v)
        run(KPY,'-B',D/'metrics.py',cwd=v)
        run(KPY,'-B',D/'intent.py',a,cwd=v)
        os.environ['KICAD_CLI']=str(CLI)
        run(sys.executable,'-B',D/'cam.py',cwd=v)
        from ground import one
        g=one(v)
        cam=load(v/'grade/cam/cam.json')
        intent=load(v/'intent.json')
        need(cam['source']==g['source']==intent['pcb']==sha(pcb),'CAM/version mismatch')
        reports=[load(a/(phase+'.json')) for phase in ('refill','reopen')]
        clean=all(not x['unconnected_items'] and not x['schematic_parity'] and
            not any(i['severity'] in ('error','exclusion') for i in x['violations']) and
            not any(i['key']=='unconnected_items' for i in x['ignored_checks']) for x in reports)
        m=load(v/'grade/verified.json')['metrics']
        ok=clean and m['outline'] and not m['outside'] and intent['matches'] and not load(v/'geometry.json')['issues']
        ok=ok and not load(a/'project'/t['project']).get('board',{}).get('design_settings',{}).get('drc_exclusions')
        ok=ok and not any(cam[n] for n in ('shorts','opens','missing')) and not g['missing'] and all(
            len(nodes)==1 and not nodes[0]['tied'] for nodes in g['ground'].values())
        result=dict(pcb=sha(pcb),receipt=sha(a/'receipt.json'),automatic=bool(ok),release=False,ground=g,
            files={f.relative_to(v).as_posix():sha(f) for f in v.rglob('*') if f.is_file()})
        save(v/'result.json',result)
        v.rename(out)
    return result
def review(w,r):
    result=check(w,r)
    folder=w/'reviews'/r
    folder.mkdir(parents=True)
    for n in ['vision.cjs','see.js','VISION.md']:shutil.copyfile(w/n,folder/n)
    shutil.copytree(w/r/'project',folder/'input')
    for f in load(w/'source.json')['pages']:shutil.copyfile(w/f,folder/f)
    (folder/'board').mkdir()
    for n in ['F.svg','B.svg','reopen.json','refill.json']:shutil.copyfile(w/r/n,folder/'board'/n)
    shutil.copytree(w/'checks'/r,folder/'checks')
    save(folder/'candidate.json',dict(pcb=result['pcb']))
    save(folder/'review-inputs.json',{f.relative_to(folder).as_posix():sha(f) for f in folder.rglob('*') if f.is_file()})
    print(folder)
def viewed(folder,names):
    events=[json.loads(l) for l in (folder/'.vision/lead/events.jsonl').read_text(encoding='utf8').splitlines()]
    seen={e['ack'] for e in events if 'ack' in e}
    for page in folder.glob('sheet-*.png'):
        need(any(e.get('tag')=='sch' and e.get('png')==page.name and e.get('items') and
                 all(x['id'] in seen for x in e['items']) for e in events),'missing schematic view '+page.name)
    for name in names:
        need(any(e.get('tag')==name and e.get('side')=='FB' and e.get('mode') in ('board','full','preview')
            and e.get('items') and all(x['id'] in seen for x in e['items']) for e in events),'missing visual review '+name)
def finish(w):
    b=load(w/'best.json')
    r=tag(b['best'])
    rows=b['rounds']
    seq=['R'+str(i) for i in range(len(rows))]
    need(seq and [q['tag'] for q in rows]==seq and r in seq and set(seq)=={
        f.name for f in w.iterdir() if f.is_dir() and re.fullmatch(r'R\d+',f.name)},'incomplete history')
    texts(b,['reason','stopEvidence'])
    need(b['stopReason'] in ('converged','blocked','time_budget','no_safe_gain'),'missing stop reason')
    for name in ('plan.md','handoff.md','stop.md',*[s+'-review.md' for s in seq]):
        need((w/name).read_text(encoding='utf8').strip(),name)
    for i,q in enumerate(rows):
        need(q['base'] in (seq[:i] if i else [None]) and q['gain'].strip(),'missing comparison')
        result=check(w,q['tag'])
        if q['tag']==r:
            need(result['automatic'] and q['mechanical'] is True and q['interface'] is True,'blocked, preserve diagnostics')
            chosen=result['pcb']
    viewed(w,['R0',r,*['view_'+n for n in load(w/'selected.json')['candidates']]])
    a=w/'reviews'/r
    verify(a,load(a/'review-inputs.json'))
    viewed(a,['board'])
    t=verify_source(w)
    need(sha(a/'input'/t['pcb'])==chosen and (a/'review.md').read_text(encoding='utf8').strip(),'review mismatch')
    rev=load(a/'independent.json')
    texts(rev,['auditor','designer','layout','power','return','mechanical','manufacturing','remaining','silk','assembly'])
    need(rev['pcb']==chosen and rev['auditor'].strip()!=rev['designer'].strip() and rev['blocking']==[],'audit blocked')
    delivery=w/'delivery'
    delivery.mkdir()
    for f in (w/r/'project').rglob('*'):
        if f.is_file() and f.suffix in ('.kicad_pro','.kicad_sch','.kicad_pcb','.kicad_dru'):
            dst=delivery/f.relative_to(w/r/'project')
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dst)
    need(sha(delivery/t['pcb'])==chosen,'copy mismatch')
    save(delivery/'verification.json',dict(pcb=chosen,version=r,independent=rev,release=False))
    print(delivery)
if __name__=='__main__':
    need(__debug__,'use normal Python with assertions enabled')
    cli=argparse.ArgumentParser(description=__doc__)
    ops=cli.add_subparsers(dest='cmd',required=True)
    ops.add_parser('doctor')
    for key in ('init','check','review','finish'):
        cmd=ops.add_parser(key)
        if key=='init':cmd.add_argument('project',type=Path)
        cmd.add_argument('folder',type=Path)
        if key in ('check','review'):cmd.add_argument('round')
    args=cli.parse_args()
    if args.cmd=='doctor':doctor()
    elif args.cmd=='init':init(args.project.resolve(),args.folder.resolve())
    elif args.cmd=='finish':finish(args.folder.resolve())
    elif args.cmd=='review':review(args.folder.resolve(),args.round)
    else:print('automatic',check(args.folder.resolve(),args.round)['automatic'])
