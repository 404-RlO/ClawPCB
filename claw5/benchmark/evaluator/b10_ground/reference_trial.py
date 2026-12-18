"""B10 trial adapter. Preserve all signal lines, vias, placement and rules."""
import json,sys,shutil,re
from experiment import HOME, PCB, MM, load, save, read, table, check, sha, geometry, run_checked, pinmap
from ground_cam import features
from access import layout
BASE=HOME/'ground04/V14'
DIGEST='e57ba3add2bd9be561cccece2e02d3aab69819b08468b3f5706f04dd48af336b'


from reference_plane import visual

def create(dest,tag,paths,moves):
    check(re.fullmatch('V[0-9]+[a-z]*',tag),'tag')
    board=BASE/'project'/PCB
    check(sha(board)==DIGEST,'baseline')
    rows=read(board)
    via,tr=features(rows)
    ads=table(rows,'CANVAS')[0][1]
    def xy(p):return tuple(round(ads['origin'+k]+v/MM,5) for k,v in zip('XY',p))
    edits={}
    for net,old,new in paths:
        check(net in ('GND','VDD'),'protected net')
        k,=[k for k,n,l,a,b,w in tr if l in (1,2) and n==net and [a,b]==list(old)]
        body=dict(table(rows,'LINE'))[k]
        check(not body['locked'] and ('LINE',k) not in edits and body['width']==9,'line')
        if new:
            (x,y),(u,v)=map(xy,new)
            body=dict(body,startX=x,startY=y,endX=u,endY=v)
        edits['LINE',k]=body if new else None
    for old,new in moves:
        k,=[k for k,n,x,y in via if n in ('GND','VDD') and (x,y)==tuple(old)]
        body=dict(table(rows,'VIA'))[k]
        check(not body['locked'] and ('VIA',k) not in edits,'via')
        x,y=xy(new)
        edits['VIA',k]=dict(body,centerX=x,centerY=y)
    raw=board.read_text(encoding='utf8')
    offset=raw.rindex('{"type":"DOCHEAD"')
    out=[]
    for line in raw[offset:].splitlines():
        header=line.split('||',1)[0]
        h=json.loads(header)
        key=h['type'],h.get('id')
        if key[0]=='POURED':continue
        if key in edits:
            if edits[key] is None:continue
            line=header+'||'+json.dumps(edits[key],separators=(',',':'))
        out.append(line.removesuffix('|'))
    trial=dest/tag
    trial.mkdir(parents=True)
    shutil.copytree(BASE/'project',trial/'project')
    file=trial/'project'/PCB
    file.write_text(raw[:offset]+'|\n'.join(out),encoding='utf8',newline='\n')
    after=read(file)
    expected={(h['type'],h['id']):b for h,b in rows if h['type']!='POURED'}
    for k,b in edits.items():
        if b is None:del expected[k]
        else:expected[k]=b
    check({(h['type'],h['id']):b for h,b in after}==expected,'object change')
    check(layout(rows)==layout(after) and pinmap(rows)==pinmap(after),'layout change')
    shutil.copyfile(file,trial/'trial.epcb2')
    g=geometry(file)
    save(trial/'changes.json',dict(source=DIGEST,paths=paths,moves=moves))
    save(trial/'trial.json',g)
    failures=visual(load(BASE/'saved.json'),g)
    print(tag,failures,g['counts'],g['direction']['hv_pct'],g['stairs']['count'],g['stairs']['via_short'],flush=True)
    check(not failures,'appearance regression')
    return trial,after


def breakout(site,rail,tap):
    # Existing VDD trunk, two pad taps and two GND escape routes. No change to the LCD bundle.
    v='VDD';g='GND'
    start=(48.325,38.8)
    elbow=(round(sum(start)-rail,5),rail)
    y=35.5
    shoulder=(round(site[0]-(site[1]-y),5),y)
    paths=[
        (v,[start,(51.425,35.7)],[start,elbow]),
        (v,[(51.425,35.7),(56.325,35.7)],[elbow,(57.825,rail)]),
        (v,[(56.325,35.7),(56.725,35.3)],None),
        (v,[(56.725,35.3),(56.725,31.)],[(56.725,rail),(56.725,31.)]),
        (v,[(53.525,35.7),(53.525,36.)],None),
        (v,[(56.725,34.9),(57.825,36.)],None),
        (g,[(47.825,35.5),(49.725,35.5)],[(49.725,y),shoulder]),
        (g,[(51.025,37.1),(49.925,38.2)],[shoulder,site]),
        (g,[(58.525,37.1),(51.025,37.1)],[(58.525,37.1),tap])]
    return paths,[((47.825,35.5),site),((49.925,38.2),tap)]


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    paths,moves=breakout((52.175,35.64),36.4,(54.825,37.1))
    if sys.argv[2]!='V15':
        paths.extend([
            ('VDD',[(39.225,43.5),(34.925,43.5)],[(39.225,43.5),(35.125,43.5)]),
            ('VDD',[(34.925,43.5),(34.925,42.3)],[(35.125,43.5),(35.125,42.3)]),
            ('VDD',[(34.925,43.5),(35.125,43.7)],None),
            ('VDD',[(35.125,43.7),(35.125,48.5)],[(35.125,43.5),(35.125,48.5)])])
        moves.append(((34.925,43.5),(35.125,43.5)))
    if sys.argv[2] not in ('V15','V16'):
        paths.extend([
            ('VDD',[(39.525,43.2),(42.625,43.2)],[(39.525,43.2),(42.825,43.2)]),
            ('VDD',[(42.625,43.2),(43.325,43.9)],[(42.825,43.2),(43.325,43.7)]),
            ('VDD',[(43.325,43.9),(43.325,48.8)],[(43.325,43.7),(43.325,48.8)])])
    folder,rows=create(dest,sys.argv[2],paths,moves)
    run_checked(folder,rows)




