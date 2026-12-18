"""Generate local oscillator poses in mm. The caller must rebuild and audit each zone."""

import math
from itertools import combinations, product


def variants(poses, zones, rules, step):
    """Keep the original first, then narrow the widest mouths and vary row depth.

    Each load moves inward by half, one or one and a half steps. The optional
    row motion translates both loads and their feedback resistor together.
    No part rotates and neither the crystal nor the controller moves.
    """
    if not math.isfinite(step) or step <= 0:
        raise ValueError("positive crystal pattern step required")
    original = {ref: list(p) for ref, p in poses.items()}
    if not all(len(p) == 3 and all(map(math.isfinite, p)) for p in original.values()):
        raise ValueError("invalid crystal pose")
    by_id = {z["id"]: z for z in zones}
    ids = [r["id"] for r in rules["rules"]]
    if (
        not ids
        or len(by_id) != len(zones)
        or len(set(ids)) != len(ids)
        or set(ids) != set(by_id)
    ):
        raise ValueError("inconsistent crystal groups")
    groups = []
    for rule in rules["rules"]:
        a, b = rule["loads"]
        feedback = rule.get("feedback")
        crystal = rule["crystal"]
        members = [a, b, crystal] + ([feedback] if feedback else [])
        if not set(members) <= original.keys():
            raise ValueError("missing oscillator member")
        guard = by_id[rule["id"]].get("guard")
        p, q = (guard[0], guard[-1]) if guard else (original[a][:2], original[b][:2])
        width = math.dist(p, q)
        if not math.isfinite(width) or width <= 0:
            raise ValueError("invalid guard opening")
        axis = tuple((v - u) / width for u, v in zip(p, q))
        span = sum((original[b][i] - original[a][i]) * axis[i] for i in range(2))
        if span < 0:
            a, b = b, a
        normal = (-axis[1], axis[0])
        if (
            sum(
                ((p[i] + q[i]) / 2 - original[crystal][i]) * normal[i] for i in range(2)
            )
            < 0
        ):
            normal = tuple(-d for d in normal)
        groups.append((width, a, b, feedback, axis, normal, abs(span)))
    groups.sort(key=lambda g: -g[0])

    choices = [original]
    shifts = (step / 2, step, step * 1.5)

    def add(edits):
        candidate = {ref: p.copy() for ref, p in original.items()}
        for group, shrink, depth in edits:
            width, a, b, feedback, axis, normal, span = group
            if shrink and 2 * shrink >= min(width, span):
                return
            for ref, amount in ((a, shrink), (b, -shrink), (feedback, 0)):
                if not ref or not (amount or depth):
                    continue
                for i in range(2):
                    candidate[ref][i] = round(
                        original[ref][i] + amount * axis[i] + depth * normal[i], 8
                    )
        if candidate not in choices:
            choices.append(candidate)

    for i, group in enumerate(groups):
        for shrink in shifts:
            add([(group, shrink, 0)])
            if len(choices) == 20:
                return choices
        if i == 0 and len(groups) > 2:
            # Reserve space for simultaneous moves even with many groups.
            for shrink in shifts:
                add([(g, shrink, 0) for g in groups])
    for group in groups:
        if group[3]:
            for shrink, depth in product((step, 0), (step / 2, -step / 2)):
                add([(group, shrink, depth)])
                if len(choices) == 20:
                    return choices
    for pair in combinations(groups, 2):
        for amounts in product(shifts, repeat=2):
            add([(g, s, 0) for g, s in zip(pair, amounts)])
            if len(choices) == 20:
                return choices
    return choices


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__, epilog=variants.__doc__)
    cli.parse_args()
    cli.print_help()
