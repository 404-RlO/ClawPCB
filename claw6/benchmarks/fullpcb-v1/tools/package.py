from pathlib import Path
import json,sys,shutil,csv,hashlib,zipfile,collections,html
base=Path(__file__).resolve().parents[1]
out=base/'release'
out.mkdir(exist_ok=True)
def load(p):return json.loads(p.read_bytes().decode('utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,text):p.parent.mkdir(exist_ok=True,parents=True);p.write_text(text,encoding='utf8')
def archive(p,files,extra={}):
 p.parent.mkdir(parents=True,exist_ok=True)
 with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
  for n,f in sorted(files.items()):z.write(f,n)
  for n,text in extra.items():z.writestr(n,text)
 with zipfile.ZipFile(p) as z:assert not z.testzip()
for n in ['bench.py','geometry.py','template.py','prepare.py','build.py','package.py']:
 p=out/'tools'/n;p.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(base/'tools'/n,p)
for n in ['README.md','TASK.md']:shutil.copyfile(base/n,out/n)
task=(base/'TASK.md').read_text(encoding='utf-8-sig')
rows=[];excluded={};families=collections.defaultdict(list)
for f in sorted((base/'vault').glob('*/*/pairing.json')):
 v=f.parent;x=load(f);i=x['id'];s=x['split'];d=base/'work'/s/i
 assert sha(v/'original'/x['pcb'])==x['sha']
 reason='历史参考质量标签冲突' if x['quality']!='零错参考' else ('原器件全部固定，无法考查布局' if not (v/'intake.json').exists() else '')
 ar=out/'private'/('quarantine' if reason else s)/(i+'.zip')
 archive(ar,{p.relative_to(v).as_posix():p for p in v.rglob('*') if p.is_file() and p.name!='build-failure.json'},({'first-attempt.json':(v/'build-failure.json').read_text(encoding='utf8')} if (v/'build-failure.json').exists() else {}))
 if reason:
  excluded[i]=reason;continue
 intake=load(v/'intake.json');ref=load(v/'baseline.json');g=load(v/'ref-geometry.json')
 assert all(a[:2]==[0,0] for a in ref.values() if isinstance(a,list)) and not g['issues']
 assert intake['air']>0 and not intake['errors'] and intake['parityEqual'] and intake['netlistEqual']
 t=load(d/'task.json');assert sha(d/t['pcb'])==load(v/'blank-check.json')['sha256']
 tier='core' if x['strict'] else ('extension' if not x['erc'] else 'review')
 files={p.relative_to(d).as_posix():p for p in d.rglob('*') if p.is_file() and (p.suffix in ['.kicad_sch','.kicad_pro','.kicad_pcb','.kicad_dru'] or p.name in ['bom.csv','task.json'])}
 for n,p in files.items():
  if p.suffix in ('.kicad_sch','.kicad_dru'):assert sha(p)==sha(v/'original'/n)
 cfg=load(d/t['project']);orig=load(v/'original'/t['project'])
 assert all(cfg.get(a)==orig.get(a) for a in ['net_settings','erc']) and cfg['board']['design_settings']==orig['board']['design_settings']
 dest=out/('blind/dev' if s=='dev' else 'sealed/heldout')/(i+'.zip')
 archive(dest,files,{'TASK.md':task})
 row=dict(id=i,split=s,tier=tier,level=x['level'],history=x['history'],title=x['title'],layers=t['layers'],parts=len(t['parts']),fixed=t['fixed'],movable=t['movable'],pads=sum(len(a['pads']) for a in t['parts']),air=intake['air'],reference_air=ref['reopen'][1],reference_errors=ref['reopen'][0],erc=x['erc'],parity=x['parity'],sheets=x['sheets'],file=dest.relative_to(out).as_posix(),sha256=sha(dest),license=x['licence'],warnings=bool((v/'fonts.json').exists() and load(v/'fonts.json')))
 rows.append(row)
 families[load(v/'SOURCE.json')['repo']].append(row)
for family in families.values():
 assert len(set(x['split'] for x in family))==1
 for r in family:r['same_repo']=','.join(x['id'] for x in family if x!=r)
assert len(rows)==49 and len(excluded)==2
tierName={'core':'核心','extension':'扩展','review':'待复核'}
fields={'id':'题号','title':'工程','tier':'质量分组','level':'原布线难度','layers':'铜层','parts':'封装数','fixed':'固定','movable':'待摆放','pads':'焊盘数','air':'空板飞线','reference_air':'参考飞线','reference_errors':'参考DRC错误','erc':'ERC错误','parity':'图板一致性报告项','sheets':'图纸页数','history':'历史记录提示','same_repo':'同仓库题号','license':'来源许可','file':'盲输入','sha256':'输入SHA256'}
dev=sorted([r for r in rows if r['split']=='dev'],key=lambda r:(r['tier'],r['level'],r['id']))
with open(out/'development.csv','w',encoding='utf-8-sig',newline='') as fp:
 w=csv.writer(fp);w.writerow(fields.values())
 for r in dev:w.writerow([tierName[r[k]] if k=='tier' else r[k] for k in fields])
with open(out/'private'/'inventory.csv','w',encoding='utf-8-sig',newline='') as fp:
 w=csv.writer(fp);w.writerow(['原题号','分组','原难度','处置','说明'])
 for s in ['dev','heldout','practice']:
  for x in load(Path(sys.argv[1])/(s+'.json')):
   a=next((q for q in rows if q['id']==x['id']),None)
   w.writerow([x['id'],s,x['level'],tierName[a['tier']] if a else '未纳入',excluded.get(x['id'],x['note'] if a else x['status']+'。'+x['note'])])
page="""<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Claw6 | 整板设计测试集</title><style>
body{font:15px/1.65 "Microsoft YaHei",sans-serif;color:#182c38;background:#f3f6f6;margin:auto;max-width:1160px;padding:32px 4%}h1{font-size:32px;margin:3px 0 12px}small{color:#49707a;letter-spacing:1px}section{background:white;border:1px solid #d9e4e6;padding:14px 22px;margin:20px 0;border-radius:10px;overflow:auto}a{color:#066761;text-decoration:underline;text-underline-offset:3px}th,td{white-space:nowrap;text-align:left;padding:9px;border-bottom:1px solid #e5eeee}th{background:#ecf4f4}table{border-collapse:collapse;width:100%;font-size:14px}td:nth-child(3){white-space:normal;min-width:145px}summary{font-size:18px;font-weight:600;cursor:pointer;margin:9px 0}p{max-width:980px}.tip{color:#755123}b{color:#076f65}footer{font-size:14px;color:#5b7178}</style>
<small>CLAW6　 /　 FULLPCB V1　 /　 2026-12-17</small>
<h1>从原理图到整板设计</h1><p>49 个工程，含 39 个开发题和 10 个隔离保留题。39 块双层板，10 块四层板。难度沿用原布线标签，尚未按整板设计重新标定。</p>
<p><a href="README.md">使用与验收说明</a>　<a href="development.csv">开发清单 CSV</a>　<a href="TASK.md">设计任务书</a></p>
<section><b>正式成绩只统计核心组</b><p>开发题覆盖 1 至 5 级。每道题含原理图、封装、网络、板框、规则、BOM 和待布局 PCB。下载题号对应的压缩包，在新目录开展设计。仅给设计者发当题输入。保留题和成品参考不在此页展示。</p><p>核心题中 P219 和 P181 在已核对的 Claw6 批次中未见使用。P096 已在 study 系列中出现。K01、K02、K10 有早期记录。原理图、封装、生产能力及实物功能仍需工程复核。</p></section>"""
for tier,desc in [('core','图板一致性零项，ERC 零错误。可用于主指标。'),('extension','ERC 零错误，存在字段、网络命名、封装等一致性报告项。先核对差异，单列成绩。'),('review','原理图有 ERC 错误。仅供诊断，暂缓计分。')]:
 sub=[r for r in dev if r['tier']==tier];page+='<section><details '+('open' if tier=='core' else '')+'><summary>'+tierName[tier]+'组 · '+str(len(sub))+' 道开发题</summary><p>'+desc+'</p><table><tr>'+''.join('<th>'+v+'</th>' for v in ['下载','难度','工程','铜层','待摆 / 总数','空板飞线','ERC 错误','一致性项','历史提示'])+'</tr>'
 for r in sub:
  page+='<tr><td><a href="'+r['file']+'">'+r['id']+'</a></td>'+''.join('<td>'+html.escape(str(t))+'</td>' for t in [r['level'],r['title'],r['layers'],str(r['movable'])+' / '+str(r['parts']),r['air'],r['erc'],r['parity'],r['history']])+'</tr>'
 page+='</table></details></section>'
page+='<footer>全部纳入题的参考板均已补铜、保存、复开并确认零飞线和零 DRC 错误。未进行新设计、CAM、3D 装配或实物验证。</footer></html>'
write(out/'index.html',page)
manifest=dict(version='fullpcb-v1',kicad='10.0.8',cases=rows,files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and p.name not in ['manifest.json','SHA256.txt']})
write(out/'manifest.json',json.dumps(manifest,indent=2,ensure_ascii=False))
write(out/'SHA256.txt',sha(out/'manifest.json')+'  manifest.json\n')
print(collections.Counter((r['tier'],r['split']) for r in rows),len(manifest['files']))
