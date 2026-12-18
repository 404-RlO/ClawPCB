"""Project non-pad mask openings into the two-layer router's search grid.

KiCad-side extraction has no Shapely dependency. Coordinates are in mm.
The board, rules, zones and all existing artwork are read-only.
"""

from itertools import chain


def _contours(poly):
    def ring(path):
        return [[pt.x / 1e6, pt.y / 1e6]
                for pt in (path.CPoint(i) for i in range(path.PointCount()))]

    return [[ring(poly.Outline(i))] +
            [ring(poly.Hole(i, j)) for j in range(poly.HoleCount(i))]
            for i in range(poly.OutlineCount())]


def extract_masks(b, p):
    """Serialize artwork openings and adjacent copper zone intent, per side."""
    sides = {p.F_Mask: 0, p.B_Mask: 1}
    settings = b.GetDesignSettings()
    gap = max(0, settings.m_SolderMaskToCopperClearance) / 1e6
    openings = []
    zones = []

    def artwork():
        yield from b.GetDrawings()
        for fp in b.GetFootprints():
            yield from chain(fp.GraphicalItems(), fp.GetFields())

    for item in artwork():
        layer = item.GetLayer()
        if layer not in sides or (hasattr(item, "IsVisible") and not item.IsVisible()):
            continue
        poly = p.SHAPE_POLY_SET()
        if item.GetClass() in ("PCB_TEXT", "PCB_FIELD"):
            if not item.GetText().strip():
                continue
            item.TransformTextToPolySet(poly, 0, 1000, p.ERROR_OUTSIDE)
        else:
            item.TransformShapeToPolygon(poly, layer, 0, 1000, p.ERROR_OUTSIDE)
        if not poly.OutlineCount():
            raise ValueError(f"Unresolved mask geometry: {item.GetClass()}")
        openings.append({"side": sides[layer], "polys": _contours(poly)})

    all_zones = chain(b.Zones(), *(fp.Zones() for fp in b.GetFootprints()))
    copper_or_mask = [zone for zone in all_zones if not zone.GetIsRuleArea()]
    for zone in copper_or_mask:
        for layer, side in sides.items():
            if zone.IsOnLayer(layer):
                openings.append({"side": side, "polys": _contours(zone.Outline())})
    if openings:
        for zone in copper_or_mask:
            for side, layer in enumerate((p.F_Cu, p.B_Cu)):
                if zone.IsOnLayer(layer):
                    zones.append({"side": side, "net": zone.GetNetname(),
                                  "polys": _contours(zone.Outline())})
    return {"gap": gap, "openings": openings, "zones": zones}


def apply_masks(data, mask, width, via, clearance):
    """Block vias and unrelated tracks at mask openings, preserving pad access.

    Net IDs follow the router convention, sorted from one. An opening touching
    only one pad net may carry that net. A single covering plane is weaker
    evidence when no pads touch. Ambiguous or unowned openings block tracks.
    """
    import shapely as sh

    raw = data.get("masks")
    if not raw or not raw["openings"]:
        return []

    def geometry(polys):
        return sh.union_all([sh.Polygon(ring, holes).buffer(0)
                             for ring, *holes in polys if len(ring) >= 3])

    names = sorted({pad["net"] for pad in data["pads"] if pad["net"]})
    ids = {name: i for i, name in enumerate(names, 1)}
    pads = data["pads"]
    index = sh.STRtree([geometry(pad["shapes"]) for pad in pads])
    planes = [(z["net"], z["side"], geometry(z["polys"])) for z in raw["zones"]]
    gap = max(raw["gap"], clearance)
    audit = []
    for opening in raw["openings"]:
        side, shape = opening["side"], geometry(opening["polys"])
        if shape.is_empty:
            raise ValueError("Empty opening after mask conversion")
        owners = {pads[i]["net"] for i in index.query(shape, predicate="intersects")
                  if side in pads[i]["layers"]}
        if not owners:
            owners = {name for name, layer, g in planes
                      if side == layer and shape.intersects(g)}
            if len(owners) == 1 and not any(
                layer == side and g.covers(shape) for _, layer, g in planes
            ):
                owners.clear()
        owner = next(iter(owners)) if len(owners) == 1 else ""
        net = ids.get(owner, -1)
        mask(shape, net, [side], gap + width / 2, gap + via / 2)
        audit.append({"side": side, "net": owner, "bounds": list(shape.bounds)})
    return audit
