from pathlib import Path
import sys,subprocess,json
# On a new acute junction in a multi-pin tree, retry with the offending net fixed to its C route.
seed=sys.argv[2]
bad=json.loads(Path('K'+seed+'-quality.json').read_text())['issues']
assert len(bad)==1 and bad[0]['kind']=='acute' and bad[0]['net']=='GND'
s=Path('long.c').read_text()
assert s.count('if(h==0||z->high')==1
Path('keep.c').write_text(s.replace('if(h==0||z->high','if(!strcmp(z->name,"GND")||h==0||z->high'),encoding='utf8')
subprocess.run([sys.argv[1],'cc','-O3','keep.c','-o','keep.exe'],check=True)
key='B'+seed
args=['.\\keep.exe','grid.txt','r'+key+'.txt',seed,'width.txt','C','warm'+seed+'.txt']
with open('log'+key+'.txt','x')as log:r=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True)
Path('run'+key+'.json').write_text(json.dumps(dict(status=r.returncode,args=args)))
tag='K'+seed+'L'
subprocess.run([sys.executable,'-B','labels.py',key,tag],check=True)
subprocess.run([sys.executable,'-B','make.py',tag],check=True)
