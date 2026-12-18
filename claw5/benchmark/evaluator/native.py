"""KiCad Python bridge. Rebuild a submission using the frozen board and allowed edits."""

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def pads(board):
    return Counter(
        (fp.GetReference(), pad.GetNumber(), pad.GetNetname())
        for fp in board.GetFootprints()
        for pad in fp.Pads()
    )


def stats(board):
    vias = 0
    length = 0
    by_net = Counter()
    for t in board.GetTracks():
        if isinstance(t, p.PCB_VIA):
            vias += 1
        else:
            length += t.GetLength()
            by_net[t.GetNetname()] += t.GetLength()
    return dict(
        pads=sum(pads(board).values()),
        parts=len(list(board.GetFootprints())),
        vias=vias,
        length_mm=round(p.ToMM(int(length)), 3),
        by_net_mm={k: round(p.ToMM(int(v)), 3) for k, v in by_net.items()},
    )


def routing_metrics(board):
    """Count straight-segment bends outside terminals. Leave arcs separate."""
    from collections import defaultdict

    joints = defaultdict(list)
    terminals = defaultdict(list)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            terminals[pad.GetNetname()].append(pad)
    arcs = 0
    for t in board.GetTracks():
        net = t.GetNetname()
        if isinstance(t, p.PCB_VIA):
            terminals[net].append(t)
            continue
        arc = isinstance(t, p.PCB_ARC)
        arcs += int(arc)
        a, b = t.GetStart(), t.GetEnd()
        for start, end in ((a, b), (b, a)):
            joints[net, t.GetLayer(), start.x, start.y].append(
                None if arc else (end.x - start.x, end.y - start.y)
            )
    bends = 0
    for (net, layer, x, y), dirs in joints.items():
        if len(dirs) != 2 or None in dirs:
            continue
        (ax, ay), (bx, by) = dirs
        if ax * by == ay * bx:
            continue
        if not any(
            term.IsOnLayer(layer) and term.HitTest(p.VECTOR2I(x, y))
            for term in terminals[net]
        ):
            bends += 1
    board.BuildConnectivity()
    return dict(
        stats(board),
        straight_bends=bends,
        arcs=arcs,
        unconnected=board.GetConnectivity().GetUnconnectedCount(False),
    )


def load(path):
    board = p.LoadBoard(str(path))
    require(board is not None, "Cannot load board")
    return board


def check_task(board, task):
    expected = Counter(
        (r, "" if pad[5] and not pad[1] and pad[6][1] == pad[5] else pad[0], pad[1])
        for r, part in task["parts"].items()
        for pad in part["pads"]
    )
    require(pads(board) == expected, "Wrong source nets")
    require(board.GetCopperLayerCount() == task["layers"], "Wrong stack")
    box = board.GetBoardEdgesBoundingBox()
    for m, expected_size in zip([box.GetWidth(), box.GetHeight()], task["size_mil"]):
        require(abs(p.ToMM(m) - expected_size * 0.0254) < 0.06, "Wrong outline")


def place(root, file):
    board = load(root / "board.kicad_pcb")
    task = json.loads((root / "task.json").read_text(encoding="utf8"))
    check_task(board, task)
    poses = json.loads(file.read_text())["parts"]
    require(set(poses) == set(task["parts"]), "Missing placement")
    for fp in board.GetFootprints():
        x, y, a = poses[fp.GetReference()]
        fp.SetPosition(p.VECTOR2I_MM(100 + x * 0.0254, 50 + y * 0.0254))
        fp.SetOrientationDegrees(a)
        fp.Reference().SetPosition(fp.GetPosition())
    p.SaveBoard(str(root / "placed.kicad_pcb"), board)
    require(p.ExportSpecctraDSN(board, str(root / "route.dsn")), "DSN export failed")


def accept(root, submission, output):
    original = load(root / "board.kicad_pcb")
    candidate = load(submission)
    mode_b = (root / "task.json").is_file()
    require(pads(original) == pads(candidate), "Terminal mismatch")
    require(
        original.GetCopperLayerCount() == candidate.GetCopperLayerCount(),
        "Stack mismatch",
    )
    if mode_b:
        check_task(
            original, json.loads((root / "task.json").read_text(encoding="utf8"))
        )

    def inventory(board):
        items = list(board.GetFootprints())
        # Non-electrical decorations can legitimately share REF** in mode A.
        # Bind those by original location in addition to the designator.
        result = {
            fp.GetReference()
            if mode_b
            else (
                fp.GetReference(),
                fp.GetPosition().x,
                fp.GetPosition().y,
                fp.GetLayer(),
                fp.GetFPIDAsString(),
            ): fp
            for fp in items
        }
        require(len(result) == len(items), "Duplicate reference")
        return result

    before, after = inventory(original), inventory(candidate)
    require(before.keys() == after.keys(), "Part inventory mismatch")
    box = original.GetBoardEdgesBoundingBox()
    for name, fp in before.items():
        new = after[name]
        require(new.GetLayer() == fp.GetLayer(), "Layer changed")
        if mode_b:
            require(box.Contains(new.GetPosition()), "Part outside board: " + name)
            fp.SetPosition(new.GetPosition())
            fp.SetOrientationDegrees(new.GetOrientationDegrees())
            fp.Reference().SetPosition(new.Reference().GetPosition())
        else:
            require(
                fp.GetPosition() == new.GetPosition()
                and fp.GetOrientationDegrees() == new.GetOrientationDegrees(),
                "Placement changed",
            )

        def footprint(f):
            return sorted(
                (
                    pad.GetNumber(),
                    pad.GetNetname(),
                    pad.GetPosition().x,
                    pad.GetPosition().y,
                    pad.GetSizeX(),
                    pad.GetSizeY(),
                    pad.GetDrillSizeX(),
                    pad.GetDrillSizeY(),
                )
                for pad in f.Pads()
            )

        require(footprint(fp) == footprint(new), "Pad geometry changed: " + str(name))
    # Only route primitives can cross the trust boundary. Keep the original rules,
    # outline, layers, pours, pad shapes and pin nets even if the submission changed them.
    require(not list(original.GetTracks()), "Input must not contain routing")
    for track in candidate.GetTracks():
        net = original.FindNet(track.GetNetname())
        require(net is not None and track.GetNetname(), "Invalid net")
        item = track.Duplicate()
        item.SetNet(net)
        original.Add(item)
    output.mkdir()
    if mode_b:
        poses = {
            name: [
                round((p.ToMM(fp.GetPosition().x) - 100) / 0.0254, 4),
                round((p.ToMM(fp.GetPosition().y) - 50) / 0.0254, 4),
                fp.GetOrientationDegrees() % 360,
            ]
            for name, fp in before.items()
        }
        (output / "poses.json").write_text(json.dumps(poses, indent=2), encoding="utf8")
    for suffix in ("pro", "dru"):
        source = root / ("board.kicad_" + suffix)
        if source.exists():
            shutil.copyfile(source, output / source.name)
    dest = output / "board.kicad_pcb"
    p.SaveBoard(str(dest), original)
    restored = load(dest)
    require(
        pads(restored) == pads(candidate) and stats(restored) == stats(candidate),
        "Replay mismatch",
    )
    (output / "metrics.json").write_text(
        json.dumps(stats(restored), indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=["place", "import", "accept", "dsn", "stats", "measure"])
    cli.add_argument("root", type=Path)
    cli.add_argument("file", type=Path)
    cli.add_argument("out", type=Path, nargs="?")
    args = cli.parse_args()
    import pcbnew as p

    # pcbnew initialises wx.LogGui. Replace it before the first LoadBoard to
    # prevent font fallback notices from blocking unattended runs.
    import wx

    sink = wx.LogStderr()
    original_logger = wx.Log.SetActiveTarget(sink)
    require(wx.Log.GetActiveTarget() is sink, "KiCad console logger unavailable")
    import atexit

    atexit.register(wx.Log.FlushActive)
    if args.mode == "place":
        place(args.root, args.file)
    elif args.mode == "import":
        b = load(args.root / "placed.kicad_pcb")
        require(p.ImportSpecctraSES(b, str(args.file)), "SES import failed")
        p.SaveBoard(str(args.root / "routed.kicad_pcb"), b)
    elif args.mode == "accept":
        accept(args.root, args.file, args.out)
    elif args.mode in ("stats", "measure"):
        measure = routing_metrics if args.mode == "measure" else stats
        args.file.write_text(
            json.dumps(measure(load(args.root / "board.kicad_pcb")), indent=2),
            encoding="utf8",
        )
    elif args.mode == "dsn":
        board = load(args.root / "board.kicad_pcb")
        p.SaveBoard(str(args.root / "placed.kicad_pcb"), board)
        require(p.ExportSpecctraDSN(board, str(args.file)), "DSN export failed")
