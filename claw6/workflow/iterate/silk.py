"""Run once per consecutive label-only round from the immediately preceding verified candidate.
Never searches for positions. Validate the reopened board, refill, Gerber, drill and complete connectivity."""
import shutil,os,sys,hashlib,subprocess,json,re,collections
from pathlib import Path
here=Path(__file__).resolve().parent
base=Path(os.environ.get('CLAW5_HOME',here.parents[2]/'claw5')).resolve()
def read(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
def sha(f):return hashlib.sha256(Path(f).read_bytes()).hexdigest()
def write(f,o):
 with Path(f).open('x',encoding='utf8') as h:json.dump(o,h,indent=2,ensure_ascii=False)
kpy=Path(os.environ.get('KICAD_PYTHON',base/'.local/kicad/bin/python.exe'))
cli=Path(os.environ.get('KICAD_CLI',base/'.local/kicad/bin/kicad-cli.exe'))
work,src,folder=map(lambda v:Path(v).resolve(),sys.argv[1:4])
dest=folder/'grade'
candidate=dest/'candidate'
name=read(work/'case.json')['case']
def command(*args):
 p=subprocess.run(args,cwd=work,env={**os.environ,'CLAW5_HOME':str(base),'KICAD_CLI':str(cli),'KICAD_PYTHON':str(kpy),'PYTHONUTF8':'1'},capture_output=True,timeout=160)
 if p.returncode:raise Exception(p.stdout.decode('utf8','replace')[-1500:]+p.stderr.decode('utf8','replace')[-1700:])
s=read(work/'score.json')
assert s['pcb']==sha(work/'grade01/candidate/board.kicad_pcb')
moves=folder/'moves.json'
assert read(moves) and set(read(moves))<=set(read(folder/'labels.json'))
dest.mkdir();candidate.mkdir()
shutil.copyfile(moves,candidate/'moves.json')
for suffix in ('pro','dru'):
 f=src/('board.kicad_'+suffix)
 if f.exists():shutil.copyfile(f,candidate/f.name)
command(kpy,'-B',here/'labels.py',src,candidate)
pcb=candidate/'board.kicad_pcb'
data=dict(case=name,base=sha(src/'board.kicad_pcb'),board=sha(pcb),moves=sha(moves),texts=len(read(moves)),rules=sha(candidate/'board.kicad_pro'))
assert data['rules']==read(work/'first/input/task.json')['source']['board.kicad_pro']
for test,opts in [('refill',['--refill-zones']),('reopen',[])]:
 f=candidate/(test+'.json')
 command(cli,'pcb','drc','--format','json','--severity-all','--all-track-errors',*opts,'-o',f,pcb)
 r=read(f)
 assert not any(x['key']=='unconnected_items' for x in r['ignored_checks'])
 data[test]=dict(errors=sum(x['severity']=='error' for x in r['violations']),opens=len(r['unconnected_items']),parity=len(r['schematic_parity']),excluded=sum(x['severity']=='exclusion' for x in r['violations']),warnings=dict(collections.Counter(x['type'] for x in r['violations'] if x['severity']=='warning')),sha=sha(f))
 assert sha(pcb)==data['board']
command(sys.executable,'-B',work/'../../adapter/grade.py',dest,'measure','cam')
v=read(dest/'verified.json');q=read(dest/'cam/cam.json');g=read(dest/'connectivity.json')
assert v['pcb']==q['source']==data['board']
assert v['probes']==read(work/'grade01/verified.json')['probes']
data['cam']={k:q[k] for k in s['cam'] if k!='sha256'}
data['cam_sha']=sha(dest/'cam/cam.json');data['complete']=g['unconnected']
assert all(s['cam'][k]==a for k,a in data['cam'].items())
assert g==s['metrics']
def stream(f):
 lines=Path(f).read_bytes().splitlines()
 return hashlib.sha256(b'\n'.join(z for z in lines if not z.startswith((b'%TF.CreationDate,',b'G04 Created by KiCad',b'; DRILL file KiCad',b'; #@! TF.CreationDate,')))).hexdigest()
data['streams']={}
for f in ['board-F_Cu.gbr','board-B_Cu.gbr','board-F_Mask.gbr','board-B_Mask.gbr','board-Edge_Cuts.gbr','board-PTH.drl','board-NPTH.drl']:
 old=work/'grade01/cam'/f;new=dest/'cam'/f
 if not old.exists() and not new.exists():continue
 data['streams'][f]=[stream(old),stream(new)]
data['unchanged']=all(a==b for a,b in data['streams'].values())
assert sha(pcb)==data['board'] and data['base']==sha(src/'board.kicad_pcb')
print(name,'geometry',data['unchanged'],'reopen',data['reopen'],flush=True)
write(dest/'result.json',data)

assert data['unchanged']
