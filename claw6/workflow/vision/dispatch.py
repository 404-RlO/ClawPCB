"""Pre-design screening from public blind inputs. No design or agent calls."""
from pathlib import Path
import json, sys, hashlib

LIMITS = {"parts": 100, "pads": 300, "multi_pad_nets": 80}

def select(data, *, b10=False):
    parts = list(data.values()) if b10 else data["parts"]
    if not parts or not isinstance(parts, list):
        raise ValueError("Expected nonempty blind parts list")
    nets = {}
    pads = 0
    for part in parts:
        for pad in part["pads"]:
            pads += 1
            name = pad[1] if b10 else pad["net"]
            if name:
                nets[name] = nets.get(name, 0) + 1
    if not pads:
        raise ValueError("Missing pad data")
    counts = dict(parts=len(parts), pads=pads,
                  multi_pad_nets=sum(n >= 2 for n in nets.values()))
    hits = [k for k, minimum in LIMITS.items() if counts[k] >= minimum]
    return dict(version=1, counts=counts, limits=LIMITS, hits=hits,
                suggested="1+4+1" if len(hits)>=2 else "1+1")

def screen(folder):
    task = folder/"input/task.json"
    b10 = not task.is_file()
    src = folder/"parts.json" if b10 else task
    raw = src.read_bytes()
    return dict(select(json.loads(raw.decode("utf-8-sig")), b10=b10),
                source=src.relative_to(folder).as_posix(),
                sha256=hashlib.sha256(raw).hexdigest())

if __name__ == "__main__":
    print(json.dumps(screen(Path(sys.argv[1])), indent=2))
