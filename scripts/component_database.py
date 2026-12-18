"""Offline, versioned component metadata registry; never approves or runs hardware."""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE = ROOT / "component_database"
CHECKS = ("pin_definition", "electrical", "model", "build", "simulation", "physical")
IDENTIFIER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}\Z")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    path = Path(path)
    data = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text("utf-8") == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(data, encoding="utf-8")
    temporary.replace(path)


def checked_id(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid component identifier")
    return value


def contained(base, relative):
    if not isinstance(relative, str) or "\\" in relative or ":" in relative:
        raise ValueError("Asset path must be a relative POSIX path")
    target = (base / relative).resolve()
    if not target.is_relative_to(base.resolve()):
        raise ValueError("Asset path escapes the component directory")
    return target


def records(database):
    return [(p, read_json(p)) for p in sorted((database / "parts").glob("*/meta.json"))]


def make_record(item, snapshot_hash, checked_on, imported_on, snapshot_path="configs/hardware_catalog.json"):
    part_id = checked_id(item["id"])
    pins = item.get("pins", [])
    references = [item["docs"]]
    if item.get("pin_source") and item["pin_source"] not in references:
        references.append(item["pin_source"])
    source_ids = ["wokwi-docs"]
    if any("wokwi-boards/" in url for url in references):
        source_ids.append("wokwi-boards")
    verification = {name: {"state": "not_checked", "evidence": []} for name in CHECKS}
    verification["pin_definition"] = {"state": "recorded" if pins else "missing", "evidence": references}
    verification["model"] = {"state": "recorded", "evidence": [item["docs"]]}
    return {
        "schema_version": 1, "id": part_id, "name": item["name"], "kind": item["kind"],
        "category": item["category"], "aliases": [],
        "identity": {"form_factor": "development_board" if item["kind"] == "board" else "unspecified",
                     "manufacturer": None, "mpn": None, "notes": "目录模型类型；未等同于具体裸芯片或模块料号。"},
        "status": "catalogued", "source_ids": source_ids, "references": references,
        "provenance": {"origin": "existing_catalog_snapshot", "snapshot_path": snapshot_path,
                       "snapshot_sha256": snapshot_hash, "snapshot_checked_on": checked_on,
                       "imported_on": imported_on, "upstream_revision": None,
                       "note": "原快照没有固定上游提交；sources.json的当前版本不能追认成这些字段的来源版本。"},
        "license": {"spdx": None, "status": "needs_review",
                    "note": "仅导入项目现有公开元数据；未复制上游模型二进制，未推定资产许可证。"},
        "electrical": {"supply_voltage": None, "logic_voltage": None, "interfaces": [],
                       "notes": "未提取或复核电压、上拉、驱动能力及协议约束。"},
        "definition": item,
        "assets": {"kind": "wokwi_builtin", "wokwi_type": part_id, "files": []},
        "verification": verification, "notes": [],
    }


def import_catalog(database, source, imported_on=None):
    """Create new entries. Changed upstream records become proposals, never overwrite."""
    source = Path(source)
    try:
        snapshot_path = source.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        snapshot_path = source.name
    raw_snapshot = source.read_bytes()
    snapshot = json.loads(raw_snapshot.decode("utf-8-sig"))
    snapshot_hash = hashlib.sha256(raw_snapshot).hexdigest()
    items = snapshot["items"]
    seen = set()
    prepared = []
    for item in items:
        part_id = checked_id(item["id"])
        if part_id in seen:
            raise ValueError("Duplicate catalog identifier: " + part_id)
        seen.add(part_id)
        prepared.append(make_record(item, snapshot_hash, snapshot["checked_on"],
                                    imported_on or date.today().isoformat(), snapshot_path))
    archive = database / "snapshots" / (snapshot_hash + ".json")
    if archive.exists() and archive.read_bytes() != raw_snapshot:
        raise ValueError("Archived source snapshot hash mismatch")
    if not archive.exists():
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_bytes(raw_snapshot)
    result = {"created": 0, "preserved": 0, "incoming": 0}
    for record in prepared:
        path = database / "parts" / record["id"] / "meta.json"
        if path.exists():
            previous = read_json(path)
            if previous["definition"] != record["definition"]:
                write_json(database / "incoming" / snapshot_hash / (record["id"] + ".json"), record)
                result["incoming"] += 1
            else:
                result["preserved"] += 1
        else:
            write_json(path, record)
            result["created"] += 1
    return result


def index_value(database):
    listing = []
    for path, record in records(database):
        listing.append({"id": record["id"], "name": record["name"], "kind": record["kind"],
                        "category": record["category"], "aliases": record["aliases"], "status": record["status"],
                        "model_kind": record["assets"]["kind"], "source_ids": record["source_ids"],
                        "path": path.relative_to(database).as_posix(), "sha256": digest(path)})
    return {"schema_version": 1, "count": len(listing), "sources_sha256": digest(database / "sources.json"),
            "candidates_sha256": digest(database / "candidates.json"), "parts": listing}


def build_index(database):
    value = index_value(database)
    write_json(database / "index.json", value)
    return {"count": value["count"]}


def validate(database, check_index=True):
    errors = []

    def schema_check(value, schema_name, label):
        schema = read_json(database / "schemas" / schema_name)
        for error in Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(value):
            location = ".".join(str(k) for k in error.absolute_path)
            errors.append(f"{label}:{location}: {error.message}")

    sources = read_json(database / "sources.json")
    candidates = read_json(database / "candidates.json")
    schema_check(sources, "sources.schema.json", "sources")
    schema_check(candidates, "candidates.schema.json", "candidates")
    source_ids = [s["id"] for s in sources["sources"]]
    if len(set(source_ids)) != len(source_ids):
        errors.append("Duplicate source identifier")
    part_ids = set()
    snapshots = {}
    for path, record in records(database):
        label = path.relative_to(database).as_posix()
        schema_check(record, "part.schema.json", label)
        if record["id"] != path.parent.name or record["id"] in part_ids:
            errors.append(label + ": identifier collision or directory mismatch")
        part_ids.add(record["id"])
        if not set(record["source_ids"]) <= set(source_ids):
            errors.append(label + ": unknown source identifier")
        snapshot_hash = record["provenance"]["snapshot_sha256"]
        if not re.fullmatch(r"[a-f0-9]{64}", snapshot_hash):
            raise ValueError(label + ": invalid snapshot hash")
        if snapshot_hash not in snapshots:
            archive = database / "snapshots" / (snapshot_hash + ".json")
            if not archive.is_file() or digest(archive) != snapshot_hash:
                raise ValueError(label + ": source snapshot missing or changed")
            snapshots[snapshot_hash] = {i["id"]: i for i in read_json(archive)["items"]}
        if snapshots[snapshot_hash].get(record["id"]) != record["definition"]:
            errors.append(label + ": definition differs from its archived source snapshot")
        pins = record["definition"].get("pins", [])
        if any(not isinstance(pin, str) or not pin for pin in pins) or len(set(pins)) != len(pins):
            errors.append(label + ": invalid or duplicate pins")
        mapping = record["definition"].get("pin_map", {})
        if not set(mapping) <= set(pins):
            errors.append(label + ": pin_map references unknown pins")
        if record["definition"].get("id") != record["id"]:
            errors.append(label + ": definition identifier mismatch")
        if record["verification"]["pin_definition"]["state"] == "recorded" and not pins:
            errors.append(label + ": recorded pin definition is empty")
        for name, check in record["verification"].items():
            if check["state"] == "passed" and not check["evidence"]:
                errors.append(label + ": passed " + name + " requires evidence")
        for asset in record["assets"]["files"]:
            target = contained(path.parent, asset["path"])
            if not target.is_file() or digest(target) != asset["sha256"]:
                errors.append(label + ": missing or changed asset " + asset["path"])
        roles = {asset["role"] for asset in record["assets"]["files"]}
        if record["assets"]["kind"] == "custom_wasm" and not {"definition", "wasm"} <= roles:
            errors.append(label + ": custom_wasm requires definition and wasm assets")
        if record["assets"]["kind"] == "json_only" and "wasm" in roles:
            errors.append(label + ": json_only cannot claim a wasm asset")
    candidate_ids = set()
    for item in candidates["candidates"]:
        if item["id"] in candidate_ids or item["id"] in part_ids:
            errors.append("Duplicate or promoted candidate: " + item["id"])
        candidate_ids.add(item["id"])
        if item["source_id"] not in source_ids:
            errors.append("Unknown candidate source: " + item["source_id"])
    if check_index and read_json(database / "index.json") != index_value(database):
        errors.append("Index is stale; run build-index")
    if errors:
        raise ValueError("\n".join(errors))
    return {"parts": len(part_ids), "sources": len(source_ids), "candidates": len(candidate_ids),
            "index_checked": check_index, "checks": "metadata/schema/references/hashes only; no model execution"}


def search(database, query, include_candidates=False):
    needle = query.casefold()
    hits = []
    for _, record in records(database):
        text = " ".join([record["id"], record["name"], record["category"], *record["aliases"]]).casefold()
        if needle in text:
            hits.append({"id": record["id"], "name": record["name"], "status": record["status"],
                         "model_kind": record["assets"]["kind"], "verification": record["verification"]})
    if include_candidates:
        for item in read_json(database / "candidates.json")["candidates"]:
            if needle in json.dumps(item, ensure_ascii=False).casefold():
                hits.append({**item, "status": "candidate", "runtime_available": False})
    return hits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import-catalog")
    importer.add_argument("--source", type=Path, default=ROOT / "configs/hardware_catalog.json")
    commands.add_parser("build-index")
    commands.add_parser("validate")
    finder = commands.add_parser("search")
    finder.add_argument("query")
    finder.add_argument("--include-candidates", action="store_true")
    detail = commands.add_parser("show")
    detail.add_argument("id")
    args = parser.parse_args()
    database = args.database.resolve()
    try:
        if args.command == "import-catalog":
            result = import_catalog(database, args.source)
            validate(database, check_index=False)
            build_index(database)
        elif args.command == "build-index":
            validate(database, check_index=False)
            result = build_index(database)
        elif args.command == "validate":
            result = validate(database)
        elif args.command == "search":
            result = search(database, args.query, args.include_candidates)
        else:
            result = read_json(database / "parts" / checked_id(args.id) / "meta.json")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
