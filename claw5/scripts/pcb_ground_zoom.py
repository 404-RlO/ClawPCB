"""Refine existing reference vias on measured two-layer copper, without adding vias.

The candidate lattice only covers the neighbourhood of the current allocation.
New positions must meet every measured pin limit in every supplied model.
Actual refill, CAM, DRC and connectivity checks remain mandatory.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import shapely as sh

if __package__:
    from .pcb_ground_plan import matrix
    from .pcb_plane import distances
else:
    from pcb_ground_plan import matrix
    from pcb_plane import distances


def neighbourhood(
    top, bottom, exclusion, bounds, current, fixed, *, pitch, radius, margin, spacing
):
    """Use the main bottom island and actual top ground, excluding all locked holes."""
    if min(pitch, radius, margin, spacing) <= 0 or not current:
        raise ValueError("invalid via search")
    x0, y0, x1, y1 = bounds
    main = max(sh.get_parts(bottom.buffer(-margin)), key=lambda p: p.area)
    copper = top.buffer(-margin)
    for shape in (main, copper, exclusion):
        sh.prepare(shape)
    n = int(np.ceil(radius / pitch))
    offsets = np.mgrid[-n : n + 1, -n : n + 1].reshape(2, -1).T
    feasible = []
    for center in current:
        xy = (np.rint((np.array(center) - [x0, y0]) / pitch) + offsets) * pitch + [x0, y0]
        x, y = xy.round(6).T
        valid = (
            (x >= x0)
            & (x < x1)
            & (y >= y0)
            & (y < y1)
            & ((x - center[0]) ** 2 + (y - center[1]) ** 2 < radius**2)
            & sh.contains_xy(main, x, y)
            & sh.contains_xy(copper, x, y)
            & ~sh.intersects_xy(exclusion, x, y)
        )
        for u, v in fixed:
            valid &= (x - u) ** 2 + (y - v) ** 2 >= (spacing - 1e-7) ** 2
        feasible.append(np.column_stack((x[valid], y[valid])))
    return np.unique(np.vstack(feasible), axis=0)


def reassign(fixed, costs, sites, size, spacing):
    """Hold all other vias still. A new contact may serve several islands."""
    fixed, costs, sites = map(np.asarray, (fixed, costs, sites))
    if (
        costs.ndim != 3
        or fixed.shape != costs.shape[:2]
        or sites.shape != (costs.shape[2], 2)
        or size <= 0
        or size > len(sites)
        or spacing <= 0
        or not np.isfinite(sites).all()
        or np.isnan(costs).any()
        or np.isnan(fixed).any()
        or (costs < 0).any()
        or (fixed < 0).any()
    ):
        raise ValueError("invalid joint model")
    selected = list(range(size))
    current = np.minimum(fixed, costs[..., :size].min(axis=-1))
    if not np.isfinite(current).all():
        raise ValueError("missing existing path")
    for _ in range(2):
        before = selected.copy()
        for j in range(size):
            rest = selected[:j] + selected[j + 1 :]
            alternative = np.minimum(fixed, costs[..., rest].min(axis=-1)) if rest else fixed
            required = alternative > current + 1e-7
            # Test all stations against every pin for which this via is essential.
            feasible = (costs[required] <= current[required][:, None] + 1e-7).all(axis=0)
            for i in rest:
                feasible &= np.sum((sites - sites[i]) ** 2, axis=1) >= (spacing - 1e-7) ** 2
            choices = np.flatnonzero(feasible)
            if not choices.size:
                continue
            potential = np.minimum(current[..., None], costs[..., choices])
            benefit = ((current[..., None] - potential) * (1 + current[..., None])).sum(axis=(0, 1))
            idx = benefit.argmax()
            if benefit[idx] > 1e-7:
                selected[j] = int(choices[idx])
                current = potential[..., idx]
        if before == selected:
            break
    return selected, current


def refine(
    record,
    top,
    bottom,
    bounds,
    smd,
    movable,
    fixed,
    contacts,
    models,
    exclusion,
    *,
    pitch=0.05,
    radius=2.0,
    margin=0.16,
    spacing=1.2,
):
    """Refine a freshly computed coarse proposal. Never import a previous board."""
    current = list(movable)
    for old, new in record["moves"]:
        if old is not None:
            current.remove(tuple(old))
        if new is not None:
            current.append(tuple(new))
    size = len(current)
    if not size:
        return record
    audit = dict(
        status="RETAINED",
        pitch=pitch,
        radius=radius,
        spacing=spacing,
        margin=margin,
        before_moves=record["moves"],
        before_models=record["models"],
    )
    retained = dict(record, zoom=audit)
    candidates = neighbourhood(
        top,
        bottom,
        exclusion,
        bounds,
        current,
        fixed,
        pitch=pitch,
        radius=radius,
        margin=margin,
        spacing=spacing,
    )
    audit["candidates"] = len(candidates)
    if not len(candidates):
        audit["reason"] = "empty lattice"
        return retained
    pts = np.vstack((current, candidates))
    anchors, costs, caps = [], [], []
    for mode, settings in models.items():
        caps.append([record["models"][mode]["pins"][k] for k in smd])
        ends = list(fixed) + list(contacts[mode])
        a, b = matrix(
            top,
            bottom,
            bounds,
            list(smd.values()),
            ends,
            pts,
            caps[-1],
            settings["step"],
            settings["erosion"],
        )
        anchors.append(a)
        costs.append(b)
    caps = np.array(caps)
    if not np.allclose(
        np.minimum(anchors, np.array(costs)[:, :, :size].min(axis=2)), caps, atol=0.00011, rtol=0
    ):
        audit["reason"] = "coarse allocation could not be reproduced"
        return retained
    selected, estimate = reassign(anchors, costs, pts, size, spacing)
    if selected == list(range(size)):
        audit["reason"] = "no strict improvement"
        return retained
    chosen = list(map(tuple, pts[selected].tolist()))
    reports = {}
    for i, (mode, settings) in enumerate(models.items()):
        actual = distances(
            top,
            bottom,
            smd,
            list(fixed) + chosen + list(contacts[mode]),
            bounds,
            settings["step"],
            settings["erosion"],
        )
        by_pin = {k: actual["pins"][k]["mm"] for k in smd}
        values = np.array(list(by_pin.values()))
        if (values > caps[i] + 1e-7).any() or not np.allclose(
            values, estimate[i], atol=0.00011, rtol=0
        ):
            audit["reason"] = "inverse check failed: " + mode
            return retained
        reports[mode] = dict(
            p90=actual["p90"],
            worst=actual["worst"],
            pins=by_pin,
            improved=int((values < caps[i] - 1e-7).sum()),
            worse=[],
        )
    retired = [p for p in movable if p not in chosen]
    added = [p for p in chosen if p not in movable]
    count = max(len(retired), len(added))
    moves = list(
        zip(retired + [None] * (count - len(retired)), added + [None] * (count - len(added)))
    )
    audit["status"] = "PREDICTED"
    return dict(record, models=reports, moves=moves, zoom=audit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "matrix",
        type=Path,
        help="JSON fixed[model,pin], costs[model,pin,site], sites, size, spacing",
    )
    args = parser.parse_args()
    indices, predicted = reassign(**json.loads(args.matrix.read_bytes()))
    print(json.dumps(dict(indices=indices, predicted=predicted.tolist()), allow_nan=False))
