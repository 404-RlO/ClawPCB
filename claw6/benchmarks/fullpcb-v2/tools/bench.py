"""Offline fullpcb-v2 reader. Reference packages never enter design directories."""
from pathlib import Path
import json,zipfile,sys,hashlib,shutil,subprocess,os,tempfile,re,collections
ROOT=Path(__file__).resolve().parents[1]
def load(f):return json.loads(f.read_bytes().decode('utf-8-sig'))
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def need(ok,msg):
 if not ok:raise ValueError(msg)
def packet(r):
 need(r['reference_air']==r['refill'][1]==r['reopen'][1]==0,'reference has airwires')
 p=ROOT/r['file'];need(digest(p)==r['sha256'],'input hash')
 return p
def verify():
 need(digest(ROOT/'manifest.json')==(ROOT/'SHA256.txt').read_text().split()[0],'manifest hash')
 manifest=load(ROOT/'manifest.json')
 need(len({r['signature'] for r in manifest['cases']})==len(manifest['cases']),'duplicate circuit')
 for n,h in manifest['files'].items():need(digest(ROOT/n)==h,'file digest '+n)
 need({p.stem for p in (ROOT/'blind/dev').glob('*.zip')}=={r['id'] for r in manifest['cases']},'stale or missing packet')
 for r in manifest['cases']:
  with zipfile.ZipFile(ROOT/'private/dev'/(r['id']+'.zip')) as ref:
   for stage in ('refill','reopen'):
    report=json.loads(ref.read(stage+'.json'))
    need(report['unconnected_items']==[] and not any(q['key']=='unconnected_items' for q in report.get('ignored_checks',[])),'reference connectivity '+r['id'])
  with zipfile.ZipFile(packet(r)) as z:
   names=z.namelist()
   need(len(names)==len(set(names)) and not z.testzip(),'bad zip')
   t=json.loads(z.read('task.json'));need(t['id']==r['id'] and t['movable']>0,'task')
   need(len(t['parts'])==t['movable']+t['fixed'],'inventory')
   need(all(n in names for n in [t['project'],t['schematic'],t['pcb'],'bom.csv','TASK.md']),'missing file')
   need(all(n in ('bom.csv','TASK.md','task.json') or n.endswith(('.kicad_sch','.kicad_pro','.kicad_pcb','.kicad_dru')) for n in names),'unexpected payload')
   need(sum(n.endswith('.kicad_pcb') for n in names)==1,'unexpected board')
   need(not re.search(rb'(?m)^\s*\((?:segment|via|filled_polygon|fill_segments)\s|^\t\(arc\s',z.read(t['pcb'])),'copper')
   need(r['air']>0 and r['split']=='dev' and t['movable']==r['movable'] and t['layers']==r['layers'],'bad input')
   need(r['tier'] in ('core','extension','review','repair') and r['file']=='blind/dev/'+r['id']+'.zip','tier/path')
   need(r['tier']=='repair' or not any(r['refill'][:2]+r['reopen'][:2]),'wrong baseline')
   need(r['tier']!='extension' or not r['erc'],'extension')
   need(r['allpins'] and r['multi'] and r['sheets']==sum(n.endswith('.kicad_sch') for n in names),'schematic')
   need(all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in names),'unsafe path')
   if r['tier']=='core':need(r['erc']==r['parity']==0 and not r['waivers'] and not r['converted'] and r['layers'] in (2,4),'core baseline')
 need(len(manifest['cases'])==len(set(r['id'] for r in manifest['cases']))>0,'count')
 print('PASS',len(manifest['cases']),'cases,',len(manifest['files']),'file hashes')
def export_case(r,d):
 need(not d.exists(),'use a new output directory')
 with zipfile.ZipFile(packet(r)) as z:
  need(all((d/n).resolve().is_relative_to(d.resolve()) for n in z.namelist()),'unsafe path')
  d.mkdir(parents=True);z.extractall(d)
def invoke(argv,cwd):
 p=subprocess.run([str(x) for x in argv],cwd=cwd,capture_output=True,timeout=300)
 need(not p.returncode,'tool failed '+p.stderr.decode(errors='replace')[-550:])
def check(r,candidate,out):
 need(candidate.is_file() and candidate.suffix=='.kicad_pcb','submit a PCB')
 need(not out.exists(),'use a new evidence directory')
 k=Path(os.getenv('KICAD_BIN',ROOT.parents[2]/'claw5/.local/kicad/bin'))
 need((k/'kicad-cli.exe').exists(),'set KICAD_BIN')
 out.mkdir(parents=True);d=out/'input';export_case(r,d);t=load(d/'task.json')
 work=out/'review';shutil.copytree(d,work)
 pcb=work/t['pcb'];shutil.copyfile(candidate,pcb)
 invoke([k/'python.exe','-B',ROOT/'tools/geometry.py',d/t['pcb'],pcb,d/'task.json',out/'geometry.json'],work)
 geo=load(out/'geometry.json');res={'id':r['id'],'tier':r['tier'],'candidate':digest(candidate),'input':r['sha256'],'geometry_issues':len(geo['issues']),'erc_baseline':r['erc'],'parity_baseline':r['parity']}
 for phase,option in [('refill',['--refill-zones','--save-board']),('reopen',[])]:
  dst=out/(phase+'.json')
  invoke([k/'kicad-cli.exe','pcb','drc','--format','json','--schematic-parity',*option,'-o',dst,pcb.name],work)
  report=load(dst);res[phase]=dict(air=len(report['unconnected_items']),errors=sum(x['severity']=='error' for x in report['violations']),warnings=sum(x['severity']=='warning' for x in report['violations']),parity=len(report['schematic_parity']))
 res['checked_board']=digest(pcb)
 res['connectivity']=all(res[s]['air']==0 for s in ('refill','reopen'))
 res['core_precheck']=r['tier']=='core' and res['connectivity'] and not geo['issues'] and all(res[s]['errors']==res[s]['parity']==0 for s in ('refill','reopen'))
 res['production_release']=False
 (out/'result.json').write_text(json.dumps(res,indent=2),encoding='utf8')
 print(json.dumps(res,indent=2))
def main():
 args=sys.argv[1:]
 if args==['verify']:return verify()
 if len(args) in (3,4):
  r=next((x for x in load(ROOT/'manifest.json')['cases'] if x['split']=='dev' and x['id']==args[1]),None)
  need(r,'unknown or reserved task')
  if args[0]=='export' and len(args)==3:return export_case(r,Path(args[2]).resolve())
  if args[0]=='check' and len(args)==4:return check(r,Path(args[2]).resolve(),Path(args[3]).resolve())
 raise SystemExit('verify | export DEV_ID NEW_DIR | check DEV_ID CANDIDATE.kicad_pcb NEW_DIR')
if __name__=='__main__':main()

