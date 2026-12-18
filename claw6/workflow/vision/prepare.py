"""Add visual review to a newly initialized blind case without altering the grading engine."""
from pathlib import Path
import hashlib,json,shutil,sys
D=Path(__file__).resolve().parent
FILES=('vision.cjs','see.js','VISION.md','DISPATCH.md')
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def install(case):
    from dispatch import screen
    decision=screen(case)
    for n in (*FILES,"dispatch.json"):
        if (case/n).exists():raise FileExistsError(case/n)
    for n in FILES:shutil.copyfile(D/n,case/n)
    (case/"dispatch.json").write_text(json.dumps(decision,indent=2),encoding="utf8")
    print(case.name,decision["suggested"],decision["counts"],"read DISPATCH.md")
def create(name,ids):
    wf=D.parent
    sys.path.insert(0,str(wf/'fullopt2'))
    from init import init
    init(name,ids)
    folder=wf.parent/'runs'/name
    batch=folder/'batch.json'
    v=json.loads(batch.read_text(encoding='utf8'))
    for board in ids:
        d=folder/board
        install(d)
        for n in (*FILES,"dispatch.json"):
            f=d/n
            v['lock'][f.relative_to(wf.parent).as_posix()]=digest(f)
    for n in (*FILES,'prepare.py','dispatch.py'):
        v['lock']['workflow/vision/'+n]=digest(D/n)
    tmp=folder/'vision-batch.tmp'
    tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
    tmp.replace(batch)
if __name__=='__main__':create(sys.argv[1],sys.argv[2:])
