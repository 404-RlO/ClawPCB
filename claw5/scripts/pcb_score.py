"""Compare two verified four-layer runs using one explicit profile. No production approval."""
import argparse
from collections import Counter, defaultdict
from html import escape
import json
import math
from pathlib import Path
import tempfile
import zipfile

import shapely as sh
from shapely.geometry import LineString

if __package__:
    from .pcb_ink import artwork
    from .pcb_review import review, digest
    from .pcb_refine import read, bends, evaluate, signature, MM, point_map
else:
    from pcb_ink import artwork
    from pcb_review import review, digest
    from pcb_refine import read, bends, evaluate, signature, MM, point_map


def plane(path):
    return max(sh.get_parts(artwork(path)),key=lambda p:p.area)


def net_stats(board,planes,minimum):
    data=defaultdict(list)
    for t in board['tracks']:
        data[t['net']].append(t)
    rows={}
    for net,tracks in sorted(data.items()):
        total=gap=bottom=0.
        short=sloped=0
        for t in tracks:
            a,b=t['a'],t['b']
            dx,dy=[abs(x-y) for x,y in zip(a,b)]
            sloped+=min(dx,dy,abs(dx-dy))>1e-4
            short+=math.dist(a,b)<minimum-1e-5
            line=LineString([[u*MM for u in pt] for pt in [a,b]])
            if line.length==0:
                raise ValueError('Zero-length track')
            total+=line.length
            gap+=line.difference(planes[t['l']]).length
            if t['l']==2:
                bottom+=line.length
        rows[net]=dict(mm=round(total,5),bends=bends(tracks),short=short,sloped=sloped,
                       bottom_mm=round(bottom,5),gap_mm=round(gap,5),
                       adjacent_pct=round(100*(1-gap/total),4))
    return rows


def geometry_key(t):
    ends=sorted(tuple(round(x,4) for x in t[k]) for k in ('a','b'))
    return (t['net'],t['w'],t['l'],*ends)


def scope(before,after,protected,moves):
    def fixed(b):
        return Counter(geometry_key(t) for t in b['tracks'] if t['net'] in protected)
    if not set(protected).issubset({t['net'] for t in before['tracks']}) or fixed(before)!=fixed(after):
        raise ValueError('Protected copper changed or absent')
    def holes(b):
        return Counter((v['x'],v['y'],v['net'],v['diameter'],v['holeDiameter']) for v in b['vias'])
    if holes(before)!=holes(after):
        raise ValueError('Via change')
    if before['footprint'].keys()!=after['footprint'].keys():
        raise ValueError('Changed parts')
    def pins(part):
        return sorted((p['padNumber'],p['net'],p['layer'],round(p['x']-part['x'],4),
                       round(p['y']-part['y'],4),p['rotation'],str(p['pad']),str(p['hole']))
                      for p in part['pins'])
    for ref,part in before['footprint'].items():
        new=after['footprint'][ref]
        if pins(part)!=pins(new) or moves.get(ref,[part['x'],part['y']])!=[new['x'],new['y']]:
            raise ValueError('Unexpected footprint change '+ref)


def measure(root,profile):
    status=review(root)
    if status['status']!='REVIEW':
        raise ValueError(str(status['blocking']))
    d=root/'evidence'
    board=read(d/'reopened-geometry.json')
    rule=read(root/'constraints.json')
    checks=evaluate(board,rule)
    if checks['violations']:
        raise ValueError('Constraint failure')
    archive,=(root/'exports').glob('*-Manufacturing.zip')
    layers=read(d/'four-layer-clearance.json')
    planes={}
    with tempfile.TemporaryDirectory() as tmp,zipfile.ZipFile(archive) as z:
        for i,net in [(1,'GND'),(2,'3V3')]:
            ext='G'+str(i)
            name,=[n for n in z.namelist() if n.endswith('.'+ext)]
            path=Path(tmp)/('plane.'+ext)
            path.write_bytes(z.read(name))
            planes[i]=plane(path)
            info=layers['innerPlanes'][ext]
            if info['planeNets']!=[net] or abs(planes[i].area-info['areaMm2'])>.01:
                raise ValueError('Unexpected inner plane '+ext)
    rows=net_stats(board,planes,profile['min_segment_mil'])
    positions=point_map(board)
    def coord(ref,axis):
        return positions[ref][1]['xy'.index(axis)] if '.' in ref else board['footprint'][ref][axis]
    align={}
    for key,axis,refs in profile['alignment']:
        values=[coord(ref,axis) for ref in refs]
        align[key]=round((max(values)-min(values))*MM,5)
    for key,axis,a,b,c in profile['centers']:
        align[key]=round(abs(coord(a,axis)+coord(b,axis)-2*coord(c,axis))*MM/2,5)
    failures=[k for k,v in align.items() if v>profile['tolerance_mm']]
    groups=rule['groups']
    usb=groups['usb']['nets']
    analog=groups['analog']['nets']
    if any(rows[n]['bottom_mm'] or rows[n]['gap_mm'] for n in usb):
        raise ValueError('USB reference interruption')
    counts=dict(short=sum(t['short'] for t in rows.values()),sloped=sum(t['sloped'] for t in rows.values()),
                bends=bends(board['tracks']),segments=len(board['tracks']),vias=len(board['vias']))
    dr=read(d/'reopened.json')
    erc=len(dr['erc'])
    strict=read(d/'strict.json')['summary']['error']
    silk=read(d/'silk-check.json')
    m=checks['metrics']
    # The following weights are engineering targets, not industry ratings.
    rating={}
    rating['placement']=round(10*(1-len(failures)/len(align)),2)
    rating['routing']=round(max(0,10-.35*counts['short']-.5*counts['sloped']-
        .05*max(0,counts['bends']-profile['bend_target'])),2)
    rating['power']=round(max(0,8-.5*max(0,rows[profile['switch_net']]['bends']-2)
        -sum(max(0,m[k]-limit) for k,limit in profile['power_targets'].items())),2)
    rating['signals']=round(max(0,8-sum((100-rows[n]['adjacent_pct'])/10 for n in analog)
        -.25*sum(rows[n]['bottom_mm']>0 for n in profile['fast_bus'])),2)
    rating['silk']=9 if silk['labelCount']==len(board['footprint']) else 0
    rating['fabrication']=10-sum(layers['minHoleClearanceMm'][k]<limit+.025
        for k,limit in layers['thresholdsMm'].items() if k in layers['minHoleClearanceMm'])
    rating['fabrication']-=int(m['via_pad_gap_mm']<rule['min_via_pad_gap_mm']+.025)
    rating['consistency']=max(0,10-min(3,erc)-int(strict>0))
    return dict(binding=status['binding'],archive=digest(archive),rating=rating,
        mean=round(sum(rating.values())/len(rating),2),alignment_mm=align,alignment_failed=failures,
        counts=counts,mm=m['total_mm'],nets=rows,erc=erc,strict=strict,
        margin_mm=m['via_pad_gap_mm'],manual=status['manual'])


def compare(a,b,profile):
    before=read(a/'evidence/reopened-geometry.json')
    after=read(b/'evidence/reopened-geometry.json')
    if signature(before)!=signature(read(b/'evidence/baseline.json')):
        raise ValueError('Wrong comparison baseline')
    if read(a/'constraints.json')!=read(b/'constraints.json'):
        raise ValueError('Different rule profiles')
    scope(before,after,profile['protected'],read(b/'evidence/plan.json')['moves'])
    old=measure(a,profile)
    new=measure(b,profile)
    if old['nets'].keys()!=new['nets'].keys():
        raise ValueError('Changed routed net inventory')
    return dict(baseline=old,actual=new,profile=profile,
                regressed=[k for k in old['rating'] if new['rating'][k]<old['rating'][k]])


def render(result):
    a,b=result['baseline'],result['actual']
    names=dict(placement='器件對齊',routing='佈線整潔',power='電源幾何',signals='信號參考平面',
               silk='絲印可讀性',fabrication='製造餘量',consistency='工程一致性')
    html="""<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>CLAW5 · 設計比較</title>
<style>body{max-width:1040px;margin:36px auto;background:#f4f7fa;color:#122e46;font:16px/1.6 system-ui;padding:0 20px}
article{background:white;padding:24px;margin:20px 0;border-radius:14px}h1{font-size:35px}h2{margin:0 0 16px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{padding:7px;text-align:right;border-bottom:1px solid #dee6ef}
th:first-child,td:first-child{text-align:left}th{background:#153756;color:white}b{color:#087568}
em{color:#a74b13;font-style:normal}meter{width:95%;accent-color:#168f82}small{color:#435b71}</style>
<b>CLAW5　/　DESIGN REVIEW</b><h1>四層主板設計比較</h1>"""
    html+=f"<article><h2>七項等權自評　{a['mean']} → {b['mean']} / 10</h2>"
    html+='<table><tr><th>設計項目</th><th>基線</th><th>候選</th><th>候選得分</th></tr>'
    for k,v in b['rating'].items():
        html+=f"<tr><td>{names[k]}</td><td>{a['rating'][k]}</td><td>{v}</td><td><meter max=10 value={v}></meter></td></tr>"
    html+='</table>'
    html+=f"<p>全板 {a['mm']:.3f} → {b['mm']:.3f} mm　｜　線段 {a['counts']['segments']} → {b['counts']['segments']}　｜　轉折 {a['counts']['bends']} → {b['counts']['bends']}</p>"
    html+='<details><summary>查看對齊偏差 mm</summary><table><tr><th>量測項目</th><th>基線</th><th>候選</th></tr>'
    for key,v in b['alignment_mm'].items():
        html+=f"<tr><td>{escape(key)}</td><td>{a['alignment_mm'][key]:.4f}</td><td>{v:.4f}</td></tr>"
    html+='</table></details>'
    html+='<p>此分數僅比較指定工程。沒有以人類工程師樣本校準，也未做實板驗證。任何硬性失敗均停止評分。</p>'
    html+='<details><summary>查看評分公式及扣分依據</summary>'
    for line in result['profile']['rubric']:
        html+='<p>'+escape(line)+'</p>'
    html+='</details></article><article><h2>全部走線網路</h2><small>橙色表示增加。缺口為線中心未被相鄰主平面覆蓋的長度，包含過孔反焊盤。底層鄰接 3V3，頂層鄰接 GND。</small>'
    html+='<table><tr><th>網路</th><th>長度 mm</th><th>變化 mm</th><th>轉折變化</th><th>底層 mm</th><th>缺口 mm</th></tr>'
    def diff(v):
        tag='em' if v>0 else 'b' if v<0 else 'span'
        return f'<{tag}>{v:+.3f}</{tag}>'
    for n,t in b['nets'].items():
        o=a['nets'][n]
        html+=f"<tr><td>{escape(n)}</td><td>{t['mm']:.3f}</td><td>{diff(t['mm']-o['mm'])}</td><td>{diff(t['bends']-o['bends'])}</td><td>{t['bottom_mm']:.3f}</td><td>{t['gap_mm']:.3f}</td></tr>"
    html+='</table></article><article><h2>仍待人工確認</h2>'
    for text in b['manual']+result['profile']['limitations']:
        html+='<p>'+escape(text)+'</p>'
    return html+'</article></html>'


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('baseline','candidate','profile'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args()
    result=compare(args.baseline,args.candidate,read(args.profile))
    args.out.mkdir(exist_ok=False)
    (args.out/'scores.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    page=render(result)
    if args.out.resolve().parent==args.candidate.resolve():
        extras='<p><a href="../review.html">回讀與製造複核</a>　<a href="scores.json">原始量測及規則</a></p>'
        page=page.replace('</h1>','</h1>'+extras,1)
    (args.out/'index.html').write_text(page,encoding='utf8')
    print(result['baseline']['rating'],result['actual']['rating'],result['regressed'])


if __name__=='__main__':
    main()
