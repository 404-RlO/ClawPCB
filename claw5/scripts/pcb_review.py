"""Review a staged four-layer project against native and CAM evidence. Never approves fabrication."""
import argparse
import hashlib
import json
from html import escape
from pathlib import Path

if __package__:
    from .pcb_ink import inspect as inspect_ink
    from .pcb_refine import evaluate, quality, read, signature
else:
    from pcb_ink import inspect as inspect_ink
    from pcb_refine import evaluate, quality, read, signature


FILES = ('baseline search plan reopened reopened-geometry geometry-final independent-check '
         'manufacturing-release manufacturing-exports four-layer-clearance artwork-connectivity '
         'comparison strict silk-check reopened-rules rules-final check-netlists-final').split()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evidence(path):
    record = json.loads(path.read_text(encoding='utf-8-sig'))
    if 'ok' in record and record['ok'] is not True:
        raise ValueError(f'{path.name} 執行失敗，不能沿用回傳值')
    if 'value' in record and record.get('ok') is not True:
        raise ValueError(f'{path.name} 缺少成功回執')
    return record.get('value', record)


def zero(count):
    return type(count) is int and count == 0


def check_native(before, reopened, independent):
    """Validate both native captures, including pagination and contradictory details."""
    for stage, report in [('重開前', before), ('重開後', reopened)]:
        if report['sync']['ok'] is not True or report['sync']['timeout'] is not False:
            raise ValueError(stage+'原理圖同步失敗')
        rats = report['ratlines']
        if not (zero(rats['total']) and rats['hasMore'] is False and rats['items'] == []):
            raise ValueError(stage+'飛線非零或明細不完整')
        drc = report['drc']
        if not (drc['state'] == 'passed' and zero(drc['totalCount']) and
                zero(drc['failedItems']) and drc['violations'] == [] and
                all(zero(g['count']) for g in drc['groups'])):
            raise ValueError(stage+'原生 DRC 有異常或明細矛盾')
        if type(drc['checkedAt']) is not int or drc['checkedAt'] <= 0:
            raise ValueError(stage+'缺少 DRC 時間')
    if reopened['drc']['checkedAt'] <= before['drc']['checkedAt']:
        raise ValueError('重開後未取得較新的 DRC')
    for key in ('schematic', 'board'):
        if not isinstance(before[key], str) or not before[key].strip() or before[key] != reopened[key]:
            raise ValueError('重開前後網表不符 '+key)
    if not (independent['pcbAndSchematicMatch'] is True and
            zero(independent['pcbDrcCount']) and zero(independent['ratlineCount'])):
        raise ValueError('獨立檢查的網表、DRC 或飛線不符')


def snapshot(root):
    paths = [root/'evidence'/(key+'.json') for key in FILES]
    paths += [root/'constraints.json',root/'search.json',root/'project/pcb/PCB1.epcb2']
    for folder in ('project','exports'):
        paths.extend(p for p in (root/folder).rglob('*') if p.is_file())
    return {p.relative_to(root).as_posix():digest(p) for p in sorted(set(paths))}


def assess(root):
    d=root/'evidence'
    issues=[]
    manual=[]
    bound=evidence(d/'review-binding.json')
    current=snapshot(root)
    changed=sorted(k for k in set(current)|set(bound) if current.get(k)!=bound.get(k))
    if changed:
        raise ValueError('檔案已變更，請重新驗證 '+', '.join(changed))
    data={key:evidence(d/(key+'.json')) for key in FILES}
    def require(condition, message):
        if not condition:
            issues.append(message)
    spec=read(root/'search.json')
    rules=read(root/'constraints.json')
    check=data['reopened']
    s=data['search']
    base=data['baseline']
    board=data['reopened-geometry']
    plan=data['plan']
    require(s['source']==signature(base) and s['spec_hash']==signature(spec)
            and s['rules_hash']==signature(rules) and plan==s['selected'], '搜尋來源或規則不符')
    require(s['baseline']==quality(base,spec) and s['metrics']==quality(board,spec)
            and s['selected_cost']<s['baseline_cost'], '實際品質與搜尋結果不符')
    require(not evaluate(board,rules)['violations'], '佈局硬性規則未通過')
    require(set(base['footprint'])==set(board['footprint']), '器件清單變更')
    for ref,item in base['footprint'].items():
        target=board['footprint'][ref]
        xy=[item['x'],item['y']]
        expected=xy if ref in s['locks'] else plan['moves'].get(ref,xy)
        require(expected==[target['x'],target['y']], '座標不符 '+ref)
    independent=data['independent-check']
    check_native(data['check-netlists-final'], check, independent)
    require(sum(row['kind']=='copper' for row in check['stackup']['layers'])==4,'非四層板')
    require(check['erc']==independent['schematicChecks'],'重開後 ERC 結果不一致')
    for item in check['erc']:
        if (item['type'],item['rule'])==('warn','ATTRMATCHCODE'):
            refs=', '.join(p['name'].split('(')[0] for p in item['primitives'])
            manual.append('核對 '+refs+' 的料號、容值、耐壓與封裝。確認能否共用物料編碼。')
        else:
            issues.append('ERC '+item['rule'])
    strict=data['strict']
    errors=[row for row in strict['problems'] if row['severity']!='info']
    require(strict['summary']['error']==sum(e['severity']=='error' for e in errors),'格式報告不完整')
    if errors:
        if all(e['code']=='SCHEMA_REQUIRED' and (e['type'],e['field']) in
               {('PREFERENCE','preferenceConfig'),('PRIMITIVE','display')} for e in errors):
            manual.append(f'嚴格格式驗證仍有 {len(errors)} 項顯示或偏好設定缺欄。用目標版本開啟副本，核對圖層與顯示設定。')
        else:
            issues.append('未識別的格式問題')
    silk=data['silk-check']
    require(silk['labelCount']==len(board['footprint'])>0 and
            not any(silk[k] for k in ('drillHits','maskHits','textBoxOverlaps','insideJ2','removedTextAreaMm2','empty'))
            and max(silk['rawMaskOverlapMm2'],silk['finishedMaskOverlapMm2'])<1e-5,'絲印碰撞或缺字')
    cam=data['artwork-connectivity']
    require(cam['connectedNets']>0 and not any(cam[k] for k in
            ('unmatchedDrills','padCopperMissing','padMaskMissing','surfacePadPasteMissing',
             'copperNetlistMismatch','gerberOpens','gerberShorts')),'銅層、鑽孔或焊盤異常')
    clearance=data['four-layer-clearance']
    require(not any(clearance['events'].values()) and not clearance['gerberShorts'],'四層間距異常')
    comparison=data['comparison']
    require(comparison['reopenAndCamVerified'] and not any(comparison['reopenedEndpoints'].values()),
            '重新開啟後線段或端點異常')
    archives=list((root/'exports').glob('*-Manufacturing.zip'))
    require(len(archives)==1 and digest(archives[0])==data['manufacturing-release']['sha256'],
            '製造包指紋不符')
    ink=None
    if len(archives)==1:
        ink=inspect_ink(archives[0],{},.10)
        require(not ink['blocking'],'成品頂層絲印對孔或阻焊開窗未達 0.10 mm，請檢查 ink.layers')
    for row in data['manufacturing-exports']['exports']:
        require(current.get('exports/'+row['name'])==row['sha256'],'原生匯出指紋不符 '+row['name'])
    require(snapshot(root)==current and evidence(d/'review-binding.json')==bound,
            '複核期間工程或證據已變更')
    return dict(status='BLOCK' if issues else 'REVIEW',blocking=issues,manual=manual,
                ink=ink,baseline=s['baseline'],actual=s['metrics'],moves=plan['moves'],tried=s['tried'],
                feasible=s['feasible'],nets=cam['connectedNets'],labels=silk['labelCount'],
                signals=spec['signal_nets'],binding=signature(bound))


def review(root):
    try:
        return assess(root)
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError) as exc:
        return dict(status='BLOCK',blocking=['證據不完整或失效 '+str(exc)],manual=[])


def render(report):
    title='需修正' if report['blocking'] else '待人工複核'
    body='<h1>'+title+'</h1>'
    for line in report['blocking']+report['manual']:
        body+='<p>'+escape(line)+'</p>'
    if 'actual' in report:
        body+='<h2>候選與實際回讀</h2>'
        body+=f"<p>各區共評估 {report['tried']} 組，通過預篩 {report['feasible']} 組。回讀 {report['nets']} 個連通網路、{report['labels']} 個位號。</p>"
        body+='<p>信號範圍　'+escape(' / '.join(report['signals']))+'</p>'
        names={'board_mm':'全板總線長 mm','length_mm':'信號線長 mm','bends':'信號轉折',
               'signal_vias':'信號過孔','pitch_error_mm':'行距偏差 mm','row_x_mm':'X 行偏差 mm',
               'row_y_mm':'Y 行偏差 mm','column_mm':'電阻列偏差 mm','cap_column_mm':'電容列偏差 mm',
               'span_mm':'器件中心水平與垂直跨度之和 mm','cc_row':'CC 電阻行偏差 mm',
               'cc_sym':'CC 對稱偏差總量 mm','board_bends':'全板轉折','short_segments':'短線段'}
        body+='<table><tr><th>指標</th><th>基線</th><th>重開後</th></tr>'
        for key,new in report['actual'].items():
            old=report['baseline'][key]
            color='#ae520b' if new>old else '#007061' if new<old else '#32455b'
            body+=f'<tr><td>{escape(names.get(key,key))}</td><td>{old}</td><td style="color:{color}">{new}</td></tr>'
        body+='</table><h2>移動中心座標 · mil</h2><p>'+escape('　'.join(f'{k} ({x}, {y})' for k,(x,y) in report['moves'].items()))+'</p>'
    body+='<h2>檢查記錄</h2>'
    for key in ('reopened','strict','silk-check','artwork-connectivity','four-layer-clearance','comparison'):
        body+=f'<a href="evidence/{key}.json">{key}</a>　'
    return """<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>CLAW5 PCB 複核</title>
<style>body{font:16px/1.7 system-ui;color:#17314b;max-width:840px;margin:4% auto;padding:22px}
h2{font-size:19px;margin-top:32px}p{background:#f2f6f8;padding:12px 18px;border-left:4px solid #d99338}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{padding:7px 12px;text-align:right;border-bottom:1px solid #dce5ed}
td:first-child,th:first-child{text-align:left}th{background:#123455;color:white}a{color:#006a72}</style>
<b>CLAW5　 /　PCB REVIEW</b>"""+body+'<p>本頁為檢查快照。修改後須重新匯出、驗證並產生報告。尚未授權投產。</p></html>'


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('root',type=Path)
    root=cli.parse_args().root
    result=review(root)
    (root/'review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    (root/'review.html').write_text(render(result),encoding='utf8')
    print(result['status'],result['blocking'])
    return int(bool(result['blocking']))


if __name__=='__main__':
    raise SystemExit(main())
