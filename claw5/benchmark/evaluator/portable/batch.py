"""Select the fixed-layout trial by the blind project's stackup."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bench
from portable import industrial, route


def layer_count(path):
    # Read only the standard KiCad layer table. Both workers additionally
    # validate the actual stackup with pcbnew before attempting any search.
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            if line.strip() == "(layers":
                break
        else:
            raise ValueError("Missing layer table")
        names = set()
        for line in f:
            if line.strip() == ")":
                break
            hit = re.match(r'^\s*\(\d+\s+"((?:F|B|In\d+)\.Cu)"\s', line)
            if hit:
                names.add(hit[1])
        if not {"F.Cu", "B.Cu"} <= names:
            raise ValueError("Unrecognised copper stackup")
        return len(names)


def batch(projects, dest, *, jobs=2, timeout=60, explore=False):
    """Each fresh subdirectory is independent. An incomplete case fails the batch."""
    sources = [Path(p).resolve() for p in projects]
    dest = Path(dest).resolve()
    if not sources or len(set(p.name.casefold() for p in sources)) != len(sources):
        raise ValueError("Use distinct project directory names")
    dest.mkdir(parents=True)

    def one(src):
        d = dest / src.name
        try:
            layers = layer_count(src / "board.kicad_pcb")
            if layers == 2:
                report = route.run(src, d, explore=explore)
            else:
                report = industrial.run(src, d, timeout=timeout)
            return dict(
                project=src.name,
                layers=layers,
                hard=report["hard"],
                opens=report.get("opens"),
                status=report.get("status")
                or ("REVIEW" if report["hard"] else "BLOCK"),
                sha256=bench.digest(d / "result.json"),
            )
        except Exception as exc:
            return dict(
                project=src.name,
                hard=False,
                status="INVALID",
                reason=type(exc).__name__ + " " + str(exc),
            )

    with ThreadPoolExecutor(jobs) as workers:
        rows = list(workers.map(one, sources))
    bench.write(dest / "batch.json", rows)
    for row in rows:
        print(row)
    return all(row["hard"] for row in rows)

if __name__ == "__main__":
    # Delegate to the same parser as the documented batch command.
    sys.argv.insert(1, "route-fixed")
    bench.main()
