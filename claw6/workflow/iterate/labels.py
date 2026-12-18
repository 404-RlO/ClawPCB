"""KiCad inventory and direct transcription of manual absolute silkscreen field positions (mm)."""
import sys,re,json,hashlib
from pathlib import Path
import pcbnew as p, wx, atexit
sink=wx.LogStderr();old=wx.Log.SetActiveTarget(sink);atexit.register(wx.Log.FlushActive)
root=Path(sys.argv[1]).resolve()
b=p.LoadBoard(str(root/'board.kicad_pcb'))
def pos(v):return [v.x/1e6,v.y/1e6]
entries={}
def add(ob,key):
 if ob.GetLayer() not in (p.F_SilkS,p.B_SilkS) or ob.IsLocked() or not ob.IsVisible():return
 if key in entries:key+='_'+ob.m_Uuid.AsString()
 entries[key]=ob
for f in b.GetFootprints():
 if f.IsLocked():continue
 for tag,item in [('ref',f.Reference()),('val',f.Value())]:add(item,f.GetReference()+'.'+tag)
 for item in f.GraphicalItems():
  if item.GetClass()=='PCB_TEXT':add(item,f.GetReference()+'.text_'+item.m_Uuid.AsString()[:8])
for d in b.GetDrawings():
 if d.GetClass()=='PCB_TEXT':add(d,'txt_'+d.m_Uuid.AsString()[:8])
def inventory():
 return {k:dict(name=o.GetText(),side=b.GetLayerName(o.GetLayer())[0],xy=pos(o.GetPosition()),bounds=pos(o.GetBoundingBox().GetOrigin())+pos(o.GetBoundingBox().GetEnd()),id=o.m_Uuid.AsString())for k,o in entries.items()}
if len(sys.argv)==2:
 assert not Path('labels.json').exists()
 Path('labels.json').write_text(json.dumps(inventory(),ensure_ascii=False,indent=1),encoding='utf8')
else:
 out=Path(sys.argv[2]).resolve()
 moves=json.loads((out/'moves.json').read_text(encoding='utf-8-sig'))
 before=inventory()
 assert before==json.loads((out.parents[1]/'labels.json').read_text(encoding='utf8'))
 for key,xy in moves.items():
  assert len(xy)==2 and all(type(v) in (float,int)for v in xy)
  entries[key].SetPosition(p.VECTOR2I(*[round(v*1e6)for v in xy]))
 tmp=out/'transcription.kicad_pcb'
 assert p.SaveBoard(str(tmp),b)
 # Preserve every other input byte, including all rule, geometry, zone and lock data.
 text=(root/'board.kicad_pcb').read_bytes();new=tmp.read_bytes()
 def span(data,uuid):
  token=b'(uuid "'+uuid.encode()+b'")'
  assert data.count(token)==1
  at=data.rindex(b'(at ',0,data.index(token));end=data.index(b')',at)
  m=re.fullmatch(rb'\(at ([\d.e+-]+ [\d.e+-]+)(?: [\d.e+-]+)?',data[at:end])
  assert m,uuid
  return at+m.start(1),at+m.end(1)
 for key in moves:
  uuid=before[key]['id']
  a,z=span(text,uuid);u,v=span(new,uuid)
  text=text[:a]+new[u:v]+text[z:]
 result=out/'board.kicad_pcb'
 result.write_bytes(text)
 test=p.LoadBoard(str(result))
 all_text=[g for f in test.GetFootprints() for g in f.GraphicalItems() if g.GetClass()=="PCB_TEXT"]+[q for f in test.GetFootprints() for q in (f.Reference(),f.Value())]+[d for d in test.GetDrawings() if d.GetClass()=='PCB_TEXT']
 for key,xy in moves.items():
  field=next(item for item in all_text if item.m_Uuid.AsString()==before[key]['id'])
  assert max(abs(a-b) for a,b in zip(xy,pos(field.GetPosition())))<.00001,(key,pos(field.GetPosition()),xy)
 tmp.unlink()
 print('verified text-only positions',len(moves))
