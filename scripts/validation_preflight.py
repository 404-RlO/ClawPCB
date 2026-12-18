"""Offline capability preflight and scoped evidence reports; no hardware execution."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from claw2.validation import selection_preflight, reference_preflight, read_json
from claw2.validation_evidence import capture_s3_evidence, assess_s3_evidence, REFERENCE_ID


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional new report file; existing files are not overwritten")
    commands = parser.add_subparsers(dest="command", required=True)
    parts = commands.add_parser("components")
    parts.add_argument("part_ids", nargs="+")
    parts.add_argument("--domain", choices=["firmware", "analog", "physical"], default="firmware")
    reference = commands.add_parser("reference")
    reference.add_argument("reference_id")
    capture = commands.add_parser("capture-s3-evidence")
    capture.add_argument("--project", default="button_led")
    case = commands.add_parser("case")
    case.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "components":
            result = selection_preflight(args.part_ids, args.domain, ROOT)
            eligible = result["eligible_to_attempt"]
        elif args.command == "reference":
            result = reference_preflight(args.reference_id, ROOT)
            eligible = result["source_bindings_valid"] and all(block["eligible_to_attempt"] for block in result["blocks"])
        elif args.command == "capture-s3-evidence":
            result = capture_s3_evidence(ROOT, args.project, REFERENCE_ID)
            eligible = True
        else:
            result = assess_s3_evidence(ROOT, read_json(args.manifest))
            eligible = result["gates"]["whole_board_verified"]
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            target = args.output.resolve()
            if target.exists():
                raise ValueError("Report exists; choose a new filename to preserve previous evidence")
            if not target.is_relative_to(ROOT / ".local"):
                raise ValueError("Local evidence/report output must stay under project_claw2/.local")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("x", encoding="utf-8") as handle:
                handle.write(text + "\n")
        print(text)
        # 2 means prerequisites/whole-board verification incomplete, not a crash.
        raise SystemExit(0 if eligible else 2)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, str(exc)[:700] + "\n")


if __name__ == "__main__":
    main()
