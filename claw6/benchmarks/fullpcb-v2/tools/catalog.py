"""Local index. No network requests or private reference URLs."""
from collect import *
from html import escape
import zipfile
sys.path.insert(0,str(B.parents[1]/'workflow/vision'))
from dispatch import select
v1=B.parent/'fullpcb-v1'
rows=[]
for root in [B,v1]:
 for r in load(root/'manifest.json')['cases']:
  if r['split']!='dev':continue
  with zipfile.ZipFile(root/r['file']) as z:
   plan=select(json.loads(z.read('task.json')))['suggested']
  rows.append(dict(r,plan=plan,src='原库 v1' if root==v1 else r['history'],href=('../fullpcb-v1/' if root==v1 else '')+r['file']))
tier={'core':'核心','extension':'扩展','review':'待复核','repair':'参考板修复诊断'}
def esc(x):return escape(str(x))
def cells(r):
 vals=[r['src'],tier[r['tier']],r['title'],r['level'],r['layers'],r['movable'],r['pads'],r['sheets'],r['plan'],r['erc'],r['parity'],r['reference_errors'],r['reference_air']]
 return '<tr data-t="'+r['tier']+'" data-s="'+esc(r['src'])+'"><td><a href="'+esc(r['href'])+'">'+r['id']+'</a></td>'+''.join('<td>'+esc(x)+'</td>' for x in vals)+'</tr>'
def options(names):return ''.join('<option value="'+esc(k)+'">'+esc(v)+'</option>' for k,v in names.items())
count=collections.Counter(r['tier'] for r in rows)
page="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Claw6 整板开发题库</title>
<style>*{box-sizing:border-box}body{font:15px/1.65 'Microsoft YaHei',sans-serif;color:#172f39;background:#f4f7f7;margin:32px auto;padding:0 4%;max-width:1550px}h1{font-size:30px;margin:6px 0}small,b,a{color:#076760}a{font-weight:600}article,section{background:white;border:1px solid #dce4e5;border-radius:12px;padding:18px}article{margin:20px 0;display:flex;flex-wrap:wrap;gap:16px 6%}strong{display:block;font-size:29px}section{overflow:auto;max-height:63vh;padding-top:0}table{border-collapse:collapse;width:100%;font-size:14px;white-space:nowrap}th,td{text-align:left;padding:10px 12px;border-bottom:1px solid #edf1f1}th{color:#526a71;position:sticky;top:0;background:white}tr:hover{background:#f2f9f9}input,select{padding:8px;background:white;border:1px solid #bbcece;border-radius:5px;font:inherit;margin:0 6px 10px 0}td:nth-child(4){white-space:normal;min-width:180px;overflow-wrap:anywhere}p{max-width:1000px}footer{color:#567078;margin-top:18px}</style>
<small>CLAW6　 /　 PCB　 /　 DEV</small><h1>从原理图开始的整板设计</h1>
<p>仅列参考板补铜、复开两次检查均无飞线的开发题。点击题号获取原理图、工程规则与待布局空板。参考设计单独封存。核心组用于正式成绩，扩展组先审查图板差异，待复核与修复组仅供诊断。</p>
<a href="all-dev.csv">完整清单 CSV</a>　<a href="original-dev.csv">旧题补图进度</a>　<a href="schematics.csv">配对查图包</a>　<a href="README.md">检查标准</a>　<a href="TASK.md">设计任务书</a>"""
page+='<article><div>开发题<strong>'+str(len(rows))+'</strong></div>'+''.join('<div>'+v+'<strong>'+str(count[k])+'</strong></div>' for k,v in tier.items())+'</article>'
page+='<input id="q" placeholder="题号或工程名" aria-label="搜索"><select id="t" aria-label="分组"><option value="">所有分组</option>'+options(tier)+'</select><select id="s" aria-label="来源"><option value="">全部来源</option>'+options({x:x for x in sorted({r['src'] for r in rows})})+'</select> <b id="n"></b>'
page+='<section><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in '题号 来源 分组 工程 难度 铜层 待摆 焊盘 图纸 建议分工 ERC错误 一致性项 参考错误 参考飞线'.split())+'</tr></thead><tbody>'
page+=''.join(cells(r) for r in sorted(rows,key=lambda r:(list(tier).index(r['tier']),r['src']=='原库 v1',r['level'],r['id'])))
page+="""</tbody></table></section><footer>旧题沿用布线难度，新题暂按焊盘数分档。分工建议按现有流程读取封装、焊盘与多焊盘网络数量。初筛不代替电路分析和人工复核。</footer>
<script>const [q,t,s,n]=['q','t','s','n'].map(x=>document.getElementById(x));function update(){let c=0;for(const r of document.querySelectorAll('tbody tr')){r.hidden=!!((t.value&&r.dataset.t!=t.value)||(s.value&&r.dataset.s!=s.value)||!(r.cells[0].textContent+' '+r.cells[3].textContent).toLowerCase().includes(q.value.trim().toLowerCase()));if(!r.hidden)c++}n.textContent=c+' 道题'}[q,t,s].forEach(el=>el.oninput=update);update()</script></html>"""
(B/'index.html').write_text(page,'utf8')
print(len(rows),count,collections.Counter(r['plan'] for r in rows))
