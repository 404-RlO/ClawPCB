"""Offline review of the sealed experiment."""
from grade import *
from datetime import datetime
from html import escape
from urllib.parse import quote,unquote
D=B/'comparison'
batch=read(B/'batch.json');fr=read(B/'freeze.json');data=read(B/'metrics.json');old=B.parent/'fullstudy01';oldusage=read(old/'usage.json')
ids=[x['id'] for x in fr['rows']];rows={x['id']:x for x in fr['rows']};names=dict(zip(ids,['Oasis 灯板','ESP32-S3 桌面终端','TuxKeychain 扩展板','视频转 CSI 接口','无刷电机功率板','Yuiop29 输入板']))
order=['old','before','best','reference'];titles=['上批末稿','本次优化前','本次保留稿','参考成品'];M=[];H=[]
def paragraph(t):
 M.append(t);H.append('<p>'+escape(t)+'</p>')
def heading(t,n=2,anchor=''):
 M.append('#'*n+' '+t);H.append(f'<h{n} id="{anchor}">'+escape(t)+f'</h{n}>')
def link(t,p):
 p=quote(p,safe='/_.-');return f'[{t}]({p})'
def links(pairs):
 M.append('　'.join(link(t,p) for t,p in pairs));H.append('<div class="links">'+''.join('<a href="'+quote(p,safe='/_.-')+'">'+escape(t)+'</a>' for t,p in pairs)+'</div>')
def tab(head,arr):
 rs=[[str(k).replace('|','／').replace('\n',' ') for k in x] for x in [head,*arr]]
 M.append('\n'.join('| '+' | '.join(r)+' |' for r in [rs[0],['---']*len(head),*rs[1:]]))
 H.append('<div class="scroll"><table>'+''.join('<tr>'+''.join('<td>'+escape(k)+'</td>' for k in r)+'</tr>' for r in rs)+'</table></div>')
def stats(i,tag):return read(B/'evaluation'/i/tag/'summary.json')
def ratio(k):return f'{k}/6 · {k/6:.1%}'
def passed(i,tag):return next(x['pass'] for x in rows[i]['rounds'] if x['tag']==tag)
def seq(i):return [x['tag'] for x in rows[i]['rounds']]
def number(v):return f'{v:,}'
def join(a):return ' / '.join(map(str,a))
def yes(b):return '通过' if b else '未通过'
def pct(x):return '—' if x is None else f'{x:.1f}%'
def add(x):return f'{x:+.1f}'
def shortlabel(i):
 x=rows[i];return x['best'] if x['passed'] else x['best']+' 诊断'
def previous(i):return next(x for x in read(old/'final.json')['entries'] if x['id']==i)
def raw(i,t):return (B/i/t).read_text(encoding='utf-8-sig').strip()
def plainpath(t):return t.replace('\\','/')
def sig(v,n):
 x=v['signals'].get(n)
 return '—' if not x else f"{x['length']:.2f} · {x['minWidth']:g} · {x['vias']} · {pct(x['coverage'])}"
core=sum(x['passed'] for x in rows.values());before=sum(passed(i,rows[i]['before']) for i in ids)
r0=sum(passed(i,'R0') for i in ids);native=sum(data[i]['best']['errors']['air']==data[i]['best']['errors']['errors']==0 for i in ids)
rounds=sum(len(seq(i)) for i in ids);post=sum(len(seq(i))-1-int(rows[i]['before'][1:]) for i in ids)
heading('Claw6 · 通过后继续优化',1)
paragraph('fullstudy02　/　同题盲输入复测　/　六个独立板级团队　/　2026-12-17')
H.append('<section>'+''.join(f'<article><small>{a}</small><strong>{v}</strong></article>' for a,v in [('整板提交',rounds),('优化阶段新稿',post),('原生双零',str(native)+'/6'),('基础通过',str(core)+'/6')])+'</section>')
paragraph(f'首稿基础通过 {ratio(r0)}，进入优化前 {ratio(before)}，最佳保留稿 {ratio(core)}。{rounds} 份整板提交中，{post} 份在首个原生清零版本之后。原生双零指重开后无飞线、无 DRC 错误。正式基础成绩还要求原始规则和结构、机械及交接复核、补铜重开与默认 CAM 一并通过。没有全项电气、装配、实物或生产放行结论。')
links([('批次快照','batch.json'),('审核记录','audit.txt'),('最佳工程','best/'),('冻结证据','freeze.json'),('上批报告','../fullstudy01/report.md'),('工作流','../../workflow/fullopt1/README.md')])
heading('历史版本保留与成本判断')
paragraph('放开轮次改善了部分布局和回流指标，未新增基础通过。上批 5/6，本批 4/6，K02 的新布局触发默认 CAM 争议。旧稿仍全部保留。K01 以短 SD 时钟为目标时优先看上批 R1，以单层时钟和插拔方向为目标时看本批 R8。P219 两批都未通过。其他板的取舍见下表和分板记录。')
links([('上批 K02 合格工程','../fullstudy01/K02/R0/project/ledboard.kicad_pro'),('上批 K01 合格工程','../fullstudy01/K01/R1/project/expansion.kicad_pro'),('全部历史快照','../fullstudy01/')])
tab(['越过上限','R5 以前保留稿','本批最终','额外变化','R5 回执后 Token'],[['K01','R4','R8','再减 6.39 mm，SD 时钟长度没变',number(read(B/'phases.json')['perBoard']['K01']['over5'][-1])],['P219','R5 诊断','R12 诊断','USB 邻层接地约 72% → 82%，默认 CAM 仍失败',number(read(B/'phases.json')['perBoard']['P219']['over5'][-1])]])
paragraph('采用局部重排和重新分配层用途，六个团队均未选择把整板完全推倒重做。四板首次基础通过后有 13 份新稿，另外两板在原生清零之后有 13 份诊断优化稿。本次没有验证从零重新设计一定优于在原稿基础上优化。')

heading('轮次与取舍')
tab(['板号','首次基础通过','优化基版','最后尝试','保留稿','本批基础','上批基础','改变位姿件数'],[[i,rows[i]['first'] or '无',rows[i]['before'],rows[i]['last'],shortlabel(i),yes(rows[i]['passed']),yes(previous(i)['final']),len(data[i]['moved'])] for i in ids])
tab(['预算内首次通过','R0','≤ R1','≤ R3','≤ R5','无固定上限'],[[title,*[ratio(sum(any(y['pass'] for y in x['rounds'][:n+1]) for x in fr['rows'])) for n in [0,1,3,5,1000000]]] for title in ['本批']]+[['上批',*[ratio(sum(previous(i)[k] for i in ids)) for k in ['R0','R1','R3','R5','final']]]])
paragraph('优化基版为板级负责人标记的首个原生清零版本，若默认 CAM 仍失败，不能算作通过后实验。最佳由各负责人依据本题闭环证据选择，并非按总线长自动排序。所有整板稿保留；无合格稿时仅选诊断稿。上批用独立的新设计作历史参照，不能将跨批差异全归给放宽轮次。')
paragraph('从相同的六个开发盲包重新导出，使用上批同一批前经验。未将同板重复结果记入 fullmain。总控已接触旧实验，未担任本批板级设计。31 个本批线程以父子关系核对，隔离采用独立上下文与目录约定。停止条件为连续两次不能改善，或工程证据说明继续修改缺少安全收益、受工具限制。单板保护预算 60 分钟。')
heading('本次优化前后')
tab(['板号','线长 mm','地孔','非地孔','直线转折','地覆盖','盘中孔候选'],[[i,*[join([a[k],z[k]]) for k in ('length','gndVia','otherVia','bends')],join([pct(a['coverage']),pct(z['coverage'])]),join([len(a['vip']),len(z['vip'])])] for i in ids for a,z in [(data[i]['before'],data[i]['best'])]])
paragraph('图中依次为上批末稿、本次优化前、本次保留稿、参考成品。上正面下背面，按同一 XY 坐标查看。焊盘与铜区为简化示意，未显示内层和实体外形，文字为测量标注。总线长含带网铜图形圆弧，修正了前次 K02 参考稿漏算 252.675 mm 的问题。转折不统计圆弧。地覆盖按外层非地直线中心线投影到相邻层已连地铜计算，不含内层、圆弧和孔。非地孔包含电源孔。盘中孔指过孔中心落入贴片焊盘的候选次数。')
paragraph('默认 CAM 与 KiCad 有分歧时，关闭光圈宏重导的结果仅供诊断，不能替代原成绩。参考板为冻结开源成品，未核实全手工或量产经历。K10 旧格式参考稿有 22 项标识或结构差异。K02、P096、P219 的参考默认 CAM 曾报跨网，无宏复查均清零。')
remarks=read(B/'review.json')
keynets=[['/led_P','/led_N'],['COMPUTE_5V','SYS_FUSED','+3V3','SPI_SCK','SPI_MOSI','I2S_BCLK','I2S_LRCLK'],['SDC0_CLK','+3V3','+5V','SCL','HPCOM'],['/D0P','/D0N','/CLKP','/CLKN','/PVDD_1V8','/XTALP','/XTALN'],['VIN','VBUS','/TMC.U.IN','/TMC.V.IN','/TMC.W.IN','/USB.DP','/USB.DN','/CAN.DP','/CAN.DN'],['/USB_DP','/USB_DM','Net-(U1-USB_DP)','Net-(U1-USB_DM)','/5V0','/3V3','/LED_D_5V0']]
for j,i in enumerate(ids):
 x=rows[i];t=read(B/i/'input/task.json');v=[data[i][k] for k in order]
 heading(i+' · '+names[i],2,i)
 paragraph(remarks[i])
 paragraph('目标　'+str(x['target'])+'。选择　'+str(x['reason']))
 links([('最佳工程' if x['passed'] else '诊断工程','best/'+i+'/'+t['project']),('PCB','best/'+i+'/'+t['pcb']),('交接',i+'/handoff.md'),('决策历史',i+'/best.json'),('停止依据',i+'/stop.md'),('验收明细','evaluation/'+i+'/'+x['best']+'/summary.json')])
 pic='comparison/'+i+'.png'
 M.append('!['+i+' 四版对照]('+pic+')');H.append('<a href="'+pic+'"><img alt="'+i+' 四版对照" loading="lazy" src="'+pic+'"></a>')
 links([('保留稿正面','images/'+i+'/'+x['best']+'/top.png'),('保留稿背面','images/'+i+'/'+x['best']+'/bottom.png'),('完整四版图',pic),('工程复核',i+'/'+x['best']+'-review.md')])
 tab(['版本','mm','地孔 / 其余','直线转折 / 弧','地覆盖','底面件','可见位号','盘中孔候选','开 / 短 / 漏','无宏复查'],[[title,q['length'],join([q['gndVia'],q['otherVia']]),join([q['bends'],q['arcs']]),pct(q['coverage']),q['back'],q['visible'],len(q['vip']),join(q['cam'] or ['缺']),join(q['diagnostic'] or ['—'])] for title,q in zip(titles,v)])
 tab(['关键网络 · 长度 / 最小线宽 / 孔 / 地覆盖',*titles],[[n,*[sig(q,n) for q in v]] for n in keynets[j]])
 if v[2]['cap']:tab(['电容关联脚 · 中心距 mm',*titles],[[n,*[q['cap'][n] for q in v]] for n in v[2]['cap']])
 if i=='P181':tab(['装配和供电',*titles],[['末行相邻中心距 mm',*[join(q['pitch']) for q in v]],['灯电源脚至最近 5V 电容 中位 / 最大 mm',*[join(q['ledCap']) for q in v]]])
 if i=='K02':tab(['以板框中心测量',*titles],[['灯心半径极差 mm',*[q['radius_span'] for q in v]],['相邻角偏离 72° 的最大值',*[q['angle_error'] for q in v]]])
 tab(['尝试','实际基版','策略','飞线','错误','警告','CAM 开/短/漏','基础','负责人记录'],[[a['tag'],a['base'] or '—',a['mode'],q['pre']['reopen']['air'],q['pre']['reopen']['errors'],q['pre']['reopen']['warnings'],join([len(q['cam'][k]) for k in ('opens','shorts','missing')]) if q['cam'] else '缺',yes(a['pass']),a['gain']] for a in x['rounds'] for q in [stats(i,a['tag'])]])
 paragraph('保留稿原生明细　'+'、'.join(k+' × '+str(vv) for k,vv in v[2]['types'].items())+'。盘中孔候选　'+('、'.join(v[2]['vip']) or '无')+'。')
heading('用量 · 同批阶段与跨批增量',2,'usage')
U=read(B/'usage.json');V=oldusage
def vec(rows):return [sum(z) for z in zip([0]*4,*rows)]
def row(label,v):return [label,*map(number,v)]
def sub(a,b):return [x-y for x,y in zip(a,b)]
def group(a,b):return a['groups'][str(b)]
opt=vec(U['opt'].values())
beg=datetime.fromisoformat(batch['start'].replace('Z','+00:00'));end=datetime.fromisoformat(U['at'])
paragraph(f'本轮用户指令到统计截点 {end:%Y-%m-%d %H:%M:%S %z}，约 {(end-beg).total_seconds()/60:.1f} 分钟。输入包含缓存，总量为输入加输出。截点之后报告编排和回复未计。总控扣除本轮开始前累计，跨批成本对比受上下文长度、返修难度、工具适配与汇报开销影响。')
tab(['口径','输入','其中缓存','输出','总 Token'],[row('上批合计',V['total']),row('本批合计',U['total']),row('净增减',sub(U['total'],V['total'])),*[row(t,group(U,j)) for j,t in enumerate(['本次总控','六位一级','24 位二级'])],row('板级优化阶段',opt),row('其中有原生清零但基版未过基础验收',vec([U['opt'][i] for i in ids if not passed(i,rows[i]['before'])])),row('总控派发前',next(a for a in U['agents'] if a['board'] is None)['by']['setup'])])
tab(['板级合计 · 不含总控','上批','本批','差值','本批进入优化后'],[[i,*map(number,[V['boards'][i][-1],U['boards'][i][-1],U['boards'][i][-1]-V['boards'][i][-1],U['opt'][i][-1]])] for i in ids])
paragraph('板级优化阶段从 optimize.json 创建起计，包括后续返修、复核和结案。以事件时间切分，跨界事件只能近似归属。它已含在总量中，不再和净增减相加。')
ph=read(B/'phases.json')
tab(['重叠口径 · 不可相加','输入','其中缓存','输出','总 Token'],[row(label,ph['totals'][k]) for label,k in [('板级 R0 回执之后','postR0'),('仅通过板 · 首次通过反馈之后','afterPass'),('突破 R5 的板 · R5 回执之后','over5')]])
paragraph('首次通过以自动反馈文件写入时间切分。突破上限只算提交了 R6 或更高版本的板，包含它们在 R5 回执后的评审与结案。各项与优化阶段有交叠，均不含总控。')
links([('分板阶段明细','phases.json')])
def rates(b,k):
 q=json.loads(read(b/k)[0]['text']);return q['rateLimitsByLimitId']['codex']['primary']
rr=[]
for b in [old,B]:
 a=rates(b,'initial.json');z=rates(b,'ending.json');rr.append([b.name,str(a['usedPercent'])+'%',str(z['usedPercent'])+'%',z['usedPercent']-a['usedPercent'],datetime.fromtimestamp(z['resetsAt']).astimezone().strftime('%F %T %z')])
tab(['账户周窗口','开始','结束','变化百分点','重置'],rr)
paragraph(f'本批周额度读数变化比上批多 {rr[1][3]-rr[0][3]} 个百分点。窗口为账户共享并按整数显示。各板交错运行，无法单独精算用于优化的额度，短周期未提供。')
links([('计数及父子线程','usage.json'),('派发前','initial.json'),('收尾','ending.json'),('四版指标','metrics.json'),('本次经验','lessons.md')])
paragraph('各轮独立项目在 板号/R编号/project，模块在同级 modules。evaluation/板号/R编号/pre 保存原始题面和重开证据，grade/cam 保存实际铜层和孔。KiCad 板面渲染可能缺模型。未做阻抗、热仿真、实物试装及性能测试。')
css="""*{box-sizing:border-box}body{font:16px/1.72 system-ui,'Microsoft YaHei';margin:auto;padding:18px 4vw 72px;color:#173638;background:#f4f5ee;max-width:1420px}h1{font-size:clamp(30px,4vw,55px);letter-spacing:-.05em;margin-bottom:0}h2{margin:54px 0 18px;border-top:2px solid;padding-top:20px;scroll-margin-top:55px}nav{position:sticky;top:0;display:flex;overflow:auto;background:#143d42;border-radius:12px;gap:26px;padding:14px 20px;z-index:5}nav a{color:#fff;white-space:nowrap;text-decoration:none}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;background:#fff;font-size:14px;margin:16px 0;font-variant-numeric:tabular-nums}td{padding:9px 11px;border-bottom:1px solid #e0e9e5;white-space:nowrap}td:last-child{white-space:normal;min-width:88px}tr:first-child{background:#d3e7df;font-weight:bold}tr:hover{background:#ffead0}img{width:100%;border-radius:12px}.links{display:flex;gap:15px;flex-wrap:wrap;margin:10px 0}a{color:#006964;text-underline-offset:4px}section{display:grid;grid-template-columns:repeat(4,1fr);gap:13px}article{background:white;border-radius:12px;padding:18px}article:last-child{background:#c8e9db}strong{display:block;font-size:34px}@media(max-width:720px){section{grid-template-columns:1fr 1fr}body{padding:12px}}"""
out='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>fullstudy02 · Claw6</title><style>'+css+'</style><body><nav><a href="#">总览</a>'+''.join('<a href="#'+i+'">'+i+'</a>' for i in ids)+'<a href="#usage">消耗</a><a href="report.md">报告</a></nav>'+''.join(H)+'</body></html>'
(B/'report.md').write_text('\n\n'.join(M),encoding='utf8')
(B/'index.html').write_text(out,encoding='utf8')
for p in re.findall('(?:href|src)="([^"]+)"',out):
 if not p.startswith('#'):assert (B/unquote(p)).exists(),p
assert len(U['agents'])==31 and len({a['id'] for a in U['agents']})==31
assert all(len([a for a in U['agents'] if a['board']==i])==5 for i in ids)
print('links OK',U['total'],sub(U['total'],V['total']),opt,rr,rounds,post)
