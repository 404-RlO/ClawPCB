"""Replay cleanup against an already verified, fully routed reference."""

import argparse
import json
import re
import tempfile
from collections import Counter
from pathlib import Path

from sweep import (
    HOME,
    PCB,
    STEPS,
    check,
    compare_verified,
    emit,
    geometry,
    load,
    lost_pairs,
    proposal,
    read,
    receipts,
    sha,
    signature,
    table,
)
from viewer import lane_measurement


def audit(previous, current, guide):
    """Require an exact pre-cleanup comparison, including the same via locations."""
    step = STEPS.index("cleanup") + 1
    prefix = current / f"{step - 1}-{STEPS[step - 2]}.epcb2"
    result = current / f"{step}-cleanup.epcb2"
    record = load(result.with_suffix(".json"))
    prior = previous / "teardrops"
    dest = current / "teardrops"
    for root in [previous, current]:
        stop = load(root / "stop.json")
        check(
            stop["state"] == "TARGET_MET"
            and stop["board"] == sha(root / "teardrops/project" / PCB)
            and stop["comparison"] == sha(root / "comparison.json")
            and stop["checklist"] == sha(root / "teardrops/checklist.json"),
            "unverified result",
        )
    before = read(prior / "project" / PCB)
    after = read(dest / "project" / PCB)
    check(
        signature(before) == signature(read(prefix)) and record["source"] == sha(prefix),
        "different input",
    )
    check(
        record["output"] == sha(result) and signature(read(result)) == signature(after),
        "different output",
    )
    check(dict(table(before, "VIA")) == dict(table(after, "VIA")), "changed drills")
    baseline = HOME / load(current / "stop.json")["baseline"] / "teardrops"
    old, _, _, models = receipts(baseline)
    bundle = load(guide / "channels.json")["joint"]
    edits, moves = proposal(read(prefix), models, None, bundle, None, old, "cleanup")
    check(not moves and json.loads(json.dumps(edits)) == record["changes"], "stale changes")
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "check.epcb2"
        emit(prefix, copy, edits, {})
        check(sha(copy) == sha(result), "incorrect edit replay")
    repeated, _ = proposal(after, models, None, bundle, None, old, "cleanup")
    check(not repeated, "unresolved cleanup candidates")
    comparisons = {}
    for stage in ("strict", "teardrops"):
        initial, final = (receipts(f / stage) for f in [previous, current])
        delta = compare_verified(initial, final)
        check(not any(delta["plane_issues"].values()), "return regression")
        ground = {}
        for name, a in initial[3].items():
            b = final[3][name]
            ground[name] = dict(
                Counter(
                    "equal"
                    if v["mm"] == b["pins"][k]["mm"]
                    else "shorter"
                    if b["pins"][k]["mm"] < v["mm"]
                    else "longer"
                    for k, v in a["pins"].items()
                )
            )
        lanes = [lane_measurement(f / stage, bundle) for f in [previous, current]]
        check(lanes[0]["pairs"] and not lost_pairs(*lanes), "bundle regression")
        comparisons[stage] = {"delta": delta, "ground": ground, "lanes": lanes}
    return {
        "changes": Counter(v["reason"] for v in edits.values()),
        "segments_removed": sum(len(v["ids"]) - len(v["route"]) for v in edits.values()),
        "residual": len(repeated),
        "comparisons": comparisons,
        "metrics": [geometry(folder / "project" / PCB)["counts"] for folder in [prior, dest]],
        "production_approved": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous")
    parser.add_argument("current")
    parser.add_argument("--guide", default="planeFresh01")
    args = parser.parse_args()
    names = [args.previous, args.current, args.guide]
    check(all(re.fullmatch("[A-Za-z0-9_-]+", n) for n in names), "batch")
    print(json.dumps(audit(*(HOME / n for n in names)), indent=2))
