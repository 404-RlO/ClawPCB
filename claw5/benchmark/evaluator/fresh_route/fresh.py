"""Fixed placement, no previously routed nets, no coordinates from route recipes."""
from pathlib import Path
import argparse,os,sys,json,subprocess,shutil,hashlib,re
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
import shapely as sh

HERE=Path(__file__).resolve().parent
E=HERE.parent
ROOT=E.parents[1]
sys.path[:0]=[str(E/'b10_axis'),str(E),str(ROOT/'scripts')]
from run import BASE,ZIG,HOME,source,trial
from refine import local_source
from pcb_pair import pair
from lq14_board import documents,table,designators,pinmap

def digest(file):return hashlib.sha256(file.read_bytes()).hexdigest()
def data(p):return json.loads(p.read_text(encoding='utf8'))
def dump(file,value):file.write_text(json.dumps(value,indent=1),encoding='utf8')
def checked(ok,error):
    if not ok:raise ValueError(error)


def grid_origin(lands, widths, matched, holes, zones=()):
    """Screen x phases of the 0.1 mm grid with readgrid's pad clearance rule."""
    import numpy as np
    x,y,w,h=np.array([p[2:6] for p in lands]).T
    net=np.array([n for _,n,*_ in lands])
    use=np.array([bool(n and n not in matched and not(t and r in holes))
                  for r,n,_,_,_,_,t,_ in lands])
    gap=np.array([.210 if not n and t else .184 for _,n,_,_,_,_,t,_ in lands])
    limits=gap+np.array([widths.get(n,0)*.0127 for n in net])[:,None]
    test=(net[:,None]!=net)&use[:,None]
    phases=[]
    # Fine-pitch rows and the eroded crystal necks can have less than 2 um
    # common phase margin. Sweep one full pitch at 1 um resolution.
    clocks={n:sh.Polygon(z['area']).buffer(-.173) for z in zones for n in z['nets']}
    union=sh.union_all([sh.Polygon(z['area']) for z in zones])
    foreign={w:union.buffer(w*.0127+.071) for w in set(widths.values())}
    for step in [25,0,50,75]+[i for i in range(100) if i%25]:
        shift=step/1000
        gx=np.round(x-shift,6)
        dx=abs((np.floor(gx*10+.505)/10)[:,None]-gx)-w/2
        dy=abs((np.floor(y*10+.505)/10)[:,None]-y)-h/2
        blocked=(np.hypot(np.maximum(dx,0),np.maximum(dy,0))<limits)&test
        bad=set(np.flatnonzero(blocked.any(axis=1)))
        if zones:
            X=np.floor(gx*10+.505)/10+shift
            Y=np.floor(y*10+.505)/10
            for n in set(net[use])-{'GND'}:
                ids=np.flatnonzero(use&(net==n))
                ok=sh.intersects_xy(clocks[n] if n in clocks else foreign[widths[n]],X[ids],Y[ids])
                bad.update(ids[~ok if n in clocks else ok])
        phases.append(dict(shift_mm=shift,blocked=[list(lands[i][:2]) for i in sorted(bad)]))
        if not bad:break
    selected=min(phases,key=lambda row:len(row['blocked']))
    return dict(shift_mm=selected['shift_mm'],phases=phases)


def placement_input(batch, electrical, routing):
    """Bind an exported, native-reopened placement. No probe paths are consumed."""
    checked(re.fullmatch('[a-zA-Z0-9_-]+',batch) and electrical,'placement requires a local batch and --electrical')
    folder=HOME/batch
    path=folder/'project/pcb/PCB.epcb2'
    report=data(folder/'placement.json')
    checked(report['format']=='claw5.placement/v1' and report['status']=='UNROUTED'
            and report['units']=='mm' and report['board']==digest(path),'placement input')
    native=report['native']
    checked(native and native['save']==native['reopen'] and native['reopen']['sha256']==report['board']
            and native['reopen']['count']==125 and not set(native['reopen']['by_type'])-{'No Connection'},
            'placement native check')
    checked(report['electrical']['profile']==digest(electrical) and
            report['electrical']['board']==report['board'],'placement electrical rules')
    if 'routing' in report:
        checked(report['routing']==digest(routing),'placement routing rules')
    return path,report


def ramp_pressure(code, ramp):
    """Only change the soft occupancy price after the first 25 passes."""
    pattern='level=190+(turn>25?(turn-25)*4:0);'
    checked(code.count(pattern)==1 and 1<=ramp<=50,'invalid electrical congestion ramp')
    return code.replace(pattern,pattern.replace('*4:',f'*{ramp}:'))


def conflict_only(code):
    """Run the global pass once. Further negotiation touches conflicting nets only."""
    trigger='if(turn==1||z->bad||turn%65==0||(turn==12 && n==reference))'
    checked(code.count(trigger)==1, 'unexpected reroute trigger')
    return code.replace(trigger,'if(turn==1||z->bad)')


def prepare(out,guidance=True,channels=False,joint=False,early=False,aware=False,electrical=None,
            co_plan=None,module_contract=None,placement=None,ramp=None,fence=None):
    checked(not fence or (placement and electrical),'crystal fence requires placement and electrical rules')
    checked(ramp is None or (electrical and 1<=ramp<=50),'congestion ramp requires electrical rules')
    checked(not co_plan or (electrical and aware and guidance),'co-planning requires electrical and return-aware')
    checked(not module_contract or co_plan,'module contract requires co-planning')
    if electrical:
        import electrical as electric
    checked(not(aware and early),'early negotiation cannot be used for paired control')
    joint=joint or early or aware
    channels=channels or joint
    routing=ROOT/'benchmark/constraints/LQ14F-B10-routing.json'
    options={}
    if placement:
        path,report=placement_input(placement,electrical,routing)
        if 'crystal_preflight' in report:
            checked(fence and digest(fence)==report['crystal_preflight']['profile'],
                    'placement requires matching crystal fence')
        if report.get('single_pass'):
            checked(len(report['candidates'])==1 and guidance and electrical and aware, 'single placement needs guided checks')
            options['single_pass']=True
        if 'intent' in report:
            checked(co_plan=='early', 'design plan needs initial dispatch')
        if co_plan and 'module_contract' in report:
            module_contract=module_contract or HOME/placement/'modules.json'
            checked(digest(module_contract)==report['module_contract'],'placement module contract')
    else:
        path=BASE/'Blank/pcb/PCB.epcb2'
        for name,sha in data(E/'b10_phase3/blank.json').items():
            if name.startswith(('D-template-cam/','Blank/')):
                checked(digest(BASE/name)==sha,'template '+name)
    manifest=data(E/'b10_axis/inputs.json')
    for name in 'phase2.c long.c long.py base.py place.py cam.py labels.py preflight.py make.py build_h.py tidy.py protected.py chamfer.py'.split():
        checked(digest(BASE/name)==manifest[name],name)
    rows=documents(path.read_text(encoding='utf8'))[-1][1]
    checked(not any(table(rows,k) for k in ('LINE','ARC','VIA','POUR','POURED','TEARDROP','FILL')),'not blank')
    refs=designators(rows)
    poses={refs[k]:[p[d] for d in ('x','y','angle','layerId')] for k,p in table(rows,'COMPONENT')}
    cv=table(rows,'CANVAS')[0][1]
    positions={r:[(x-cv['originX'])*.0254,(y-cv['originY'])*.0254,a] for r,(x,y,a,l) in poses.items()}
    checked(len(poses)==125 and all(p[-1]==1 for p in poses.values()),'B10 placement')
    out.mkdir()
    dump(out/'poses.json',poses)
    dump(out/'pos9.json',positions)
    if placement:
        from placement_cam import prepare_cam
        from b10_autoplace import verify
        verify(path,rows,report['candidates'][report['selected']]['parts'])
        checked(sorted(refs[k] for k,p in table(rows,'COMPONENT') if p['locked'])==report['locks'],'locks')
        project,=path.parents[1].glob('*.eprj3')
        blank=out/'Blank'
        (blank/'pcb').mkdir(parents=True)
        shutil.copyfile(project,blank/project.name)
        path=Path(shutil.copyfile(path,blank/'pcb/PCB.epcb2'))
        checked(digest(path)==report['board'],'blank changed')
        prepare_cam(out)
        options['placement']=dict(batch=placement,report=digest(HOME/placement/'placement.json'),
            project=digest(project),cam={p.name:digest(p) for p in (out/'D-template-cam').iterdir()
                                          if p.suffix.upper() in ('.GTO','.GTS')})
        from pcb_accept import verify_placement
        verify_placement(out,dict(**options,blank=digest(path),unrouted=True,preexisting_routes=0))
    else:
        shutil.copytree(BASE/'D-template-cam',out/'D-template-cam')
    for name in ['labels.py','cam.py','make.py','preflight.py']:
        shutil.copyfile(BASE/name,out/name)
    def patch(name,s): (out/name).write_text(s,encoding='utf8')
    def read(name):return (BASE/name).read_text(encoding='utf8')
    src="repo/'benchmark/cases/LQ14F-B10'"
    checked(read('base.py').count(src)==1,'unknown board loader')
    patch('base.py',read('base.py').replace(src,"root/'Blank'" if placement else "repo/'benchmark/results/LQ14F/phase3/Blank'"))
    patch('place.py',"from base import *\nP=json.loads((root/'pos9.json').read_text())\n"+read('place.py')[read('place.py').index('def rot('):])
    cfg=data(routing)
    matched={n for group in cfg['match_groups'] for n in group['nets']}
    for name in ['protected.py','chamfer.py','tidy.py']:
        s=read(name).replace("n.startswith(('USB_D','OC'))","n in "+repr(sorted(matched))+" or width[n]>=32")
        if name=='tidy.py':
            s=s[:s.index("            if mode == 'D'")]+s[s.index('            q=simplify'):]
        if name=='protected.py':
            s=s.replace('from pcb_refine import paths','from pcb_refine import paths\nfrom polish import optimize').replace('q=straighten(','q=optimize(')
        if electrical:
            s=electric.protect_polish(name,s)
            if fence and data(fence).get('reserve_rails'):
                from pcb_crystal_place import guard_polisher
                s=guard_polisher(s)
        if joint and name in ('tidy.py','protected.py'):
            # Keep obstacle checks in the original cleaner. Check the whole group
            # before the cleaner publishes an edit to the rest of its search.
            arg='path' if name=='tidy.py' else 'p'
            anchor='            if q!=path:' if name=='tidy.py' else '            if p!=q:'
            checked(s.count(anchor)==1 and s.count('    blocks=[]')==1,'incompatible cleaner')
            init="""    from pcb_channels import LaneGuard
    guard=LaneGuard(json.loads((root/'channels.json').read_text(encoding='utf8'))['joint'],lines,.025)
    blocks=[]"""
            if aware:
                init=init.replace("lines,.025)", "lines,.025) if json.loads((root/(sys.argv[-1]+'-selection.json')).read_text())['selected']=='joint' else None")
            s=s.replace('    blocks=[]',init).replace(anchor,
                f'            if guard and not guard.accept(n,l,{arg},q):q={arg}\n'+anchor)
            if name=='protected.py' and fence and data(fence).get('reserve_rails') and 'crystal_preflight' in report:
                from pcb_crystal_place import shoulder_polisher
                s=shoulder_polisher(s)
        patch(name,s)
    shutil.copyfile(E/'b10_axis/polish.py',out/'polish.py')
    patch('build_h.py',read('build_h.py').replace('grid9.txt','grid.txt').replace('from fillet_g import rounded','def rounded(lines,*args):return lines,[]'))
    expand=read('long.py').split('def compile_router')[0]
    checked(expand.count('C{seed}')==3 and expand.count('def convert(seed):')==1,'unrecognized converter')
    patch('expand.py',expand.replace('grid9.txt','grid.txt').replace('C{seed}','Y{key}')
          .replace('def convert(seed):','def convert(seed,key):'))
    sys.path.insert(0,str(out))
    from place import pads
    from cam import artwork
    import numpy as np
    lands=list(pads())
    if placement:
        # Re-derive pad centres independently from the embedded libraries.
        actual=list(electric.pad_rows(documents(path.read_text(encoding='utf8'))))
        checked(len(lands)==len(actual) and all(a[:2]==b[:2] and np.allclose(a[2:6],b[2:6],atol=.00006,rtol=0)
                for a,b in zip(lands,actual)),'placement pad drift')
    names=sorted({n for r,n,*_ in lands if n})
    ids={n:i+1 for i,n in enumerate(names)}
    widths={n:cfg['widths_mil'].get(n,cfg['default_width_mil']) for n in names}
    patch('width.txt',''.join(f'{ids[n]} {widths[n]}\n' for n in names))
    # Net-labelled mounting holes with zero annulus stay in the pour, never targeted as routing pads.
    holes=set()
    from place import foot,nets
    for r,lib in foot.items():
        for k,b in table(lib,'PAD'):
            if b['layerId']==12 and b.get('hole') and all(b['hole'][d]>=b['defaultPad'][d]-.001 for d in ('width','height')):
                holes.add(r)
    shift=.025
    if placement:
        origin=grid_origin(lands,widths,matched,holes,electric.inspect(path,electrical,True)['zones'])
        dump(out/'grid-origin.json',origin)
        checked(any(not p['blocked'] for p in origin['phases']),'no collision-free grid origin')
        shift=options['shift_mm']=origin['shift_mm']
        for name,count in [('labels.py',1),('build_h.py',5)]+([('tidy.py',1),('protected.py',1)] if joint else []):
            code=(out/name).read_text(encoding='utf8')
            code,edits=re.subn(r'(?<!\d)\.025\b',str(shift),code)
            checked(edits==count,'grid origin adapter '+name)
            patch(name,code)
    zones=electric.prepare(out,path,electrical,ids,widths,shift=shift) if electrical else []
    if fence:
        options['crystal_fence']=electric.reference_lane(out,zones,lands,fence,shift)
        if 'crystal_preflight' in report:
            from pcb_accept import verify_clock_reservation
            verify_clock_reservation(HOME/placement,report,options['crystal_fence'],data(out/'reference-lanes.json'))
    grid=[]
    for r,n,x,y,w,h,t,kind in lands:
        use=bool(n and n not in matched and not (t and r in holes))
        grid.append(f"P {ids.get(n,-1)} {n or '-'} {round(x-shift,6)} {y} {w} {h} {t} {int(use)} {r}")
    patch('pads-only.txt','\n'.join(grid)+'\n')
    if zones:
        grid.extend(electric.guards(zones,ids,shift=shift))
        # Preserve the generated guard through ground pruning and later edits.
        build=out/'build_h.py'
        template=build.read_text(encoding='utf8')
        checked(template.count(" add('LINE',n,")==1,'line serializer')
        template=template.replace("ww=widths()", """reserved=set()
for z in json.loads((root/'electrical-plan.json').read_text())['zones']:
 for a,b in zip(z['guard'],z['guard'][1:]):
  reserved.add((z['ground'],1,tuple(a),tuple(b)))
if not reserved.issubset(lines):raise ValueError("guard changed before serialization")
ww=widths()""").replace(
            "endY=Y(b[1]),width=w)","endY=Y(b[1]),width=w)\n if (n,l,a,b) in reserved:rows[-1][1]['locked']=True")
        patch('build_h.py',template)
    fresh={}
    for group in cfg['match_groups']:
        ns=group['nets']
        ports=sorted([(n,x,y,w,h) for r,n,x,y,w,h,*_ in lands if n in ns],key=lambda p:p[1])
        a=sorted(ports[:2],key=lambda z:z[2])
        b=ports[2:]
        checked(len(b)==2 and [p[0] for p in a]==[p[0]for p in b],'port pairing')
        obstacles=sh.union_all([sh.box(x-w/2,y-h/2,x+w/2,y+h/2)for r,n,x,y,w,h,*_ in lands if n not in ns]+
                               [sh.LineString(chain).buffer(widths[n]*.0127) for n,chain in fresh.items()]+
                               [sh.Polygon(z['area']) for z in zones])
        routes=pair([p[1:]for p in a],[p[1:]for p in b],obstacles,width=widths[ns[0]]*.0254)
        for (n,*_),seq in zip(a,routes):
            fresh[n]=seq
            for (x,y),(u,v) in pairwise(seq):
                grid.append(f'L {ids[n]} {x-shift} {y} {u-shift} {v}')
    dump(out/'computed-pairs.json',fresh)
    patch('grid.txt','\n'.join(grid)+'\n')
    silk=artwork('D-template','GTO').buffer(.306)
    sh.prepare(silk)
    y,x=np.mgrid[:601,:1001]
    (out/'ink-mask.bin').write_bytes(sh.contains_xy(silk,x*.1+shift,y*.1).astype('uint8').tobytes())
    if guidance:
        from guide import pressure,guided
        points=[(x-shift,y) for _,n,x,y,w,h,t,_ in lands if n=='GND' and not t]
        field=pressure((601,1001),.1,points)
        (out/'risk.bin').write_bytes(field.tobytes())
    if channels:
        from channels import build,inject
        channel_report,channel_grid=build(grid,'GND',widths,joint=joint)
        if placement and joint:channel_report['joint']['shift_mm']=shift
        dump(out/'channels.json',channel_report)
        (out/'channels.bin').write_bytes(channel_grid.tobytes())
    if co_plan:
        import co_plan as coordinator
        settings, mapping, agenda = coordinator.prepare(out,path,cfg,co_plan,module_contract,
            intent_dir=HOME/placement if placement else None,
            intent_hashes=report.get('intent') if placement else None)
        if placement and 'intent' in report:
            checked(settings.get('intent') == report['intent'] and any(
                row.get('intent') for row in agenda['nets'].values()),'design intent lost during routing')
        options['co_plan'] = settings
    for file,code in [('route',source()),('local',local_source())]:
        code=code.replace('||!strncmp(z->name,"USB_D",5)||!strncmp(z->name,"OC",2)','||widths[z->cls]>=32')
        if guidance:code=guided(code,ids['GND'])
        if zones:code=electric.inject(code,zones,ids,fence=bool(fence),rails=(out/'fence-keep.bin').exists())
        if file=='route' and ramp is not None:
            code=ramp_pressure(code,ramp)
            options['congestion_ramp']=ramp
        if options.get('single_pass') and file=='route':
            code=conflict_only(code)
        if aware and file=='local':
            control={k:v for k,v in channel_report.items() if k!='joint'}
            patch('control.c',inject(code,control))
        if channels and (file=='local' or early):code=inject(code,channel_report,initial=file=='route')
        if co_plan and file=='local':
            patch('dispatch.c',coordinator.inject(code,settings,mapping,agenda,initial=False))
        if co_plan=='early' and file=='route':
            code=coordinator.inject(code,settings,mapping,agenda,initial=True)
        patch(file+'.c',code)
    if options.get('single_pass'):
        for filename in ('local.c','control.c','dispatch.c'):
            local_path=out/filename
            if not local_path.exists():continue
            code=local_path.read_text(encoding='utf8')
            trigger='for(turn=1;turn<=6;turn++)'
            checked(code.count(trigger)==1,'unexpected local sweep')
            patch(filename,code.replace(trigger,'for(turn=1;turn<=1;turn++)'))
    if placement:checked(path==out/'Blank/pcb/PCB.epcb2' and digest(path)==digest(HOME/placement/'project/pcb/PCB.epcb2'),'invalid blank path')
    dump(out/'input.json',dict(guidance=guidance,channels=channels,joint=joint,early=early,return_aware=aware,blank=digest(path),parts=len(poses),nets=len(names),pads=len(lands),unrouted=True,
        selection="refilled-v1",mounting=sorted(holes),preexisting_routes=0,auto_matched=sorted(matched),
        files={p.name:digest(p) for p in out.iterdir() if p.is_file()},
        pair_engine=digest(ROOT/'scripts/pcb_pair.py'),**options,
        **({'electrical':digest(out/'rules.electrical.json')} if zones else {})))
    print('fresh ports',len(lands),sorted(holes),[(k,len(v),round(sh.LineString(v).length,4))for k,v in fresh.items()],flush=True)


def expand_conflicts(grid, routes):
    """Decode a rejected grid for negotiation only. Never feed it to a PCB writer."""
    ids={p[2]:int(p[1]) for row in grid.splitlines() if (p:=row.split())[0]=='P' and p[8]=='1'}
    def position(x,y,l):
        checked(0<x<1000 and 0<y<600 and l in (1,2),'invalid rejected grid coordinate')
        return x+y*1001+(l-1)*1001*601
    tree={}
    for row in routes.splitlines():
        if not row.strip():continue
        net,*path=row.split()
        points=[tuple(map(int,s.split(','))) for s in path]
        checked(net in ids and points,'unknown or empty branch')
        cells=[position(*points[0])]
        if len(points)==1:
            checked(cells[0]%601601 in tree.get(net,set()),'detached singleton branch')
        for (x,y,l),(u,v,k) in pairwise(points):
            if k!=l:
                checked(x==u and y==v,'invalid via')
                cells.append(position(u,v,k))
            else:
                position(u,v,k)
                dx,dy=u-x,v-y
                r=max(abs(dx),abs(dy))
                checked(r and abs(dx) in (0,r) and abs(dy) in (0,r),'invalid grid direction')
                cells.extend(position(x+j*(dx//r),y+j*(dy//r),l) for j in range(1,r+1))
        tree.setdefault(net,set()).update(p%601601 for p in cells)
        yield ' '.join(map(str,[ids[net],len(cells),*cells]))


def freeze_healthy(code):
    """Only repair a small conflict component from the current design."""
    trigger='if(turn==1||z->bad){'
    start='  if(turn>1){'
    checked(code.count(trigger)==1 and code.count(start)==1, 'unexpected local repair source')
    return code.replace(trigger,'if(z->bad){').replace(start,start+"""
   if(turn==2){
    int count=0;
    for(int n=1;n<=nn;n++)if(T[n].bad)count++;
    if(!count||count>5||count*20>nn)return 20;
    printf("local repair %d of %d nets\\n",count,nn);
    for(int n=1;n<=nn;n++)if(T[n].bad)stamp(&T[n],-1);
    for(int j=0;j<NC;j++)for(int k=0;k<N;k++)
     if(area[j][k].occ)area[j][k].hard=-1;
    for(int k=0;k<A;k++)if(V[k].occ)V[k].hard=1;
    for(int n=1;n<=nn;n++)if(T[n].bad)stamp(&T[n],1);
   }
   /* Price fresh collisions, not the old accumulated history. */
   level=400+turn*260;
   price=turn%3==0?12:turn%3==1?32:54;
   weight=turn%2==0?10:13;
""")


def continue_grid(out,parent,seed,via):
    """Retry only a matching failed negotiation in a new, independently prepared batch."""
    from return_map import same_inputs
    prev=HOME/parent
    manifest=data(out/'input.json')
    old=data(prev/'input.json')
    stop=data(prev/'stop.json')
    checked(stop['state']=='BLOCKED' and stop['runs'][-1]['seeds']==[seed]
            and stop['runs'][-1]['batch']==parent and stop['runs'][-1].get('error')=='fresh returned 1'
            and 'placement' in old and 'continued_grid' not in old and same_inputs(prev,out,grid_only=True),'not a matching failed solve')
    checked(all(Path(k).name==k and digest(prev/k)==v for k,v in old['files'].items()),'changed parent inputs')
    key=f'{seed}543{via}'
    run=prev/f'runY{key}.json'
    raw=prev/f'rY{key}.txt'
    log=prev/f'logY{key}.txt'
    history=re.findall(r'^(\d+): \d+ nets (\d+) conflicts',log.read_text(),re.M)
    stats=data(run)
    checked([int(i) for i,c in history]==list(range(1,161)) and stats['status']==1
            and (stats['seed'],stats['price'],stats['cap'],stats['via'])==(seed,54,3,via),'incomplete rejected search')
    best=min(int(c) for i,c in history)
    checked(best>0,'expected nonzero conflicts')
    branch='\n'.join(expand_conflicts((out/'grid.txt').read_text(),raw.read_text()))+'\n'
    (out/'conflicts.txt').write_text(branch,encoding='ascii')
    code=(out/'route.c').read_text(encoding='utf8')
    local=(out/'local.c').read_text(encoding='utf8')
    loader=local[local.index(' FILE *warm=fopen'):local.index(' /* With the rest of the board frozen')]
    loader=loader.replace('argv[6]','"conflicts.txt"')
    # Pass 1 re-counts the untrusted starting conflicts. No reroute until
    # occupancy and the minimum reported by the first solve agree exactly.
    loop=code.index(' for(turn=1;turn<=160;turn++)')
    shuffle=code.index('  for(int i=tot-1;',loop)
    code=code[:loop]+loader+'''
 for(turn=1;turn<=25;turn++){
  level=1800+turn*140;
  if(turn>1){
'''+code[shuffle:]
    extra='||(turn==12 && n==reference)' if manifest['guidance'] else ''
    if manifest.get('single_pass'):
        # Recount first. Freeze every unaffected net, including its clearance
        # stencil. Keep the affected set small and reuse the same blank/grid.
        code=freeze_healthy(code)
    else:
        code=code.replace('if(turn==1||z->bad||turn%65==0'+extra+'){','if(z->bad){')
    code=code.replace('  int conflicts=0,bad=0,nv=0;', '  }\n  int conflicts=0,bad=0,nv=0;')
    code=code.replace('  if(conflicts<min){',f'  if(turn==1&&conflicts!={best})return 19;\n  if(conflicts<min){{')
    checked('if(z->bad){' in code and 'return 19;' in code,'unknown negotiation loop')
    (out/'close.c').write_text(code,encoding='utf8')
    manifest['continued_grid']=dict(batch=parent,manifest=digest(prev/'input.json'),stop=digest(prev/'stop.json'),
        seed=seed,key=key,run=digest(run),log=digest(log),routes=digest(raw),conflicts=best,extra_passes=24)
    manifest['files'].update({s:digest(out/s) for s in ('conflicts.txt','close.c')})
    dump(out/'input.json',manifest)


def compile_grid(out):
    for file in ('route','local','control','dispatch'):
        if not (out/(file+'.c')).exists():continue
        src='close.c' if file=='route' and 'continued_grid' in data(out/'input.json') else file+'.c'
        subprocess.run([ZIG,'cc','-O3',src,'-o',file+'.exe'],cwd=out,check=True)


def route(out,seed,via=1050):
    def run(*args):
        subprocess.run([sys.executable,'-B',*args],cwd=out,check=True)
    trial(out,seed,54,3,via)
    key=f'{seed}543{via}'
    status=data(out/f'runY{key}.json')['status']
    if status:
        return {1:'negotiation budget exhausted',3:'blocked pad or invalid width',4:'unreachable terminal',
                16:'terminal outside electrical mask'}.get(status,f'router exit {status}')
    run('-c',f'from expand import convert;convert({seed},{key!r})')
    tag=f'K{seed}L'
    aware=data(out/'input.json').get('return_aware')
    if aware:
        from return_map import screen,regressions
        files=[]
        for kind,exe in [('control','control.exe'),('joint','local.exe')]:
            path=out/(tag+'-'+kind+'.txt')
            with path.with_suffix('.log').open('x') as log:
                subprocess.run([out/exe,'grid.txt',path.name,str(seed),'width.txt','C',f'warm{seed}.txt'],
                               cwd=out,stdout=log,stderr=subprocess.STDOUT,timeout=900,check=True)
            files.append(path)
        baseline,alternative=screen(out,files,(601,1001),'GND')
        reasons=regressions(baseline,alternative)
        index=0 if reasons else 1
        chosen=files[index]
        shutil.copyfile(chosen,out/f'rY{seed}.txt')
        shutil.copyfile(chosen.with_suffix('.log'),out/f'logY{seed}.txt')
        dump(out/(tag+'-selection.json'),dict(control=baseline,joint=alternative,issues=reasons,
             selected=['control','joint'][index],routes={p.name:digest(p) for p in files},
             chosen=digest(chosen),seed=seed))
        dump(out/f'runY{seed}.json',dict(status=0,seed=seed))
    else:
        with (out/f'logY{seed}.txt').open('x') as log:
            p=subprocess.run([out/'local.exe','grid.txt',f'rY{seed}.txt',str(seed),'width.txt','C',f'warm{seed}.txt'],cwd=out,stdout=log,stderr=subprocess.STDOUT,timeout=900)
        dump(out/f'runY{seed}.json',dict(status=p.returncode,seed=seed))
        if p.returncode:return 'refine failed'
    if data(out/'input.json').get('co_plan'):
        from co_plan import negotiate
        negotiate(out,seed,tag)
    run('labels.py','Y'+str(seed),tag)
    run('make.py',tag)
    if data(out/'input.json').get('guidance'):
        run(str(HERE/'pour_cover.py'),out.name,tag)
    if aware and 'electrical' in data(out/'input.json'):
        run(str(HERE/'finish.py'),out.name,tag,'modules','--select')
    elif aware:
        run(str(HERE/'finish.py'),out.name,tag,'tangent','--select')
    if 'electrical' in data(out/'input.json'):
        from electrical import gate
        gate(out,out/tag/'pcb/PCB.epcb2',out/(tag+'-electrical.json'))
    return 'built'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch')
    parser.add_argument('--placement',help='native-reopened B10 layout batch under LQ14F, e.g. regions03')
    parser.add_argument('--continue-grid',help='recount and renegotiate a failed 160-pass placement run')
    parser.add_argument('--congestion-ramp',type=int,help='electrical negotiation price increment after turn 25 (1..50, default 4)')
    parser.add_argument('--co-plan',choices=['early','staged'],help='preplan modules and negotiate from turn one or after a shared control')
    parser.add_argument('--module-contract',type=Path,help='require matching pre-placement modules')
    parser.add_argument('--electrical',type=Path,help='v1 crystal constraint profile')
    parser.add_argument('--crystal-fence',type=Path,help='reserve bottom reference lanes for fence synthesis')
    parser.add_argument('--seeds',nargs='+',type=int,default=[101,102,103])
    parser.add_argument('--via-cost',type=int,default=1640,help='negotiated signal transition cost')
    parser.add_argument('--return-aware',action='store_true',help='compare ground maps and build tangent corners')
    parser.add_argument('--joint-early',action='store_true',help='also steer the initial negotiated search (experimental)')
    parser.add_argument('--joint',action='store_true',help='simultaneous corridors, heading and bus lane negotiation')
    parser.add_argument('--channels',action='store_true',help='experimental global channel guidance for refinement')
    parser.add_argument('--prepare-only',action='store_true')
    parser.add_argument('--unguided',action='store_true',help='retain the pre-guidance control')
    args=parser.parse_args()
    checked(__debug__ and re.fullmatch('[a-zA-Z0-9_-]+',args.batch) and all(1<=s<2**31 for s in args.seeds) and len(set(args.seeds))==len(args.seeds),'bad parameters')
    target=HOME/args.batch
    checked(100<=args.via_cost<=5000,'via cost')
    checked(not(args.unguided and (args.channels or args.joint or args.joint_early or args.return_aware)),'channels require guided routing')
    prepare(target,not args.unguided,args.channels,args.joint,args.joint_early,args.return_aware,args.electrical,args.co_plan,args.module_contract,args.placement,args.congestion_ramp,args.crystal_fence)
    if data(target/'input.json').get('single_pass'):
        checked(len(args.seeds)==1, 'single pass forbids restarts')
    if args.continue_grid:
        checked(args.placement and re.fullmatch('[a-zA-Z0-9_-]+',args.continue_grid)
                and len(args.seeds)==1,'use one rejected placement seed')
        continue_grid(target,args.continue_grid,args.seeds[0],args.via_cost)
    if not args.prepare_only:
        compile_grid(target)
        with ThreadPoolExecutor(3) as pool:
            work={seed:pool.submit(route,target,seed,args.via_cost) for seed in args.seeds}
            built=[]
            for seed,task in work.items():
                try:
                    status=task.result()
                    if status=='built':built.append(seed)
                    print(seed,status,flush=True)
                except Exception as e:print(seed,'incomplete',e,flush=True)
            checked(built and (not args.return_aware or len(built)==len(args.seeds)),'incomplete route set')
