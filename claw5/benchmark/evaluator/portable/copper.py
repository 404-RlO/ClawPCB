"""KiCad worker for fixed-layout experiments. Run via route.py."""

import atexit
import hashlib
import json
import sys
from pathlib import Path

if "--help" in sys.argv:
    print(__doc__)
    sys.exit()
import pcbnew as p
import wx
from mask import extract_masks

sink = wx.LogStderr()
old = wx.Log.SetActiveTarget(sink)
atexit.register(wx.Log.FlushActive)
root = Path(sys.argv[1])
action = sys.argv[2]
b = p.LoadBoard(str(root / "board.kicad_pcb"))
L = [p.F_Cu, p.B_Cu]


def xy(x):
    return [x.x / 1e6, x.y / 1e6]


def uid(u):
    return u.m_Uuid.AsString()


def ring(c):
    return [xy(c.CPoint(i)) for i in range(c.PointCount())]


def poly(g):
    return [
        [ring(g.Outline(i))] + [ring(g.Hole(i, j)) for j in range(g.HoleCount(i))]
        for i in range(g.OutlineCount())
    ]


def save(name, obj):
    (root / name).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf8")


def fingerprint():
    def fp(f):
        x = f.GetPosition()
        return (
            f.GetReference(),
            f.GetFPIDAsString(),
            x.x,
            x.y,
            f.GetOrientationDegrees(),
            f.GetLayer(),
            sorted(
                (
                    u.GetNumber(),
                    u.GetNetname(),
                    u.GetPosition().x,
                    u.GetPosition().y,
                    u.GetSizeX(),
                    u.GetSizeY(),
                    u.GetDrillSizeX(),
                    u.GetDrillSizeY(),
                )
                for u in f.Pads()
            ),
        )

    return hashlib.sha256(
        json.dumps(sorted(fp(f) for f in b.GetFootprints())).encode()
    ).hexdigest()


if b.GetCopperLayerCount() != 2:
    raise ValueError("Two copper layers required")
if "--multi-width" in sys.argv:
    # A source stripped of tracks can still retain *generated* KiCad teardrop
    # caches. Never send those to the search. Keep user zones, rule areas and
    # pad settings, then have KiCad regenerate teardrops from the new traces.
    generated = [z for z in b.Zones() if z.IsTeardropArea()]
    retained = sorted(uid(z) for z in b.Zones() if not z.IsTeardropArea())
    original = len(generated)
    if action in ("begin", "add"):
        if list(b.GetTracks()) or any(z.IsLocked() or z.GetIsRuleArea() for z in generated):
            raise ValueError("Expected a blank with unlocked generated zones")
        for zone in generated:
            b.Delete(zone)
        if any(z.IsTeardropArea() for z in b.Zones()) or sorted(uid(z) for z in b.Zones()) != retained:
            raise ValueError("Unexpected change to persistent zones")
    save(action + "-zones.json", dict(
        generated_before=original,
        generated_after=sum(z.IsTeardropArea() for z in b.Zones()),
        retained=retained, enabled=sum(pad.GetTeardropsEnabled() for pad in b.GetPads()),
    ))
if action in ("begin", "add"):
    if list(b.GetTracks()):
        raise ValueError("Expected unrouted input")
    if action == "add":
        data = json.loads((root / "selected.json").read_text(encoding="utf8"))

        def point(x, y):
            return p.VECTOR2I(round(x * 1e6), round(y * 1e6))

        for name, x, y, u, v, l, w in data["lines"]:
            t = p.PCB_TRACK(b)
            t.SetNet(b.FindNet(name))
            t.SetLayer(L[l])
            t.SetStart(point(x, y))
            t.SetEnd(point(u, v))
            t.SetWidth(round(w * 1e6))
            b.Add(t)
        for name, x, y, d, h in data["vias"]:
            t = p.PCB_VIA(b)
            t.SetNet(b.FindNet(name))
            t.SetPosition(point(x, y))
            t.SetLayerPair(*L)
            t.SetWidth(round(d * 1e6))
            t.SetDrill(round(h * 1e6))
            b.Add(t)
    if action == "begin":
        for z in b.Zones():
            z.UnFill()
        b.BuildConnectivity()
        init = b.GetConnectivity()
        physical = {}
        for u in b.GetPads():
            if u.GetNetname() and uid(u) not in physical:
                same = {
                    uid(t)
                    for t in init.GetConnectedItems(u)
                    if t.GetClass() == "PAD" and t.GetNetname() == u.GetNetname()
                }
                same.add(uid(u))
                physical.update(dict.fromkeys(same, min(same)))
    f = p.ZONE_FILLER(b)
    f.Fill(b.Zones())
if action == "preview":
    # Read-only diagnostic in memory. This board is never saved.
    for z in b.Zones():
        if not z.GetIsRuleArea():
            z.SetIslandRemovalMode(p.ISLAND_REMOVAL_MODE_NEVER)
    filler = p.ZONE_FILLER(b)
    filler.Fill(b.Zones())
b.BuildConnectivity()
c = b.GetConnectivity()
pads = [u for u in b.GetPads() if any(u.IsOnLayer(l) for l in L)]
if action == "begin":
    outline = p.SHAPE_POLY_SET()
    if not b.GetBoardPolygonOutlines(outline, False):
        raise ValueError("Broken board edge")
    rows = []
    for u in pads:
        layers = [i for i, j in enumerate(L) if u.IsOnLayer(j)]
        plated = u.GetAttribute() == p.PAD_ATTRIB_PTH
        npth = u.GetAttribute() == p.PAD_ATTRIB_NPTH
        thermal = {}
        for z in b.Zones():
            if (
                z.GetIsRuleArea()
                or not z.GetNetname()
                or z.GetNetname() != u.GetNetname()
            ):
                continue
            if z.GetPadConnection() not in (
                [p.ZONE_CONNECTION_THERMAL, p.ZONE_CONNECTION_THT_THERMAL]
                if plated
                else [p.ZONE_CONNECTION_THERMAL]
            ):
                continue
            for l in layers:
                if z.IsOnLayer(L[l]):
                    thermal[l] = (
                        z.GetThermalReliefGap() + z.GetThermalReliefSpokeWidth() * 0.65
                    ) / 1e6
        rows.append(
            dict(
                ref=u.GetParentFootprint().GetReference(),
                pin=u.GetNumber(),
                value=u.GetParentFootprint().GetValue(),
                footprint=u.GetParentFootprint().GetFPIDAsString(),
                physical=physical.get(uid(u), uid(u)),
                thermal=thermal,
                id=uid(u),
                xy=xy(u.GetPosition()),
                net=u.GetNetname() if not npth else "",
                cls=u.GetNetClassName(),
                layers=layers,
                plated=plated,
                shapes=poly(u.GetEffectivePolygon(L[layers[0]])),
                drill=xy(u.GetDrillSize()),
            )
        )
    keepouts = [
        dict(
            layers=[k for k, j in enumerate(L) if a.IsOnLayer(j)],
            tracks=a.GetDoNotAllowTracks(),
            vias=a.GetDoNotAllowVias(),
            polys=poly(a.Outline()),
        )
        for a in b.Zones()
        if a.GetIsRuleArea()
    ]
    # Copper artwork (especially net ties) has no owned routing port.
    import itertools

    for obj in itertools.chain(
        b.GetDrawings(), *(fp.GraphicalItems() for fp in b.GetFootprints())
    ):
        if obj.GetLayer() not in L:
            continue
        g = p.SHAPE_POLY_SET()
        obj.TransformShapeToPolygon(g, obj.GetLayer(), 0, 1000, p.ERROR_OUTSIDE)
        if g.OutlineCount():
            keepouts.append(
                dict(
                    layers=[L.index(obj.GetLayer())],
                    tracks=True,
                    vias=True,
                    art=True,
                    polys=poly(g),
                )
            )
    # Some converted projects serialize only a subset of the rule fields.
    # Preserve KiCad's resolved values for fields absent in the project file.
    settings = b.GetDesignSettings()
    native_rules = dict(
        min_copper_edge_clearance=settings.m_CopperEdgeClearance / 1e6,
        min_via_annular_width=settings.m_ViasMinAnnularWidth / 1e6,
        min_hole_clearance=settings.m_HoleClearance / 1e6,
        min_hole_to_hole=settings.m_HoleToHoleMin / 1e6,
        min_connection=settings.m_MinConn / 1e6,
    )
    save(
        "input.json",
        dict(
            native_rules=native_rules,
            pads=rows,
            outline=poly(outline),
            keepouts=keepouts,
            masks=extract_masks(b, p),
            layout=fingerprint(),
        ),
    )
groups = {}
if action == "cam":
    # Read centre lines from the reopened native board, not the solver trace.
    tracks, holes = [], []
    for track in b.GetTracks():
        name = track.GetNetname()
        if isinstance(track, p.PCB_VIA):
            if (track.TopLayer(), track.BottomLayer()) != tuple(L):
                raise ValueError("Expected a through via")
            if track.GetWidth(L[0]) != track.GetWidth(L[1]):
                raise ValueError("Different via diameters")
            holes.append([name, *xy(track.GetPosition()), track.GetWidth(L[0]) / 1e6,
                          track.GetDrillValue() / 1e6])
        else:
            if isinstance(track, p.PCB_ARC):
                raise ValueError("Arc probes unsupported")
            tracks.append([name, *xy(track.GetStart()), *xy(track.GetEnd()),
                           L.index(track.GetLayer()), track.GetWidth() / 1e6])
    save("native-route.json", dict(lines=tracks, vias=holes))
for u in pads:
    if not u.GetNetname() or uid(u) in groups:
        continue
    members = {
        uid(t)
        for t in c.GetConnectedItems(u)
        if t.GetClass() == "PAD" and t.GetNetname() == u.GetNetname()
    }
    members.add(uid(u))
    groups.update(dict.fromkeys(members, min(members)))
zones = []
planes = []
for a in b.Zones():
    if a.GetIsRuleArea():
        continue
    for i, l in enumerate(L):
        if a.IsOnLayer(l) and a.HasFilledPolysForLayer(l):
            g = a.GetFilledPolysList(l)
            if action in ("begin", "add", "preview", "actual"):
                planes.append(dict(net=a.GetNetname(), side=i, polys=poly(g)))
            zones.append(
                dict(
                    net=a.GetNetname(),
                    side=i,
                    area=round(g.Area() / 1e12, 5),
                    count=g.OutlineCount(),
                )
            )
save(
    action + ".json",
    dict(
        planes=planes,
        groups=groups,
        unconnected=c.GetUnconnectedCount(False),
        zones=zones,
        layout=fingerprint(),
    ),
)
if action == "add":
    if not p.SaveBoard(str(root / "routed.kicad_pcb"), b):
        raise IOError("write failed")
