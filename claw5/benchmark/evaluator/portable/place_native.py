"""KiCad-only placement bridge. Read a trackless copy, apply an entire pose set."""

import json


def extract(board, pcb):
    parts, fixed, poses, identities = {}, {}, {}, {}
    if board.GetCopperLayerCount() != 2 or list(board.GetTracks()):
        raise ValueError("Expected a trackless two-layer board")
    if any(z.GetIsRuleArea() and z.GetDoNotAllowFootprints() for z in board.Zones()):
        raise ValueError("Footprint keepout requires additional mechanical constraints")
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        loc = fp.GetPosition()
        x, y = loc.x, loc.y
        angle = fp.GetOrientationDegrees() % 360
        pads = list(fp.Pads())
        if angle % 90 or (pads and ref in parts):
            raise ValueError("Unsupported angle or duplicate electrical reference")
        uid = fp.m_Uuid.AsString()
        identities[uid] = [
            ref,
            fp.GetFPIDAsString(),
            fp.GetValue(),
            fp.GetLayer(),
            fp.IsLocked(),
            sorted(
                (
                    u.m_Uuid.AsString(),
                    u.GetNumber(),
                    u.GetNetname(),
                    u.GetSizeX(),
                    u.GetSizeY(),
                    u.GetDrillSizeX(),
                    u.GetDrillSizeY(),
                    int(u.GetShape()),
                )
                for u in pads
            ),
        ]
        if not pads:
            identities[uid].append([x, y, angle])
            continue
        poses[ref] = [x, y, int(angle)]
        if fp.IsLocked() or fp.GetLayer() != pcb.F_Cu:
            fixed[ref] = "locked or back"
        fp.SetOrientationDegrees(0)
        box = fp.GetBoundingBox(False, False)
        parts[ref] = {
            "value": fp.GetValue(),
            "footprint": fp.GetFPIDAsString(),
            "box": [
                (box.GetLeft() - x) / 1e6,
                (y - box.GetBottom()) / 1e6,
                (box.GetRight() - x) / 1e6,
                (y - box.GetTop()) / 1e6,
            ],
            "pads": sorted(
                [
                    u.GetNetname(),
                    (u.GetPosition().x - x) / 1e6,
                    (y - u.GetPosition().y) / 1e6,
                ]
                for u in pads
            ),
        }
    return {"parts": parts, "fixed": fixed, "poses": poses, "identity": identities}


def worker(folder, action):
    import pcbnew as pcb
    import wx

    sink = wx.LogStderr()
    _previous = wx.Log.SetActiveTarget(sink)
    src = str(folder / "board.kicad_pcb")
    board = pcb.LoadBoard(src)
    if action == "apply":
        before = extract(pcb.LoadBoard(src), pcb)
        target = json.loads((folder / "target.json").read_bytes())
        if target.keys() != before["parts"].keys() or any(
            target[k] != before["poses"][k] for k in before["fixed"]
        ):
            raise ValueError("Changed inventory or native lock")
        for fp in board.GetFootprints():
            if not list(fp.Pads()):
                continue
            ref = fp.GetReference()
            x, y, angle = target[ref]
            if target[ref] != before["poses"][ref]:
                fp.SetOrientationDegrees(angle)
                fp.SetPosition(pcb.VECTOR2I(x, y))
        for zone in board.Zones():
            zone.UnFill()
        board.BuildConnectivity()
        filler = pcb.ZONE_FILLER(board)
        filler.Fill(board.Zones())
        if not pcb.SaveBoard(src, board, True):
            raise ValueError("Saving placement failed")
        board = pcb.LoadBoard(src)
    result = extract(board, pcb)
    if action == "apply" and (
        result["poses"] != target
        or any(before[k] != result[k] for k in ("parts", "identity", "fixed"))
    ):
        raise ValueError("Reopened pose, footprint or pad identity changed")
    with (folder / "footprints.json").open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


def relabel(folder):
    """Only translate movable visible reference text. Keep size, orientation and layer."""
    import pcbnew as pcb
    import wx

    sink = wx.LogStderr()
    _previous = wx.Log.SetActiveTarget(sink)
    src = str(folder / "candidate" / "board.kicad_pcb")
    b = pcb.LoadBoard(src)
    fixed = set(json.loads((folder / "placement.json").read_bytes())["fixed"])
    box = b.GetBoardEdgesBoundingBox()

    def bounds(obj):
        q = obj.GetBoundingBox()
        return q.GetLeft(), q.GetTop(), q.GetRight(), q.GetBottom()

    def hits(a, b):
        return all(
            a[k] < b[k + 2] + 200000 and b[k] < a[k + 2] + 200000 for k in (0, 1)
        )

    scope = folder / "label-targets.json"
    targets = set(json.loads(scope.read_bytes())) if scope.exists() else None
    busy = []
    todo = []
    for f in b.GetFootprints():
        bb = f.GetBoundingBox(False, False)
        rect = bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()
        busy.append(rect)
        ref = f.Reference()
        if ref.IsVisible() and ref.GetLayer() == pcb.F_SilkS:
            if (
                f.GetReference() in fixed
                or f.IsLocked()
                or ref.IsLocked()
                or (targets is not None and ref.m_Uuid.AsString() not in targets)
            ):
                busy.append(bounds(ref))
            else:
                todo.append((f, rect))
    for z in b.GetDrawings():
        if z.GetLayer() == pcb.F_SilkS:
            busy.append(bounds(z))
    for obj in b.GetTracks():
        if isinstance(obj, pcb.PCB_VIA):
            busy.append(bounds(obj))
    changes = {}
    for f, (l, t, r, bottom) in sorted(todo, key=lambda item: item[0].GetReference()):
        label = f.Reference()
        pos = label.GetPosition()
        x, y, u, v = bounds(label)
        half_x, half_y = (u - x) // 2, (v - y) // 2
        cx, cy = (l + r) // 2, (t + bottom) // 2
        options = []
        for h in range(250000, 8250001, 250000):
            for s in range(-5000000, 5000001, 250000):
                for a, c in [
                    (cx + s, t - h - half_y),
                    (cx + s, bottom + h + half_y),
                    (l - h - half_x, cy + s),
                    (r + h + half_x, cy + s),
                ]:
                    options.append((h * 2 + abs(s), a, c))
        for _, a, c in sorted(options):
            rect = (a - half_x, c - half_y, a + half_x, c + half_y)
            if (
                rect[0] < box.GetLeft() + 500000
                or rect[1] < box.GetTop() + 500000
                or rect[2] > box.GetRight() - 500000
                or rect[3] > box.GetBottom() - 500000
            ):
                continue
            if not any(hits(rect, item) for item in busy):
                nx, ny = pos.x + a - (x + u) // 2, pos.y + c - (y + v) // 2
                changes[f.GetReference()] = [[pos.x, pos.y], [nx, ny]]
                label.SetPosition(pcb.VECTOR2I(nx, ny))
                busy.append(bounds(label))
                break
        else:
            raise ValueError("No readable reference position")
    if targets is not None and not changes:
        raise ValueError("No movable reference in the native findings")
    if not pcb.SaveBoard(src, b, True):
        raise ValueError("Cannot save reference text")
    (folder / "labels.json").write_text(json.dumps(changes), encoding="utf8")
