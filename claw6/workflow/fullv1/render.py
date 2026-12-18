from grade import *
import tempfile
from PIL import Image
def render(id,r):
 w=B/'images'/id/r;w.mkdir(parents=True,exist_ok=True)
 pcb=B/'evaluation'/id/r/'pre/review'/read(B/id/'input/task.json')['pcb']
 with tempfile.TemporaryDirectory(dir=w) as tmp:
  for x in pcb.parent.iterdir():
   if x.suffix in ('.kicad_pcb','.kicad_pro','.kicad_dru'):shutil.copyfile(x,Path(tmp)/x.name)
  for side in ['top','bottom']:
   out=w/(side+'.png')
   if out.exists():continue
   with (w/(side+'.log')).open('wb') as h:
    subprocess.run([k/'kicad-cli.exe','pcb','render','--side',side,'--width','1160','--height','900','--quality','basic','-o',out,pcb.name],cwd=tmp,stdout=h,stderr=subprocess.STDOUT,check=True,timeout=190)
   im=Image.open(out);im.thumbnail((315,245));im.save(w/(side+'-small.png'))
 print(id,r,flush=True)
for spec in read(B/'batch.json')['cases']:
 i=spec['id'];rows=sorted((B/i).glob('R[0-5]/receipt.json'))
 if not rows:continue
 for r in sorted({'R0',rows[-1].parent.name}):
  if (B/'evaluation'/i/r/'summary.json').exists():render(i,r)
