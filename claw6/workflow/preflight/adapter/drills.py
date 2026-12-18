"""KiCad decimal-mm Excellon: round hits and straight plated slots."""
import re
def parse(text):
 if 'METRIC' not in text or 'INCH' in text or 'G91' in text or 'ICI,ON' in text:raise ValueError('need metric absolute coordinates')
 pt=r'X([-+]?[0-9]+\.[0-9]+)Y([-+]?[0-9]+\.[0-9]+)'
 tools={};dia=None;start=None;holes=[]
 for raw in text.splitlines():
  line=raw.split(';',1)[0].strip()
  if not line:continue
  if m:=re.fullmatch(r'T(\d+)C([\d.]+)',line):tools[int(m[1])]=float(m[2])
  elif m:=re.fullmatch(r'T(\d+)',line):dia=tools[int(m[1])] if int(m[1]) else None
  elif m:=re.fullmatch(pt+'G85'+pt,line):
   assert dia and start is None
   holes.append((*map(float,m.groups()),dia))
  elif m:=re.fullmatch(r'G0?0'+pt,line):
   assert dia and start is None
   start=tuple(map(float,m.groups()))
  elif m:=re.fullmatch(r'G0?1'+pt,line):
   assert start and dia
   holes.append((*start,*map(float,m.groups()),dia));start=None
  elif m:=re.fullmatch(pt,line):
   assert start is None and dia
   xy=tuple(map(float,m.groups()));holes.append((*xy,*xy,dia))
  elif 'X' in line or 'Y' in line or 'G85' in line or line.startswith('R'):raise ValueError('unsupported drill record '+line)
 if start is not None:raise ValueError('incomplete slot')
 return holes
def centers(holes):return [((x+u)/2,(y+v)/2) for x,y,u,v,d in holes]
