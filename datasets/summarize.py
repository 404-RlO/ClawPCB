"""Read a local management index. Emit aggregate counts only, never identifiers."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path


def summarize(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    ids = {row["题号"].strip() for row in rows}
    if not rows or "" in ids or len(ids) != len(rows):
        raise ValueError("Expected one row per nonempty problem ID")
    categories = Counter(r["用途"] for r in rows)
    labels = {"仅 Claw5 开发", "仅 Claw6 开发", "两代开发", "仅诊断", "练习", "保留"}
    if not categories.keys() <= labels:
        raise ValueError("Unknown split")
    a = {r["题号"] for r in rows if r["Claw5划分"] == "开发"}
    b = {r["题号"] for r in rows if r["Claw6分组"] in ("核心", "扩展")}
    for r in rows:
        key = r["题号"]
        held = "保留" in (r["Claw5划分"], r["Claw6分组"])
        if held != (r["用途"] == "保留") or (held and (key in a or key in b)):
            raise ValueError("Held-out split conflict")
        if (key in a, key in b) != (r["用途"] in ("仅 Claw5 开发", "两代开发"),
                                     r["用途"] in ("仅 Claw6 开发", "两代开发")):
            raise ValueError("Development split conflict")
    return {
        "problem_ids": len(ids),
        "claw5_ids": sum(bool(r["Claw5划分"]) for r in rows),
        "claw6_ids": sum(bool(r["Claw6分组"]) for r in rows),
        "development": {"claw5": len(a), "claw6": len(b), "common": len(a & b),
                        "union": len(a | b)},
        "diagnostic_only": categories["仅诊断"],
        "held_out": categories["保留"],
        "practice": categories["练习"],
    }


if __name__ == "__main__":
    print(json.dumps(summarize(Path(sys.argv[1])), indent=2))
