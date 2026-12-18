"""Apply a search result to a NEW EasyEDA .epcb2 file. Never replace the source."""
import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
if __package__:
    from .pcb_refine import read, signature
else:
    from pcb_refine import read, signature


def stage(text, board, report, caption=None):
    if signature(board) != report['source'] or not report.get('selected'):
        raise ValueError('Stale source or no candidate')
    plan = report['selected']
    if plan.get('rotate180'):
        raise ValueError('Only translations supported')
    start = [i for i,line in enumerate(text.splitlines())
             if line.startswith('{"type":"DOCHEAD"') and '"docType":"PCB"' in line]
    if len(start)!=1:
        raise ValueError('Expected a single PCB document')
    rows=text.splitlines()
    if any(x.startswith('{"type":"DOCHEAD"') for x in rows[start[0]+1:]):
        raise ValueError('Expected PCB as final document')
    out=rows[:start[0]]
    mapping={}
    records=[]
    for line in rows[start[0]:]:
        if '||{' not in line or not line.startswith(('{"type":"LINE"', '{"type":"VIA"', '{"type":"ATTR"',
                                 '{"type":"COMPONENT"', '{"type":"STRING"')):
            records.append((line,None,None))
            continue
        header,body=map(json.loads,line.removesuffix('|').split('||',1))
        records.append((line,header,body))
        if header['type']=='ATTR' and body.get('key')=='Designator':
            mapping[body['parentId']]=body['value']
    changed=set()
    labels=set()
    removed=set()
    old={t['id']:t for t in board['tracks']}
    holes={v['primitiveId']:v for v in board['vias']}
    disk={h['id']: b for _,h,b in records if h and h['type']=='LINE' and b.get('netName')}
    if set(disk) != set(old):
        raise ValueError('Changed track inventory. Refresh geometry before staging.')
    for uid,t in old.items():
        b=disk[uid]
        if (t['net'],t['l'],t['w'])!=(b['netName'],b['layerId'],b['width']) or any(
                math.dist(t[key],(b[p+'X'],b[p+'Y']))>.001 for key,p in [('a','start'),('b','end')]):
            raise ValueError('Changed source track')
    via_rows={h['id']:b for _,h,b in records if h and h['type']=='VIA'}
    if set(via_rows)!=set(holes):
        raise ValueError('Changed via inventory')
    for uid,v in holes.items():
        b=via_rows[uid]
        if (b['netName'],b['viaDiameter'],b['holeDiameter'])!=(v['net'],v['diameter'],v['holeDiameter']) or (
                math.dist((v['x'],v['y']),(b['centerX'],b['centerY']))>.001):
            raise ValueError('Changed source via')
    for _,h,b in records:
        if h and h['type']=='COMPONENT' and h['id'] in mapping:
            ref=mapping[h['id']]
            part=board['footprint'][ref]
            if math.dist((b['x'],b['y']),(part['x'],part['y']))>.001:
                raise ValueError('Component moved since baseline: '+ref)
    replacements=defaultdict(list)
    for t in plan['lines']:
        replacements['LINE',t['net'],t['l']].append(t)
    for v in plan['vias']:
        replacements['VIA',v['net'],12].append(v)
    spare=[]
    marked=0
    for line,h,b in records:
        if h is None:
            out.append(line)
            continue
        kind,uid=h['type'],h['id']
        ref=mapping.get(uid)
        if kind=='COMPONENT' and ref in plan['moves']:
            b['x'],b['y']=plan['moves'][ref]
            changed.add(ref)
        elif kind=='ATTR' and b.get('key')=='Designator' and b['value'] in plan['moves']:
            ref=b['value']
            if b.get('angle')!=0 or b.get('origin')!='LEFT_BOTTOM' or not b.get('valueVisible'):
                raise ValueError('Unsupported text anchor: '+ref)
            b['x'],b['y']=plan['labels'][ref]
            labels.add(ref)
        elif kind=='STRING' and caption and b.get('text')==caption[0]:
            # Explicit caption changes revision text only. Preserve its lock and position.
            b['text']=caption[1]
            marked+=1
            out.append(line.split('||',1)[0]+'||'+json.dumps(b,separators=(',',':'),ensure_ascii=False)+'|')
            continue
        elif kind=='LINE' and uid in plan['removeLines']:
            t=old[uid]
            removed.add(uid)
            queue=replacements['LINE',t['net'],t['l']]
            if b.get('locked'):
                raise ValueError('Locked track')
            if not queue:
                if b.get('groupId',0) or b.get('partitionId'):
                    raise ValueError('Grouped lines cannot be repurposed')
                spare.append((h,b))
                continue
            item=queue.pop(0)
            b.update(startX=item['a'][0],startY=item['a'][1],endX=item['b'][0],endY=item['b'][1],width=item['w'])
        elif kind=='VIA' and uid in plan['removeVias']:
            v=holes[uid]
            removed.add(uid)
            queue=replacements['VIA',v['net'],12]
            if not queue:
                raise ValueError('Missing via replacement')
            item=queue.pop(0)
            b.update(centerX=item['x'],centerY=item['y'],viaDiameter=item['diameter'],holeDiameter=item['holeDiameter'])
        else:
            out.append(line)
            continue
        if b.get('locked'):
            raise ValueError('Locked PCB object: '+uid)
        out.append(line.split('||',1)[0]+'||'+json.dumps(b,separators=(',',':'),ensure_ascii=False)+'|')
    if changed!=set(plan['moves']) or labels!=changed or removed!=set(plan['removeLines']+plan['removeVias']):
        raise ValueError('Incomplete application')
    for (kind,net,layer),queue in replacements.items():
        while kind=='LINE' and queue and spare:
            h,b=spare.pop()
            item=queue.pop(0)
            b.update(netName=net,layerId=layer,startX=item['a'][0],startY=item['a'][1],
                     endX=item['b'][0],endY=item['b'][1],width=item['w'])
            out.append('||'.join(json.dumps(o,separators=(',',':'),ensure_ascii=False) for o in (h,b))+'|')
    if any(replacements.values()) or (caption and marked!=1):
        raise ValueError('Not enough existing primitives or ambiguous revision mark')
    # Native files can have an unterminated final POURED JSON record.
    # A newline after that record can invalidate the last copper plane on reload.
    eol='\r\n' if '\r\n' in text else '\n'
    if rows[-1].startswith('{"type":"POURED"') and rows[-1].endswith('}') and text.endswith('\n'):
        raise ValueError('Ambiguous final POURED record. Rebuild copper and re-export.')
    return eol.join(out)+(eol if text.endswith('\n') else '')


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ['pcb','geometry','result','output']:
        cli.add_argument(name,type=Path)
    cli.add_argument('--caption',nargs=2,metavar=('OLD','NEW'),
                     help='Explicitly relabel one revision string, preserving its position and lock.')
    args=cli.parse_args()
    data=stage(args.pcb.read_bytes().decode('utf-8-sig'),read(args.geometry),read(args.result),args.caption)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(data)


if __name__=='__main__':
    main()

