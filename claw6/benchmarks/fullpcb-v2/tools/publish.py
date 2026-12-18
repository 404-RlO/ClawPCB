"""Publish only validated dev packets. Run after all collectors have stopped."""
from collect import *
import zipfile,io,html
V1=B.parent/'fullpcb-v1'
reg={x['id']:x for x in load(A/'registry.json').values()}
license_map=load(A/'usb/licenses.json')
labels={r[0]:r for r in list(csv.reader((S/'labels-v1/labels.csv').open(encoding='utf-8-sig')))[1:] if r[9]=='开发'}
orig=load(V1/'manifest.json')['cases']
seen={}
for r in orig:
 if r['split']=='dev':
  req(r['reference_air']==0,'v1 reference air '+r['id'])
  with zipfile.ZipFile(V1/r['file']) as z:seen[sig(circuit(json.loads(z.read('task.json'))))]=r['id']
tiernames={'core':'核心','extension':'扩展','review':'待复核','repair':'参考板修复诊断'}
def archive(p,files):
 p.parent.mkdir(exist_ok=True,parents=True)
 with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED) as z:
  for name,f in sorted(files.items()):
   info=zipfile.ZipInfo(name)
   z.writestr(info,f.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
def csvfile(name,headers,data):
 with (B/name).open('w',encoding='utf-8-sig',newline='') as fp:
  writer=csv.writer(fp);writer.writerow(headers);writer.writerows(data)
def tier(s):
 if s['refill'][0] or s['reopen'][0]:return 'repair'
 if s['erc'] or s.get('converted') or s.get('waivers') or s.get('extra_layers'):return 'review'
 return 'extension' if s['reopen'][2] or s['refill'][2] else 'core'
def rank(pair):
 i,s=pair
 return (list(tiernames).index(tier(s)),i.startswith('N'),s['erc'],s['reopen'][2],i)
def prio(t):
 # Coarse workload estimate, separate from PCB quality and runtime dispatch.
 n=sum(len(f['pads']) for f in t['parts'])
 return 1+sum(n>=lim for lim in [40,100,220,450])
def row(i,s):
 v=B/'vault/dev'/i;w=B/'work/dev'/i;meta=reg[i];x=meta['record'];p=load(v/'pairing.json')
 t=load(w/'task.json')
 req(p['sha']==sha(Path(x['dir'])/x['pcb'])==sha(v/'original'/p['pcb']) and (not x.get('sha') or x['sha']==p['sha']),i+' hash')
 req(t['id']==i and s['signature']==sig(circuit(t)) and s['allpins'] and s['multi'],i+' nets')
 req(sha(w/t['pcb'])==load(v/'blank-check.json')['sha256'] and not load(v/'geometry.json')['issues'],i+' geometry')
 req(nets(v/'blank.xml')==nets(v/'net.xml'),i+' xml')
 for check in ['refill','reopen','blank']:
  dr=load(v/(check+'.json'))
  counts=[sum(q['severity']=='error' for q in dr['violations']),len(dr['unconnected_items']),len(dr['schematic_parity'])]
  req(counts==s[check],i+' '+check+' counts')
 req(s['blank'][1]>0 and s['blank'][0]==0,i+' blank')
 req(sha(B/'tmp/dev'/i/t['pcb'])==load(v/'baseline.json')['normalized'],i+' normalized')
 for sch in (v/'original').rglob('*.kicad_sch'):req(sha(sch)==sha(w/sch.relative_to(v/'original')),i+' sheet')
 req(p['pages']==len(list(w.rglob('*.kicad_sch'))),i+' pages')
 lic=license_map.get(x['repo'],x['license'])
 root=Path(x['dir'])
 refs={f.relative_to(v).as_posix():f for f in v.rglob('*') if f.is_file() and f.name!='provenance.json' and not f.name.endswith('.tmp')}
 for f in root.iterdir():
  if f.is_file() and (re.match('(?i)licen[cs]e|copying|source.json|retrieval.json|notice|conversion.json',f.name) or f.suffix in ('.sch','.lib')):refs['source/'+f.name]=f
 path=x.get('path',x.get('source',x['pcb']))
 if x.get('url') and '/blob/' in x['url']:path=x['url'].split('/blob/',1)[1].partition('/')[2]
 source=dict(repo=x['repo'],commit=x['commit'],path=path,license=lic,pcb_sha256=p['sha'],origin=meta['origin'],conversion=x.get('conversion',''),files={n:sha(f) for n,f in refs.items()})
 save(v/'provenance.json',source);refs['provenance.json']=v/'provenance.json'
 ar=B/'private/dev'/(i+'.zip')
 archive(ar,{n:f for n,f in refs.items() if not n.endswith('.tmp')})
 dest=B/'blind/dev'/(i+'.zip')
 files={f.relative_to(w).as_posix():f for f in w.rglob('*') if f.is_file() and (f.suffix in ('.kicad_sch','.kicad_dru','.kicad_pro','.kicad_pcb') or f.name in ('bom.csv','task.json'))}
 archive(dest,{**files,'TASK.md':B/'TASK.md'})
 old=labels.get(i)
 return dict(id=i,split='dev',tier=tier(s),level=int(old[2]) if old else prio(t),title=old[1] if old else Path(x['pcb']).stem,history='旧图转译' if s.get('converted') else '原库补图' if old else '新来源',layers=t['layers'],parts=len(t['parts']),fixed=t['fixed'],movable=t['movable'],pads=sum(len(a['pads']) for a in t['parts']),air=s['blank'][1],reference_air=s['reopen'][1],reference_errors=s['reopen'][0],erc=s['erc'],parity=s['reopen'][2],sheets=p['pages'],file=dest.relative_to(B).as_posix(),sha256=sha(dest),license=lic,warnings=s['fonts'],waivers=s['waivers'],converted=s['converted'],family=repo(x['repo']),signature=s['signature'],**{k:s[k] for k in ('multi','allpins','refill','reopen')})
req(len(labels)==145 and len(reg)==len(load(A/'registry.json')), 'records')
stats={i:load(B/'vault/dev'/i/'status.json') for i in reg}
rows=[];decisions={}
reserved=forbidden()
for i,m in reg.items():
 x=m['record'];req(i in labels if not i.startswith('N') else repo(x['repo']) not in reserved, 'split '+i)
 raw=load(A/'pins'/(i+'.json'))
 req(raw['sha']==sha(Path(x['dir'])/x['pcb']),i+' raw board')
 v=B/'vault/dev'/i
 if stats[i].get('net'):
  g=nets(v/'net.xml')
  same=(sig(g)==raw['signature'])
  allpins=hashlib.sha256(json.dumps(sorted(set(sum(g,[])))).encode()).hexdigest()==raw['pins']
  if 'multi' in stats[i] and (stats[i]['multi'],stats[i]['allpins'])!=(same,allpins):
   stats[i]['status']='normalized mismatch'
  stats[i].update(multi=same,allpins=allpins)
  if stats[i]['status']=='ok':req(same and allpins,'input mismatch '+i)
  save(v/'raw-check.json',dict(**raw,multi=same,allpins=allpins))
 if x.get('sha'):req(x['sha']==sha(Path(x['dir'])/x['pcb']),'old hash '+i)
 if x.get('conversion'):
  root=Path(x['dir']);cv=load(root/'conversion.json');req(all(sha(root/n)==cv['sha256'][n] for n in (x['pcb'],x['sch'])),'conversion hash '+i)
for i,s in stats.items():
 s['converted']=bool(reg[i]['record'].get('conversion'))
 if s['status']=='ok':
  # Only the finished reference must have zero airwires. The blank requires them.
  if s['refill'][1] or s['reopen'][1]:
   s['status']='reference air'
   decisions[i]='参考板有飞线，已排除'
   continue
  w=B/'work/dev'/i
  cfg=load(next(w.glob('*.kicad_pro')))
  r=load(B/'vault/dev'/i/'reopen.json')
  s['waivers']=bool(cfg.get('board',{}).get('design_settings',{}).get('drc_exclusions') or any(e['severity']=='exclusion' for e in r['violations']) or any(a['key'] in ('unconnected_items','clearance','shorting_items') for a in r['ignored_checks']))
  s['extra_layers']=load(w/'task.json')['layers'] not in (2,4)
for i,s in sorted([(i,s) for i,s in stats.items() if s['status']=='ok'],key=rank):
 if s['signature'] in seen:
  decisions[i]='电路重复 '+seen[s['signature']];continue
 x=reg[i]['record']
 if license_map.get(x['repo'],x['license']) in ['NOASSERTION','unknown','']:decisions[i]='许可待核';continue
 if i.startswith('N') and not load(B/'vault/dev'/i/'geometry.json')['tracks_vias_arcs']:decisions[i]='无已布线参考';continue
 r=row(i,s);rows.append(r);seen[s['signature']]=i;decisions[i]=tiernames[r['tier']]
for r in rows:r['same_repo']=','.join(q['id'] for q in rows if q['family']==r['family'] and q!=r)
fields='id title history tier level layers parts movable pads sheets air reference_air reference_errors erc parity same_repo license file sha256'.split()
heads='题号 工程 来源 分组 难度 铜层 封装 待摆 焊盘 图纸文件 空板飞线 参考飞线 参考DRC错误 ERC错误 图板一致性项 同仓其他题 许可记录 盲包 输入SHA256'.split()
def display(r):return [tiernames[r[k]] if k=='tier' else r[k] for k in fields]
v1=[dict(r,history='原库v1',file='../fullpcb-v1/'+r['file']) for r in orig if r['split']=='dev']
csvfile('development.csv',heads,map(display,rows))
csvfile('all-dev.csv',heads,map(display,v1+rows))
def why(i):
 if i in decisions:return decisions[i]
 st=stats[i]['status']
 if 'non-rule local zone' in st:return '封装内有局部铜区'
 if 'timed out' in st:return '原生检查超时'
 if 'assert movable' in st:return '无可移动器件'
 return {'normalized mismatch':'原板与转换版网络核对结果不同','net groups differ':'多端网络差异','single pin differences':'单端引脚差异','blank errors':'空板原生DRC错误','missing project':'缺工程规则','parity changed':'空板一致性变化','no airwires':'无飞线','geometry':'几何验证失败'}.get(st,'工具或输入异常，见原始记录')
csvfile('private/audit.csv','题号 来源仓库 提交 结论 非空网表 多端相符 引脚相符 参考复开 空板 来源目录'.split(),([i,m['record']['repo'],m['record']['commit'],why(i),*[stats[i].get(k,'') for k in ('net','multi','allpins','reopen','blank')],m['origin']] for i,m in sorted(reg.items())))
legacy={r[0]:r[2] for r in list(csv.reader((A/'legacy/index.csv').open(encoding='utf-8-sig')))[1:]}
gap={x['id']:x['reason'] for x in load(A/'old/gaps.json')}
def status(i):
 if i in stats:return ('旧图转译，' if stats[i].get('converted') else '')+why(i)
 if i in legacy:return legacy[i]+'（非 KiCad）'
 if i in gap:return gap[i]
 return '已收录 v1'
csvfile('original-dev.csv',['题号','工程','原理图及入库情况'],([i,r[1],status(i)] for i,r in labels.items()))
# Link rejected pairs in a controller-only inventory, never in the public inputs.
def sourceinfo(i,m):
 x=m['record'];d=Path(x['dir']);v=B/'vault/dev'/i
 sch=d/x['sch'];pcb=d/x['pcb']
 detail=''
 if stats[i]['status']=='blank errors':
  detail=' '.join(f'{k}×{n}' for k,n in collections.Counter(e['type'] for e in load(v/'blank.json')['violations'] if e['severity']=='error').items())
 return [i,why(i),detail,repo(x['repo']),x['commit'],license_map.get(x['repo'],x['license']),os.path.relpath(sch,B/'private'),sha(sch),os.path.relpath(pcb,B/'private'),sha(pcb),stats[i].get('signature','')]
csvfile('private/sources.csv','题号 状态 空板错误 仓库 提交 许可 原理图 原理图SHA256 PCB PCBSHA256 多端分组指纹'.split(),(sourceinfo(i,m) for i,m in sorted(reg.items())))
schematics=[]
for i,s in sorted(stats.items()):
 if not (s.get('multi') and s.get('allpins')):continue
 v=B/'vault/dev'/i;org=v/'original';x=reg[i]['record']
 paths={p.relative_to(org).as_posix():p for p in org.rglob('*.kicad_sch')}
 root=Path(x['dir'])
 for f in root.iterdir():
  if f.is_file() and re.match(r'(?i)licen[cs]e|copying|notice',f.name):paths['credits/'+f.name]=f
 title=labels[i][1] if i in labels else Path(x['sch']).stem
 record=dict(id=i,repo=x['repo'],commit=x['commit'],license=license_map.get(x['repo'],x['license']),schematic=load(v/'pairing.json')['sch'],conversion=x.get('conversion',''),sha256={n:sha(f) for n,f in paths.items()})
 save(v/'drawing-source.tmp',record)
 dest=B/'schematics/dev'/(i+'.zip')
 archive(dest,{**paths,'source.json':v/'drawing-source.tmp'})
 schematics.append([i,title,why(i),record['schematic'],sum(n.endswith('.kicad_sch') for n in paths),record['license'],dest.relative_to(B).as_posix(),sha(dest)])
csvfile('schematics.csv','题号 工程 入库情况 根图 图纸文件 许可 查图包 SHA256'.split(),schematics)
summary={k:dict(collections.Counter(r['tier'] for r in part)) for k,part in [('v1',v1),('v2',rows),('added',[r for r in rows if r['id'].startswith('N')]),('restored',[r for r in rows if not r['id'].startswith('N')]),('total',v1+rows)]}
save(B/'summary.json',summary)
files=[B/f for f in ['TASK.md','all-dev.csv','development.csv','original-dev.csv','summary.json','private/audit.csv','private/sources.csv']]+list((B/'tools').glob('*.py'))+[B/r['file'] for r in rows]+[B/'private/dev'/(r['id']+'.zip') for r in rows]
files+=[B/'schematics.csv']+[B/r[-2] for r in schematics]
save(B/'manifest.json',dict(version='fullpcb-v2',kicad='10.0.8',cases=rows,files={p.relative_to(B).as_posix():sha(p) for p in files}))
(B/'SHA256.txt').write_text(sha(B/'manifest.json')+'  manifest.json\n','utf8')
print(summary,len(labels),len(stats),len(rows),len(set(r['family'] for r in rows)))
