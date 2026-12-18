"""Rank layout candidates or audit a read-back EasyEDA geometry snapshot (mil)."""
import argparse
import heapq
import json
import math
from pathlib import Path

MM = 0.0254


def read(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return data.get("value", data)


def pads(board):
    return {f"{ref}.{p['padNumber']}": (p["x"], p["y"])
            for ref, component in board["footprint"].items()
            for p in component["pins"] if p["padNumber"]}


def ordered_path(board, net, points, layer):
    """Check explicit pad-center waypoints on a single-layer shortest route (mil)."""
    def key(pt):
        return tuple(round(x, 3) for x in pt)
    graph = {}
    for trace in board["tracks"]:
        if trace["net"] == net and trace["l"] == layer:
            a, b = key(trace["a"]), key(trace["b"])
            for u, v in ((a, b), (b, a)):
                graph.setdefault(u, []).append((math.dist(u, v), v))
    def shortest(a, b):
        queue, seen = [(0, a)], set()
        while queue:
            length, node = heapq.heappop(queue)
            if node in seen:
                continue
            if node == b:
                return length
            seen.add(node)
            for step, dest in graph.get(node, []):
                heapq.heappush(queue, (length + step, dest))
        return math.inf
    nodes = [key(p) for p in points]
    if len(nodes) < 2 or not all(n in graph for n in nodes):
        return False
    length = sum(shortest(a, b) for a, b in zip(nodes, nodes[1:]))
    return math.isfinite(length) and abs(length - shortest(nodes[0], nodes[-1])) < .01


def via_pad_gaps(board):
    """Nearest drill-edge gap per SMD land, conservatively using its rotated bounding box."""
    for ref, part in board["footprint"].items():
        for pad in part["pins"]:
            if not pad["padNumber"] or pad["hole"]:
                continue
            width, height = pad["pad"][1:3]
            if min(width, height) <= 0:
                raise ValueError("Missing land dimensions")
            angle = math.radians(pad["rotation"])
            c, s = math.cos(angle), math.sin(angle)
            for via in board["vias"]:
                x, y = via["x"] - pad["x"], via["y"] - pad["y"]
                dx = max(0, abs(c*x + s*y) - width/2)
                dy = max(0, abs(c*y - s*x) - height/2)
                yield f"{ref}.{pad['padNumber']}", (math.hypot(dx, dy) - via["holeDiameter"]/2) * MM


def evaluate(board, rules):
    positions = pads(board)
    failures = []
    metrics = {}
    if "min_via_pad_gap_mm" in rules:
        gaps = list(via_pad_gaps(board))
        if gaps:
            metrics["via_pad_gap_mm"] = round(min(gap for _, gap in gaps), 5)
        failures.extend(sorted({"via-pad:" + pad for pad, gap in gaps
                                if gap < rules["min_via_pad_gap_mm"]}))
    for rule in rules.get("nearby_vias", []):
        origin = positions[rule["pad"]]
        count = sum(1 for via in board["vias"] if via["net"] == rule["net"]
                    and math.dist(origin, (via["x"], via["y"])) * MM <= rule["radius_mm"])
        metrics[rule["id"]] = count
        if count < rule["min_count"]:
            failures.append(rule["id"])
    for ref, anchor in rules.get("fixed", {}).items():
        part = board["footprint"][ref]
        if math.dist((part["x"], part["y"]), anchor) > .1:
            failures.append("anchor:" + ref)
    for rule in rules.get("distance", []):
        distance = math.dist(*(positions[key] for key in rule["pads"])) * MM
        metrics[rule["id"]] = round(distance, 4)
        if not rule.get("min", 0) <= distance <= rule.get("max", math.inf):
            failures.append(rule["id"])
    for path in rules.get("paths", []):
        if not ordered_path(board, path["net"], [positions[p] for p in path["pads"]], path["layer"]):
            failures.append("path:" + path["id"])
    for name, group in rules.get("groups", {}).items():
        nets = set(group["nets"])
        tracks = [t for t in board["tracks"] if t["net"] in nets]
        vias = [v for v in board["vias"] if v["net"] in nets]
        if {t["net"] for t in tracks} != nets:
            failures.append(name + ":missing")
        if any(t["l"] not in group["layers"] for t in tracks):
            failures.append(name + ":layers")
        if len(vias) > group["max_vias"]:
            failures.append(name + ":vias")
        metrics[name + "_vias"] = len(vias)
        metrics[name + "_mm"] = round(sum(math.dist(t["a"], t["b"]) for t in tracks) * MM, 4)
    metrics["total_mm"] = round(sum(math.dist(t["a"], t["b"]) for t in board["tracks"]) * MM, 4)
    metrics["vias"] = len(board["vias"])
    metrics["segments"] = len(board["tracks"])
    cost = sum(metrics[k] * weight for k, weight in rules.get("weights", {}).items())
    return {"violations": failures, "metrics": metrics, "cost": round(cost, 5)}


def reference_coverage(board, nets, contains, step_mm=.05):
    """Length-weighted centerline sample. contains(layer, x_mm, y_mm) tests the adjacent plane."""
    if not math.isfinite(step_mm) or step_mm <= 0:
        raise ValueError("step_mm must be finite and positive")
    total = covered = 0.0
    for track in board["tracks"]:
        if track["net"] not in nets:
            continue
        a, b = track["a"], track["b"]
        length = math.dist(a, b) * MM
        if not length:
            continue
        count = math.ceil(length / step_mm)
        total += length
        for i in range(count):
            fraction = (i + .5) / count
            point = [(u + (v - u) * fraction) * MM for u, v in zip(a, b)]
            if contains(track["l"], *point):
                covered += length / count
    if not total:
        raise ValueError("No measurable tracks")
    return {"length_mm": round(total, 4), "covered_mm": round(covered, 4),
            "percent": round(100 * covered / total, 3), "step_mm": step_mm}


def rank(candidates):
    valid = [r for r in candidates if not r["violations"]]
    if not valid:
        raise ValueError("No candidate satisfies all required constraints")
    return min(valid, key=lambda item: item["cost"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("rules", type=Path)
    cli.add_argument("geometry", type=Path, nargs="+")
    args = cli.parse_args()
    rules = read(args.rules)
    results = [dict(file=p.name, **evaluate(read(p), rules)) for p in args.geometry]
    print(json.dumps(results, indent=2))
    if not any(not item["violations"] for item in results):
        raise SystemExit(1)
    print("Selected:", rank(results)["file"])


if __name__ == "__main__":
    main()
