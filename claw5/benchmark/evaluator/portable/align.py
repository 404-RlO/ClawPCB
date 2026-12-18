"""Align existing parallel runs and bends on fixed, two-layer grid routes.

The optional data['alignment_groups'] is an iterable of net name lists.
Electrical constraints take precedence. This produces a trial, not a DRC
certificate. Always compare native refill, reopen and copper checks.
"""

import re
from collections import defaultdict
from itertools import pairwise
from math import dist, hypot

import shapely as sh

if __package__:
    from .simplify import _chains, _direction, _point, _Scene
elif __name__ != "__main__":
    from simplify import _chains, _direction, _point, _Scene

# Conservative exclusions for unlabeled inputs. Explicit guards are also
# accepted; the caller must identify any additional length-matched groups.
_GUARD = re.compile(
    r"GND|GROUND|EARTH|SHIELD|VCC|VDD|VSS|VBAT|VBUS|VREF|VSYS|VIN|VOUT|POWER|PWR|"
    r"ADC|DAC|REF|ANALOG|I2S|PHASE|CURRENT|SENSE|ISENSE|AVDD|SUPPLY|LDO|VREG|DCDC|VCORE|"
    r"CLOCK|CLK|SCL|SCK|TCK|XTAL|XIN|XOUT|OSC|MCLK|BCK|CRYSTAL|"
    r"USB|DIFF|LVDS|HDMI|PCIE|MIPI|CAN[HL]|ETHERNET|(?:^|\W)(?:DP|DM)\d*(?:\W|$)|"
    r"(?:^|[^A-Z])\d+(?:\.\d+)?V\d*|[+-]$|^[+-]|^NET-\(|^UNCONNECTED"
)


def _guards(names, data):
    blocked = set(data.get("protected_nets", ()))
    for field in ("power_nets", "ground_nets", "clock_nets", "sensitive_nets"):
        blocked.update(data.get(field, ()))
    for pair in data.get("differential_pairs", ()):
        blocked.update(pair)
    for p in data["pads"]:
        if _GUARD.search(p.get("cls", "").upper()):
            blocked.add(p["net"])
    upper = {name.upper() for name in names}
    for name in names:
        label = name.upper().strip("/")
        if not label or _GUARD.search(label):
            blocked.add(name)
        # Complementary suffixes, also when followed by a lane number.
        match = re.search(r"([PN+-])(\d*)$", name.upper())
        if match:
            complement = {"P": "N", "N": "P", "+": "-", "-": "+"}[match[1]]
            if name.upper()[: match.start()] + complement + match[2] in upper:
                blocked.add(name)
    return blocked


def _family(n):
    return re.sub(r"\d+", "#", n.upper())


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _coordinates(a, b):
    # Canonical tangent and normal make track order irrelevant.
    dx, dy = _direction(a, b)
    if dx < 0 or (dx == 0 and dy < 0):
        dx, dy = -dx, -dy
    scale = hypot(dx, dy)
    pos = (dx * a[1] - dy * a[0]) / scale
    lo, hi = sorted(_dot((dx, dy), p) / scale for p in (a, b))
    return (dx, dy), pos, lo, hi


def _length(row):
    return dist(row[1], row[2])


def _trios(rows, scene):
    fixed, terminals = scene.anchors(rows)
    for ids, path, _, _ in _chains(rows, fixed | terminals):
        for i in range(len(ids) - 2):
            a, b, c, d = path[i : i + 4]
            h, m, r = (_direction(p, q) for p, q in pairwise((a, b, c, d)))
            if m != h and m != r and _dot(m, h) == _dot(m, r) == 1:
                yield tuple(ids[i : i + 3]), (a, b, c, d), (h, m, r)


def _shift(path, vectors, amount):
    a, b, c, d = path
    h, _m, r = vectors
    sign = 1 if h == r else -1
    u = _point(b[0] + h[0] * amount, b[1] + h[1] * amount)
    v = _point(c[0] + r[0] * sign * amount, c[1] + r[1] * sign * amount)
    return a, u, v, d


class _Plan:
    """Observe the original board once. Freeze each measurement's witnesses."""

    def __init__(self, lines, vias, data, frame):
        self.rows = [
            (n, _point(x, y), _point(u, v), side, w) for n, x, y, u, v, side, w in lines
        ]
        self.scene = _Scene(data, frame, vias, self.rows)
        self.blocked = _guards({r[0] for r in self.rows}, data)
        self.families = {r[0]: _family(r[0]) for r in self.rows}
        for i, names in enumerate(data.get("alignment_groups", ())):
            for name in names:
                self.families[name] = i
        self.spans = [_coordinates(a, b) for _, a, b, _, _ in self.rows]
        self.geom = [sh.LineString([a, b]) for _, a, b, _, _ in self.rows]
        self.tree = sh.STRtree(self.geom)
        self.joints = defaultdict(list)
        self.gap = frame["clearance"]
        self.changed = {}
        for j, (name, a, b, layer, w) in enumerate(self.rows):
            for pt in (a, b):
                self.joints[name, layer, pt].append(j)
        self.trios = list(_trios(self.rows, self.scene))
        self.eligible = {
            ids[1]: (ids, path, directions)
            for ids, path, directions in self.trios
            if self.rows[ids[1]][0] not in self.blocked
        }

    def near(self, i, radius):
        _name, _, _, side, w = self.rows[i]
        for j in sorted(
            self.tree.query(self.geom[i], predicate="dwithin", distance=radius)
        ):
            other, _, _, layer, width = self.rows[j]
            if i != j and side == layer and width == w and other not in self.blocked:
                yield int(j)

    def targets(self, i):
        ids, path, (h, m, r) = self.eligible[i]
        net, _, _, layer, w = self.rows[i]
        a, b, c, d = path
        pitch = w + self.gap
        axis, p, lo, hi = self.spans[i]
        slope = (axis[0] * h[1] - axis[1] * h[0]) / hypot(*axis)
        peers = {1: [], -1: []}
        radius = 5 * pitch
        for j in self.near(i, radius):
            other = self.rows[j][0]
            ax, q, x, y = self.spans[j]
            if ax != axis:
                continue
            overlap = min(hi, y) - max(lo, x)
            if net == other:
                if (
                    j not in ids
                    and -radius < overlap < -pitch
                    and abs(q - p) <= pitch
                    and min(hi - lo, y - x) >= 2 * pitch
                ):
                    yield "axis", (q - p) / slope, (j,)
                continue
            if self.families[net] != self.families[other] or abs(q - p) > radius:
                continue
            if overlap > max(pitch, 0.35 * min(hi - lo, y - x)):
                peers[1 if q > p else -1].append((abs(q - p), j, x, y))
            # Parallel incoming legs of matching bends determine how far
            # apart the outgoing legs should be, including a 45-degree run.
            if overlap < -pitch or abs(q - p) < pitch:
                continue
            for k, point in ((ids[0], b), (ids[2], c)):
                normal, value, start, end = self.spans[k]
                for pt in self.rows[j][1:3]:
                    if dist(point, pt) > 5 * pitch:
                        continue
                    for t in self.joints[other, layer, pt]:
                        direction, offset, s, e = self.spans[t]
                        gap = abs(value - offset)
                        if (
                            normal == direction
                            and pitch <= gap <= radius
                            and min(end, e) - max(start, s) >= pitch
                            and _dot(
                                _direction(point, a if point == b else d),
                                _direction(
                                    pt, next(z for z in self.rows[t][1:3] if z != pt)
                                ),
                            )
                            > 0
                        ):
                            target = q + (gap if p > q else -gap)
                            yield "elbow", (target - p) / slope, (j, t, k)
        if all(peers.values()):
            (_, l, ls, le), (_, u, us, ue) = (min(v) for v in peers.values())
            if (
                self.rows[l][0] != self.rows[u][0]
                and min(hi, le, ue) - max(lo, ls, us) > pitch
            ):
                yield (
                    "pitch",
                    ((self.spans[l][1] + self.spans[u][1]) / 2 - p) / slope,
                    (l, u),
                )
        if h == r:
            # A lone S bend has a constant-length degree of freedom. Even
            # its lead lengths where the bend is not already in a bundle.
            if not any(peers.values()) and min(dist(a, b), dist(c, d)) * 1.8 < max(
                dist(a, b), dist(c, d)
            ):
                yield "balance", (dist(c, d) - dist(a, b)) / (2 * hypot(*h)), ()
        elif not all(m):
            # Compare the shorter bevel of like trapezoids. Moving both
            # shoulders inward lengthens the axial run and reduces diagonal.
            shorter = min(ids[::2], key=lambda j: _length(self.rows[j]))
            cut = _length(self.rows[shorter])
            pairs = []
            for j in self.near(i, 20 * pitch):
                if j not in self.eligible or self.spans[j][0] != axis:
                    continue
                other_ids, _, (fh, _fm, fr) = self.eligible[j]
                if fh == fr or not set(other_ids).isdisjoint(ids):
                    continue
                ref = min(other_ids[::2], key=lambda t: _length(self.rows[t]))
                target = _length(self.rows[ref])
                if 0.4 <= target < cut - 0.04:
                    pairs.append((target, ref))
            if pairs:
                target, ref = max(pairs)
                yield "bevel", (target - cut) / 2**0.5, (ref, shorter)
        else:
            # Set small 90-degree corner cuts to the prevailing nearby size.
            # Only lengthen a diagonal (never lengthen the electrical path).
            cut = dist(b, c)
            if cut < 1.0:
                for j in self.near(i, 12 * pitch):
                    if j not in self.eligible:
                        continue
                    _, _, (other_h, other_m, other_r) = self.eligible[j]
                    if (
                        other_h != other_r
                        and all(other_m)
                        and 0.4 <= _length(self.rows[j]) <= 1.0
                        and _length(self.rows[j]) > cut
                    ):
                        yield "cut", (cut - _length(self.rows[j])) / 2**0.5, (j,)

    def safe(self, ids, path, proposed, directions):
        net, _, _, side, width = self.rows[ids[1]]
        old = [dist(a, b) for a, b in pairwise(path)]
        new = [dist(a, b) for a, b in pairwise(proposed)]
        if any(l < 0.4 - 1e-6 for l in new) or sum(new) > sum(old) + 1e-7:
            return False
        if tuple(_direction(a, b) for a, b in pairwise(proposed)) != directions:
            return False
        if all(directions[1]) and new[1] > max(1.0, old[1]) + 1e-6:
            return False
        if not self.scene.clear(net, side, width, proposed):
            return False
        before = sh.LineString(path)
        after = sh.LineString(proposed)
        reach = 2.5 * (self.gap + width)
        for j in self.scene.tree.query(
            after, predicate="dwithin", distance=self.scene.radius + width / 2
        ):
            obj, owner, layers, _, kind = self.scene.obstacles[j]
            if owner != net or side not in layers or kind not in ("pad", "via"):
                continue
            radius = (
                0 if kind == "pad" else self.scene.via_radius[net, _point(obj.x, obj.y)]
            )
            if after.distance(obj) <= radius + width / 2 + 0.006 < before.distance(obj):
                return False
        nearby = set(self.tree.query(after, predicate="dwithin", distance=reach))
        for j in nearby.union(self.changed):
            other, start, end, layer, w = self.rows[j]
            if j in ids or side != layer:
                continue
            obj = self.changed.get(j, self.geom[j])
            if j in self.changed and after.distance(obj) > reach:
                continue
            if other == net and (path[0] in (start, end) or path[-1] in (start, end)):
                continue
            # Never create a new same-net bypass, squeeze an unrelated
            # signal or start a previously absent run in a cramped spacing.
            if other == net:
                if after.distance(obj) <= (w + width) / 2 + 0.006:
                    return False
            elif (
                other in self.blocked or self.families[net] != self.families[other]
            ) and (after.distance(obj) + 1e-6 < before.distance(obj)):
                return False
        return True

    def error(self, kind, i, refs, positions, lengths):
        left, _, right = self.eligible[i][0]
        if kind == "balance":
            return abs(lengths[left] - lengths[right])
        if kind == "cut":
            return abs(lengths[i] - lengths[refs[0]])
        if kind == "bevel":
            return abs(lengths[refs[0]] - lengths[refs[1]])
        if kind == "axis":
            return abs(positions[i] - positions[refs[0]])
        if kind == "pitch":
            return abs(2 * positions[i] - positions[refs[0]] - positions[refs[1]])
        j, t, k = refs
        return abs(abs(positions[i] - positions[j]) - abs(positions[t] - positions[k]))

    def observations(self):
        result = {}
        for i in self.eligible:
            for kind, shift, refs in self.targets(i):
                key = (kind, i, refs)
                if kind == "elbow":
                    j, t, k = refs
                    if any(
                        (kind, idx, ends) in result
                        for idx, ends in (
                            (j, (i, k, t)),
                            (t, (k, i, j)),
                            (k, (t, j, i)),
                        )
                    ):
                        continue
                result[key] = shift
        return result

    def run(self, lines, audit, bundles_only=False):
        choices = []
        priority = {
            "pitch": 0,
            "elbow": 1,
            "axis": 2,
            "cut": 3,
            "bevel": 3,
            "balance": 4,
        }
        positions = [span[1] for span in self.spans]
        lengths = list(map(_length, self.rows))
        impacted = defaultdict(set)
        for key in self.observations():
            kind, i, refs = key
            for edge in (*self.eligible[i][0], *refs):
                impacted[edge].add(key)
        for i, (ids, path, vectors) in self.eligible.items():
            pitch = self.gap + self.rows[i][-1]
            targets = list(self.targets(i))
            for kind, shift, witnesses in targets:
                if bundles_only and kind not in ("pitch", "elbow"):
                    continue
                if abs(shift) < 0.025 or vectors[0] != vectors[2] and shift > 0:
                    continue
                if kind == "balance" and len(targets) > 1:
                    continue
                step = min(abs(shift), 3 * pitch) * (1 if shift > 0 else -1)
                if kind != "balance" and abs(shift) > 3 * pitch:
                    continue
                choices.append(
                    (priority[kind], -abs(step), i, kind, shift, witnesses, step)
                )
        out = list(lines)
        frozen = set()
        moved = set()
        for _, _, i, kind, shift, refs, step in sorted(choices):
            ids, path, vectors = self.eligible[i]
            if frozen.intersection(ids) or moved.intersection(refs):
                continue
            proposal = _shift(path, vectors, step)
            if not self.safe(ids, path, proposal, vectors):
                continue
            # Score against a fixed set of original witnesses. Do not gain
            # alignment by moving a bundle outside the measurement window.
            pos, lens = positions.copy(), lengths.copy()
            for k, (x, y) in zip(ids, pairwise(proposal)):
                pos[k] = _coordinates(x, y)[1]
                lens[k] = dist(x, y)
            affected = set.union(*(impacted[k] for k in ids))
            delta = defaultdict(float)
            for key in sorted(affected):
                delta[key[0]] += self.error(*key, pos, lens) - self.error(
                    *key, positions, lengths
                )
            if any(d > 1e-5 for d in delta.values()) or delta[kind] >= -0.01:
                continue
            positions, lengths = pos, lens
            net, _, _, side, w = self.rows[i]
            self.scene.record(proposal, net, side, w)
            for k, (a, b), (x, y) in zip(ids, pairwise(path), pairwise(proposal)):
                if self.rows[k][1] != a:
                    x, y = y, x
                out[k] = (net, *x, *y, side, w)
                self.changed[k] = sh.LineString([x, y])
            frozen.update((*ids, *refs))
            moved.update(ids)
            audit.append(
                {
                    "kind": kind,
                    "net": net,
                    "ids": ids,
                    "refs": refs,
                    "offset": step,
                    "initial": shift,
                }
            )
        return out


def align(lines, vias, data, frame, *, bundles_only=False):
    """Return tracks in input order without changing widths, layers or vias.

    With bundles_only, adjust only existing neighboring parallel signals in
    one family. Skip isolated S bends and single-net corner normalization.
    """
    if len(lines) < 3 or any(
        _point(x, y) == _point(u, v) for _, x, y, u, v, _, _ in lines
    ):
        return list(lines)
    for _, x, y, u, v, _, _ in lines:
        dx = abs(round(x * 1e6) - round(u * 1e6))
        dy = abs(round(y * 1e6) - round(v * 1e6))
        if dx and dy and dx != dy:
            return list(lines)
    return _Plan(lines, vias, data, frame).run(lines, [], bundles_only)


if __name__ == "__main__":
    import argparse

    argparse.ArgumentParser(description=__doc__).parse_args()
