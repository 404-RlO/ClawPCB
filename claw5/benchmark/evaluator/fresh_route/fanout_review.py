"""Read-only comparison against the previous routed and teardropped board."""

import argparse
import json
import re
from collections import Counter

from sweep import (
    HOME,
    PCB,
    STEPS,
    arc_features,
    check,
    compare_verified,
    complexity,
    inputs,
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


def route_data(rows):
    tracks, objects = inputs(rows)
    return ([(*e, 0) for e in tracks] + list(arc_features(rows)), [o for o in objects if o[2] != "arc"])


def audit(previous, current, guide):
    """Keep full legacy style diagnostics separate from the fixed acceptance checklist."""
    from pcb_fanout_style import pad_arcs

    folders = [r / "teardrops" for r in (previous, current)]
    measurements = [receipts(f) for f in folders]
    before, after = [read(f / "project" / PCB) for f in folders]
    for root, folder in zip((previous, current), folders):
        stop = load(root / "stop.json")
        check(
            stop["state"] == "TARGET_MET"
            and stop["board"] == sha(folder / "project" / PCB)
            and stop["comparison"] == sha(root / "comparison.json")
            and stop["checklist"] == sha(folder / "checklist.json"),
            "unverified result",
        )
    step = STEPS.index('fanout') + 1
    prefix = current / f"{step - 1}-{STEPS[step-2]}.epcb2"
    record = load(current / f"{step}-fanout.json")
    check(
        record["source"] == sha(prefix) and signature(read(prefix)) == signature(before),
        "different geometry before fanout",
    )
    check(
        record["output"] == sha(current / f"{step}-fanout.epcb2")
        and signature(read(current / f"{step}-fanout.epcb2")) == signature(after),
        "fanout output changed",
    )
    reference = HOME / load(current / "stop.json")["baseline"] / "teardrops"
    old, _, _, models = receipts(reference)
    bundle = load(guide / "channels.json")["joint"]
    replay, moves = proposal(read(prefix), models, None, bundle, None, old, "fanout")
    check(not moves and json.loads(json.dumps(replay)) == record["changes"], "different fanout replay")
    check(dict(table(before, "VIA")) == dict(table(after, "VIA")), "via change")
    lanes = [lane_measurement(f, bundle) for f in folders]
    check(lanes[0]["pairs"] and not lost_pairs(*lanes), "paired lanes")
    delta = compare_verified(*measurements)
    check(not any(delta["plane_issues"].values()), "ground regression")
    ground = {}
    for model, a in measurements[0][3].items():
        b = measurements[1][3][model]
        counts = Counter(
            "equal"
            if v["mm"] == b["pins"][k]["mm"]
            else "shorter"
            if b["pins"][k]["mm"] < v["mm"]
            else "longer"
            for k, v in a["pins"].items()
        )
        ground[model] = dict(pins=len(a["pins"]), **counts)
    stats = []
    for rows, (g, cam, _, _), root in zip((before, after), measurements, (previous, current)):
        stats.append(
            {
                "name": root.name,
                "pad_arc_ends": pad_arcs(*route_data(rows)),
                "counts": g["counts"],
                "equivalent": complexity(g, rows),
                "direction": g["direction"],
                "stairs": g["stairs"]["count"],
                "via_short": g["stairs"]["via_short"],
                "area": cam["groups"][0]["area"],
                "drops": load(root / "comparison.json")["finish"],
            }
        )
    check(stats[1]["pad_arc_ends"] <= stats[0]["pad_arc_ends"], "more curved launches")
    return {
        "results": stats,
        "chains": len(replay),
        "nets": len({v["net"] for v in replay.values()}),
        "previous_comparison": delta,
        "ground": ground,
        "lanes": lanes,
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
