"""Read-only model coverage and reference preflight; never grants hardware approval."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

from jsonschema import Draft202012Validator

DOMAINS = {"firmware", "analog", "physical"}
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}\Z")


def checked_id(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid component/reference identifier")
    return value


def read_json(path):
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Validation metadata exceeds size limit")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ValidationRegistry:
    def __init__(self, root, workspace_roots=None):
        self.root = Path(root).resolve()
        self.roots = {key: Path(value).resolve() for key, value in
                      (workspace_roots or {"claw2": self.root, "claw3": self.root.parent / "project_claw3"}).items()}
        entries = read_json(self.root / "configs/hardware_catalog.json")["items"]
        self.catalog = {entry["id"]: entry for entry in entries}
        source = self.root / "component_database/validation/capabilities.json"
        data = read_json(source) if source.is_file() else {"schema_version": 1, "components": {}}
        self._validate(data, "validation_capabilities.schema.json")
        self.components = data["components"]
        self.registry_sha256 = sha256(source) if source.is_file() else hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        self.catalog_sha256 = sha256(self.root / "configs/hardware_catalog.json")

    def _validate(self, data, schema_name):
        schema = read_json(self.root / "component_database/schemas" / schema_name)
        Draft202012Validator.check_schema(schema)
        errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda error: str(error.path))
        if errors:
            raise ValueError("Validation schema: " + errors[0].message[:500])

    def asset_path(self, asset):
        """Resolve a declared asset only within an explicit workspace; no links/ADS."""
        workspace, relative = asset.get("workspace"), asset.get("path")
        if workspace not in self.roots or not isinstance(relative, str) or not relative:
            raise ValueError("Unknown workspace or missing relative asset path")
        parts = PurePosixPath(relative)
        if (parts.is_absolute() or ".." in parts.parts or "\\" in relative or ":" in relative
                or "\0" in relative or parts.as_posix() != relative or relative == "."):
            raise ValueError("Unsafe relative asset path")
        base = self.roots[workspace]
        path = base.joinpath(*parts.parts)
        resolved = path.resolve()
        if resolved != path or not resolved.is_relative_to(base):
            raise ValueError("Linked or escaping asset path")
        return path

    def check_asset(self, asset):
        label = str(asset.get("workspace", "?")) + ":" + str(asset.get("path", "?"))
        try:
            path = self.asset_path(asset)
            if not path.is_file():
                return False, ["Asset missing: " + label]
            if path.stat().st_size > 32 * 1024 * 1024:
                return False, ["Asset exceeds size limit: " + label]
            expected = asset.get("sha256")
            if not isinstance(expected, str) or not re.fullmatch("[a-f0-9]{64}", expected) or sha256(path) != expected:
                return False, ["Asset hash changed: " + label]
            return True, []
        except (OSError, ValueError):
            return False, ["Unsafe or unavailable asset in workspace " + str(asset.get("workspace", "?"))]

    def selection(self, part_ids, domain="firmware"):
        if domain not in DOMAINS:
            raise ValueError("Domain must be firmware, analog or physical")
        if not isinstance(part_ids, list) or not 1 <= len(part_ids) <= 128:
            raise ValueError("Select 1 to 128 component identifiers")
        selected = list(dict.fromkeys(checked_id(value) for value in part_ids))
        result = []
        for part_id in selected:
            entry, base = self.components.get(part_id, {}), self.catalog.get(part_id, {})
            descriptor = entry.get("models", {}).get(domain)
            if descriptor is None and domain == "firmware" and base.get("simulator") == "builtin" and base.get("pins"):
                descriptor = {"kind": "builtin", "engine": "wokwi", "fidelity": "catalog_builtin",
                              "conditions": ["目录内置类型记录；运行环境、许可证和实际行为仍需独立验证"]}
            descriptor = descriptor or {"kind": "unknown", "engine": "", "fidelity": "unknown", "conditions": []}
            kind = descriptor["kind"]
            issues, present = [], None
            eligible = kind == "builtin"
            if "asset" in descriptor:
                present, issues = self.check_asset(descriptor["asset"])
            if kind == "file":
                eligible = present is True
            elif kind == "proxy":
                proxy = self.catalog.get(descriptor.get("proxy_id"), {})
                eligible = domain == "firmware" and proxy.get("simulator") == "builtin" and bool(proxy.get("pins"))
                if not eligible:
                    issues.append("Firmware proxy is unavailable or used outside firmware domain")
            elif kind not in {"builtin", "file"}:
                issues.append("No applicable model registered for " + domain)
            if present is False:
                eligible = False
            allowed_engines = {"firmware": {"wokwi"}, "analog": {"ngspice"}, "physical": {"tscircuit", "kicad"}}
            if eligible and descriptor["engine"] not in allowed_engines[domain]:
                eligible = False
                issues.append("No registered adapter for the declared model engine/domain")
            if kind == "file" and domain == "analog" and not descriptor.get("pin_mapping"):
                eligible = False
                issues.append("Analog file models require explicit SPICE pin mapping before integration")
            result.append({"id": part_id, "name": entry.get("name", base.get("name", part_id)),
                           "kind": kind, "engine": descriptor["engine"], "fidelity": descriptor["fidelity"],
                           "asset_present": present, "eligible_to_attempt": bool(eligible),
                           "execution_verified": False, "behavior_verified": False,
                           "issues": issues, "conditions": descriptor["conditions"]})
        eligible = all(item["eligible_to_attempt"] for item in result)
        return {"schema_version": 1, "registry_sha256": self.registry_sha256, "catalog_sha256": self.catalog_sha256,
                "domain": domain, "components": result, "eligible_to_attempt": eligible,
                "coverage_status": "complete" if eligible else "incomplete", "behavior_verified": False,
                "issues": [item["id"] + ": " + issue for item in result for issue in item["issues"]],
                "conditions": list(dict.fromkeys(condition for item in result for condition in item["conditions"]))}

    def reference(self, reference_id):
        checked_id(reference_id)
        path = self.root / "component_database/reference_circuits" / (reference_id + ".json")
        data = read_json(path)
        self._validate(data, "reference_circuit.schema.json")
        if data["id"] != reference_id:
            raise ValueError("Reference identifier does not match its filename")
        refs = {entry["ref"]: entry["component_id"] for entry in data["components"]}
        if len(refs) != len(data["components"]):
            raise ValueError("Duplicate reference component labels")
        if any(part not in self.components and part not in self.catalog for part in refs.values()):
            raise ValueError("Reference contains an unregistered component")
        if len({block["id"] for block in data["blocks"]}) != len(data["blocks"]):
            raise ValueError("Duplicate verification block identifiers")
        issues, bindings_valid = [], True
        for source in data["source_inputs"]:
            good, problems = self.check_asset(source)
            bindings_valid = bindings_valid and good
            issues.extend(problems)
        blocks = []
        for block in data["blocks"]:
            if not block["refs"] or any(ref not in refs for ref in block["refs"]):
                raise ValueError("Verification block contains empty or unknown component references")
            selection = self.selection([refs[ref] for ref in block["refs"]], block["domain"])
            if not bindings_valid or data["status"] == "retired":
                selection["eligible_to_attempt"] = False
                selection["coverage_status"] = "incomplete"
                selection["issues"].append("Reference inputs changed/unavailable or reference retired")
            blocks.append({**selection, "id": block["id"], "refs": block["refs"],
                           "conditions": list(dict.fromkeys(block["conditions"] + selection["conditions"]))})
        return {"reference_id": reference_id, "reference_revision": data["revision"], "status": data["status"],
                "registry_sha256": self.registry_sha256, "catalog_sha256": self.catalog_sha256,
                "candidate_only": True, "input_fingerprint": sha256(path), "source_bindings_valid": bindings_valid,
                "blocks": blocks, "whole_board_verified": False, "physical_verified": False,
                "required_stages": data["required_stages"], "constraints": data["constraints"],
                "conditions": data["conditions"], "issues": issues}


def _root(root):
    if root is not None:
        return root
    from scripts.environment import ROOT
    return ROOT


def selection_preflight(part_ids, domain="firmware", root=None):
    return ValidationRegistry(_root(root)).selection(part_ids, domain)


def reference_preflight(reference_id, root=None):
    return ValidationRegistry(_root(root)).reference(reference_id)
