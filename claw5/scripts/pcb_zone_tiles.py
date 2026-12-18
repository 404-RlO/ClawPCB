"""Cover a simple polygon with conservative axis-aligned boxes in board coordinates.

Only the coarse planner uses this cover. The detailed router and final clearance
checks must keep the exact polygon. A disconnected slice gets one box per part.
"""

import argparse
import json
import math
from itertools import pairwise
from pathlib import Path

import shapely as sh


def tiles(vertices):
    """Return [xmin, ymin, xmax, ymax] rows; keep disconnected spans separate."""
    points = list(vertices)
    if len(points) < 3 or any(len(p) != 2 or not all(map(math.isfinite, p)) for p in points):
        raise ValueError("expected finite 2-D polygon vertices")
    shape = sh.Polygon(points)
    if not shape.is_valid or not 0 < shape.area < math.inf:
        raise ValueError("invalid zone polygon")
    x0, _, x1, _ = shape.bounds
    width = x1 - x0
    # Open left/right clip bounds avoid dropping vertical boundary segments.
    left, right = x0 - width, x1 + width
    if not math.isfinite(left) or not math.isfinite(right):
        return [list(shape.bounds)]
    boxes = []
    for lo, hi in pairwise(sorted({y for _, y in points})):
        band = sh.clip_by_rect(shape, left, lo, right, hi)
        for part in sh.get_parts(band):
            if part.area > 0:
                boxes.append(list(part.bounds))
    # GEOS clipping can lose very narrow fragments. Verify *coverage*, including
    # the boundary, instead of accepting an area tolerance or a sampled grid.
    cover = sh.union_all([sh.box(*row) for row in boxes])
    if not cover.covers(shape):
        return [list(shape.bounds)]
    return sorted(boxes, key=lambda b: (b[1], b[0], b[3], b[2]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("polygon", type=Path, help="JSON array of [x, y] vertices")
    args = parser.parse_args()
    print(json.dumps(tiles(json.loads(args.polygon.read_bytes())), allow_nan=False))
