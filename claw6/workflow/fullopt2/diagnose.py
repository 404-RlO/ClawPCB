from grade import *
for x in sys.argv[1:]:
 i,r=x.split('/');src=B/'evaluation'/i/r/'grade';d=B/'diagnostic'/i/r
 if not (d/'grade/cam/cam.json').exists():
  shutil.copytree(src/'candidate',d/'grade/candidate');shutil.copyfile(src/'verified.json',d/'grade/verified.json')
  subprocess.run([sys.executable,'-B',root/'workflow/fullopt1/nomacro.py'],check=True,cwd=d)
 v=read(d/'grade/cam/cam.json');print(i,r,v['opens'],v['shorts'],v['missing'])

