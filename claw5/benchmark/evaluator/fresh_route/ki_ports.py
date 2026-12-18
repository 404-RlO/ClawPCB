"""Extract front-side SMD probes and plated transitions from a two-layer KiCad copy."""
import argparse
import json
from pathlib import Path


def ports(path,net,move=None):
    import pcbnew as pcb
    import wx,atexit
    sink=wx.LogStderr()
    previous=wx.Log.SetActiveTarget(sink)
    atexit.register(wx.Log.FlushActive)
    board=pcb.LoadBoard(str(path.resolve()))
    if not board or board.GetCopperLayerCount()!=2:
        raise ValueError('two copper layers required')
    def xy(item):
        p=item.GetPosition()
        return [round(pcb.ToMM(p.x),6),round(-pcb.ToMM(p.y),6)]
    if move:
        target=path.parent/'changed'/'board.kicad_pcb'
        request=json.loads(move.read_text(encoding='utf8'))
        item,=[t for t in board.GetTracks() if isinstance(t,pcb.PCB_VIA) and t.GetNetname()==net
               and xy(t)==request['old'] and not t.IsLocked()]
        x,y=request['new']
        item.SetPosition(pcb.VECTOR2I(pcb.FromMM(x),pcb.FromMM(-y)))
        if target.exists() or not pcb.SaveBoard(str(target),board):raise ValueError('copy not saved')
        board=pcb.LoadBoard(str(target.resolve()))
    smd={}
    loose=[]
    obstacles=[]
    vias=[]
    barrels=[]
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            box=pad.GetBoundingBox()
            obstacles.append([*xy(pad),pcb.ToMM(box.GetWidth()),pcb.ToMM(box.GetHeight())])
            if pad.GetNetname()!=net:continue
            key=fp.GetReference()+'.'+pad.GetNumber()
            if pad.GetAttribute()==pcb.PAD_ATTRIB_PTH:
                barrels.append(xy(pad))
            elif pad.GetAttribute()==pcb.PAD_ATTRIB_SMD and pad.IsOnLayer(pcb.F_Cu):
                while key in smd:key+='+'
                smd[key]=xy(pad)
    tracks=[]
    for tr in board.GetTracks():
        if isinstance(tr,pcb.PCB_VIA):
            box=tr.GetBoundingBox()
            obstacles.append([*xy(tr),pcb.ToMM(box.GetWidth()),pcb.ToMM(box.GetHeight())])
            if tr.GetNetname()==net:
                vias.append(xy(tr))
                if not tr.IsLocked():loose.append(xy(tr))
        elif tr.GetNetname()==net:
            a,b=tr.GetStart(),tr.GetEnd()
            tracks.append([pcb.ToMM(a.x),-pcb.ToMM(a.y),pcb.ToMM(b.x),-pcb.ToMM(b.y),pcb.ToMM(tr.GetWidth())])

    if not smd or not (vias or barrels):raise ValueError('no reference terminals')
    return dict(net=net,smd=smd,vias=vias,plated=barrels,unlocked=loose,tracks=tracks,obstacles=obstacles)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--net',default='GND')
    p.add_argument('--move',type=Path)
    a=p.parse_args()
    data=ports(a.board,a.net,a.move)
    with a.output.open('x',encoding='utf8') as file:json.dump(data,file,indent=2)
    print(len(data['smd']),len(data['vias']),len(data['plated']))
