"""Validated edits for staged ground, signal and supply trials."""
import sys
import shutil
import json
import re
from experiment import (HOME, PCB, MM, check, read, sha, load, save, table, pinmap,
                        run_checked, geometry)
from ground_cam import features
from access import layout

BASE = HOME/'ground03/V6'
BASE_SHA = 'a499b1316e8961fa1ee89a1c833411c7e681f6782cba5512d3883d9ce41506ca'
PROTECTED = {'GND','M_SCL','M_SDA','M_HX1','M_HX2','M_LX1','M_LX2','C_PCLK',
             'C_VSYNC','C_CLK','C_HSYNC','C_PWDN','USB_DN1','USB_DP1','USB_DN2','USB_DP2'}
PROTECTED.update('D_DATA'+str(j) for j in range(8))
POWER = {'VDD','0','DC','+1V5','+2V8','VDDA','CAMV'}
def allowed(net,stage):
    if stage in ('supply','feed'):
        return net=='VDD'
    if stage in ('strip','prune'):
        return net=='GND'
    if stage=='return':
        return net=='0'
    return (stage=='signal' and net not in PROTECTED|POWER and
            not net.startswith(('LCD_','IO_CTRL','USB','D_DATA','$1N')))


def parent(dest,name):
    check(re.fullmatch(r'V[0-9]+[a-z]*',name),'invalid trial')
    f=BASE if name=='V6' else dest/name
    code=sha(f/'project'/PCB)
    check(code==load(f/'native.json')['reopen']['sha'],'unverified input')
    if name=='V6':
        check(code==BASE_SHA,'V6 changed')
    return f


def prepare(dest,name,from_name,stage,paths=(),holes=None):
    check(re.fullmatch(r'V[0-9]+[a-z]*',name),'invalid trial')
    src=parent(dest,from_name)
    board=src/'project'/PCB
    trial=dest/name
    rows=read(board)
    canvas=table(rows,'CANVAS')[0][1]
    def coord(point):
        return tuple(round(canvas['origin'+key]+v/MM,5) for key,v in zip('XY',point))
    edits={}
    append=[]
    if stage=='feed':
        check(len(paths)==1,'one supply branch')
        holes=load(src/'changes.json')['vias']
        c=paths[0]
        check(c['net']=='VDD' and len(c['new'])<=len(c['keys']),'unexpected power branch')
        orig=dict(table(rows,'LINE'))
        for j,k in enumerate(c['keys']):
            b=orig[k]
            check(b['netName']==c['net'] and not b['locked'] and b['layerId']==1 and abs(b['width']*MM-c['width'])<1e-6,'non-supply or locked')
            body=None
            if j<len(c['new']):
                side=2 if j<len(c['new'])-1 else 1
                a,z=c['new'][j:j+2] if side==2 else (c['site'],c['pad'])
                x,y=coord(a)
                u,v=coord(z)
                body=dict(b,layerId=side,startX=x,startY=y,endX=u,endY=v)
            edits['LINE',k]=body
        via=next(b for _,b in table(rows,'VIA') if b['netName']==c['net'] and not b['locked'])
        x,y=coord(c['site'])
        import hashlib
        ticket=max(h['ticket'] for h,_ in rows)+1
        key=hashlib.sha256(f'{name}-feed-{ticket}'.encode()).hexdigest()[:16]
        append.append((dict(type='VIA',ticket=ticket,id=key),dict(via,centerX=x,centerY=y,zIndex=ticket)))
    elif stage=='ground':
        check(not paths and len(holes)==12,'budget')
        old=load(src/'changes.json')['vias']
        vmap={(x,y):k for k,n,x,y in features(rows)[0] if n=='GND'}
        for pos,to in zip(old,holes):
            k=vmap[tuple(pos)]
            body=dict(table(rows,'VIA'))[k]
            check(not body['locked'] and body['netName']=='GND','protected via')
            x,y=coord(to)
            edits['VIA',k]=dict(body,centerX=x,centerY=y)
    else:
        check(not holes and paths,'no changes')
        holes=load(src/'changes.json')['vias']
        orig=dict(table(rows,'LINE'))
        for delta in paths:
            keys,points=delta['keys'],delta['new']
            check((len(points)==0 and stage in ('strip','prune')) or 2<=len(points)<=len(keys)+1,'no extra segments')
            for j,k in enumerate(keys):
                b=orig[k]
                check(allowed(b['netName'],stage) and b['netName']==delta['net'] and not b['locked'],'protected net')
                check(('LINE',k) not in edits and b['layerId']==delta['layer'] and b['width']==delta['width'],'layer or width')
                body=None
                if j<len(points)-1:
                    x,y=coord(points[j])
                    u,v=coord(points[j+1])
                    body=dict(b,startX=x,startY=y,endX=u,endY=v)
                edits['LINE',k]=body
    raw=board.read_text(encoding='utf8')
    offset=raw.rindex('{"type":"DOCHEAD"')
    out=[]
    for line in raw[offset:].splitlines():
        header=line.split('||',1)[0]
        h=json.loads(header)
        key=h['type'],h.get('id')
        if key[0]=='POURED':
            continue
        if key in edits:
            if edits[key] is None:
                continue
            line=header+'||'+json.dumps(edits[key],separators=(',',':'))
        out.append(line.removesuffix('|'))
    for entry in append:
        out.append('||'.join(json.dumps(obj,separators=(',',':')) for obj in entry))
    trial.mkdir()
    shutil.copytree(src/'project',trial/'project')
    file=trial/'project'/PCB
    file.write_text(raw[:offset]+'|\n'.join(out),encoding='utf8',newline='\n')
    after=read(file)
    expected={(h['type'],h['id']):b for h,b in rows if h['type']!='POURED'}
    for head,body in append:
        expected[head['type'],head['id']]=body
    for k,b in edits.items():
        if b is None:
            del expected[k]
        else:
            expected[k]=b
    check({(h['type'],h['id']):b for h,b in after}==expected,'unauthorized edits')
    check(layout(rows)==layout(after) and pinmap(rows)==pinmap(after),'pin changes')
    shutil.copyfile(file,trial/'trial.epcb2')
    g=geometry(file)
    save(trial/'changes.json',dict(stage=stage,source=sha(board),parent=from_name,vias=holes,paths=paths))
    save(trial/'trial.json',g)
    print(name,g['geometry'],g['counts'],g['direction']['hv_pct'],g['stairs']['count'],flush=True)
    check(g['geometry']=='PASS' and g['direction']['hv_pct']>=85 and g['counts']['vias']==len(table(rows,'VIA'))+len(append),'quality gate')
    return trial,after


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    f,rows=prepare(dest,'V7','V6','ground',holes=load(dest/'allocation.json')['vias'])
    run_checked(f,rows)
