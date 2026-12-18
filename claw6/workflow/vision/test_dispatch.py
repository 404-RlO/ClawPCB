"""Run without creating an evaluation batch or touching previous designs."""
import json, tempfile
from pathlib import Path
from dispatch import select
from prepare import install

def sample(parts, pads, nets):
    rows=[dict(pads=[]) for _ in range(parts)]
    for i in range(pads):
        rows[i % parts]["pads"].append(dict(net=str(i % nets)))
    return dict(parts=rows)

def test_dispatch():
    for p,k,n,mode in [(99,299,79,"1+1"),(100,299,79,"1+1"),
                       (100,300,79,"1+4+1"),(99,300,80,"1+4+1"),(100,299,80,"1+4+1")]:
        assert select(sample(p,k,n))["suggested"]==mode
    b={"U1":{"pads":[[1,"A"],[2,"A"],[3,None],[4,""],[5,"B"]]}}
    assert select(b,b10=True)["counts"]["multi_pad_nets"]==1
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as td:
        d=Path(td)
        (d/"input").mkdir()
        (d/"input/task.json").write_text(json.dumps(sample(67,194,53)))
        install(d)
        assert json.loads((d/"dispatch.json").read_text())["suggested"]=="1+1"
        try: install(d)
        except FileExistsError: pass
        else: raise AssertionError("overwrote previous setup")

if __name__=="__main__":
    test_dispatch()
    print("PASS dispatch thresholds, pad filtering, install and isolation")
