"""Import the existing S3 experiment's evidence without running or approving it."""
from pathlib import Path
from .validation import ValidationRegistry, read_json, sha256, checked_id

REFERENCE_ID = "s3-module-button-led-v1"


def _pointer_path(registry, pointer, filename):
    root = registry.roots["claw3"]
    folder = read_json(root / pointer)["run_dir"].replace("\\", "/")
    return folder + "/" + filename


def capture_s3_evidence(root, project="button_led", reference_id=REFERENCE_ID):
    """Return a new hash-bound manifest. The caller may save it only as a new file."""
    checked_id(project)
    if reference_id != REFERENCE_ID or project != "button_led":
        raise ValueError("Only the existing button_led S3 case has an evidence importer")
    registry = ValidationRegistry(root)
    reference = registry.reference(reference_id)
    if not reference["source_bindings_valid"]:
        raise ValueError("Reference inputs changed; review and revise the candidate before importing evidence")
    sources = {
        "pcb": ("claw3", _pointer_path(registry, ".local/latest-module-run.json", "summary.json")),
        "analog": ("claw3", _pointer_path(registry, ".local/latest-validation-run.json", "validation-summary.json")),
        "analog_bindings": ("claw3", _pointer_path(registry, ".local/latest-validation-run.json", "baseline-sha256.json")),
        "analog_chain": ("claw3", _pointer_path(registry, ".local/latest-validation-run.json", "artifact-sha256.json")),
        "copper": ("claw3", _pointer_path(registry, ".local/latest-pcb-fix.json", "review/gerber-copper-review.json")),
        "copper_bindings": ("claw3", _pointer_path(registry, ".local/latest-pcb-fix.json", "review/input-sha256.json")),
        "firmware_baseline": ("claw3", ".local/existing-workflow-2026-11-17.json"),
        "firmware_build": ("claw2", ".local/runs/e3c07662d6c24dbb8bc668b313c2ef15/report.json"),
        "preview_request": ("claw2", ".local/previews/27720eb58b36499785679de717eca4e3/request.json"),
        "project_state": ("claw2", ".local/designs/button_led/state.json"),
    }
    artifacts = {}
    for key, (workspace, relative) in sources.items():
        spec = {"workspace": workspace, "path": relative}
        path = registry.asset_path(spec)
        artifacts[key] = {**spec, "sha256": sha256(path) if path.is_file() else "0" * 64}
    return {"schema_version": 1, "reference_id": reference_id,
            "reference_fingerprint": reference["input_fingerprint"], "project": project,
            "registry_sha256": reference["registry_sha256"], "catalog_sha256": reference["catalog_sha256"],
            "artifacts": artifacts,
            "scope": "Existing devkit firmware baseline plus separate module-board PCB/local analog evidence; no new approvals"}


def compose_layers(reference, *, pcb_ok=False, analog_ok=False, firmware_ok=False, behavior_ok=False,
                   evidence_current=True):
    """Scope is assigned by importers, never taken from a claimed global pass flag."""
    def layer(passed, scope, conditions):
        return {"state": ("passed" if evidence_current else "stale") if passed else "not_verified",
                "scope": scope, "conditions": conditions}
    layers = {
        "firmware_build": layer(firmware_ok, "existing_devkit_firmware", ["历史源码/固件哈希与当前确认方案一致；未重新编译"]),
        "firmware_behavior": layer(behavior_ok, "existing_devkit_user_observation", ["历史用户观察；不等于新模组主板供电/启动验收"]),
        "local_analog": layer(analog_ok, "ideal_supply_reset_rc_and_generic_led", ["仅RC和LED；理想电源/GPIO，无MCU或稳压器行为"]),
        "pcb_checks": layer(pcb_ok, "tscircuit_and_independent_gerber_checks", ["当前选定规则/铜层检查；不等于KiCad原生DRC或工厂DFM"]),
    }
    for name in ["reference_review", "native_drc", "factory_dfm", "physical_board"]:
        layers[name] = {"state": "not_executed", "scope": name, "conditions": ["没有导入本阶段的实际验收证据"]}
    layers["whole_board_analog"] = {"state": "not_modelled", "scope": "complete_module_board",
                                      "conditions": ["AP63203与MCU没有完整模拟模型；退出码0不作为整板通过"]}
    physical = [block for block in reference["blocks"] if block["domain"] == "physical"]
    return {"layers": layers, "gates": {
        "candidate_layout_allowed": bool(physical) and reference["source_bindings_valid"] and all(b["eligible_to_attempt"] for b in physical),
        "eligible_local_analog_blocks": [b["id"] for b in reference["blocks"] if b["domain"] == "analog" and b["eligible_to_attempt"]],
        "blocked_analog_blocks": [b["id"] for b in reference["blocks"] if b["domain"] == "analog" and not b["eligible_to_attempt"]],
        "design_route": "reference_review_and_physical_measurement_for_unmodelled_blocks",
        "whole_board_verified": False, "physical_verified": False, "reference_qualification": "candidate",
        "missing_required_stages": [stage for stage in reference["required_stages"] if layers[stage]["state"] != "passed"],
    }}


def assess_s3_evidence(root, manifest):
    registry = ValidationRegistry(root)
    registry._validate(manifest, "validation_case.schema.json")
    if manifest.get("schema_version") != 1 or manifest.get("reference_id") != REFERENCE_ID or manifest.get("project") != "button_led":
        raise ValueError("Unsupported evidence manifest")
    reference = registry.reference(manifest["reference_id"])
    current = (reference["source_bindings_valid"] and manifest.get("reference_fingerprint") == reference["input_fingerprint"]
               and manifest.get("registry_sha256") == reference["registry_sha256"]
               and manifest.get("catalog_sha256") == reference["catalog_sha256"])
    sources, issues = {}, []
    for key, spec in manifest.get("artifacts", {}).items():
        good, problems = registry.check_asset(spec)
        issues.extend(problems)
        if good:
            try:
                sources[key] = read_json(registry.asset_path(spec))
            except (OSError, ValueError):
                issues.append("Invalid evidence JSON: " + key)
    if not current:
        issues.append("Evidence subject/reference fingerprint is stale")
    definition = read_json(registry.root / "component_database/reference_circuits" / (REFERENCE_ID + ".json"))
    expected = {source["path"]: source["sha256"] for source in definition["source_inputs"] if source["workspace"] == "claw3"}
    pcb = sources.get("pcb", {})
    copper = sources.get("copper", {})
    copper_bindings = {key.replace("\\", "/"): value for key, value in sources.get("copper_bindings", {}).items()}
    pcb_output = str(Path(manifest["artifacts"]["pcb"]["path"]).parent).replace("\\", "/") + "/outputs/"
    copper_bound = all(registry.check_asset({"workspace": "claw3", "path": pcb_output + filename,
                                            "sha256": copper_bindings.get(pcb_output + filename)})[0]
                       for filename in ["circuit.json", "module-gerbers.zip", "module-kicad.zip"])
    pcb_ok = (pcb.get("passed") is True and pcb.get("inputs_unchanged") is True
              and copper_bound
              and bool(pcb.get("checks")) and all(code == 0 for code in pcb["checks"].values())
              and all(pcb.get("input_sha256", {}).get(path.replace("/", "\\"), pcb.get("input_sha256", {}).get(path)) == digest for path, digest in expected.items())
              and copper.get("connectivity_passed") is True
              and copper.get("silkscreen_over_soldermask_openings_area_mm2") == 0
              and copper.get("silkscreen_outside_board_area_mm2") == 0)
    analog = sources.get("analog", {})
    bindings = sources.get("analog_bindings", {})
    analog_folder = str(Path(manifest["artifacts"]["analog"]["path"]).parent).replace("\\", "/")
    chain = sources.get("analog_chain", {})
    analog_chain_valid = bool(chain) and all(registry.check_asset({"workspace": "claw3", "path": analog_folder + "/" + path.replace("\\", "/"), "sha256": digest})[0] for path, digest in chain.items())
    analog_ok = (analog.get("experiment_checks_passed") is True
                 and analog_chain_valid
                 and analog.get("testbench_parameters_match_candidate") is True
                 and all(bindings.get(path.replace("/", "\\"), bindings.get(path)) == digest for path, digest in expected.items())
                 and analog.get("rc", {}).get("reset-rc", {}).get("model_math_passed") is True
                 and analog.get("led", {}).get("branch_check_passed") is True)
    firmware_ok = behavior_ok = False
    history = sources.get("firmware_baseline", {})
    request = sources.get("preview_request", {})
    try:
        from .design import DesignStore
        from scripts.environment import ROOT
        if registry.root != ROOT.resolve():
            raise ValueError("Current-project evidence importer requires the configured project root")
        store = DesignStore("button_led")
        state = store.assert_contract()
        plan = store.plan_hash(state)
        baseline_plan = history.get("source_plan_hash")
        current_project_state = registry.check_asset(manifest["artifacts"]["project_state"])[0]
        def files_match(hashes):
            return bool(hashes) and all(registry.check_asset({"workspace": "claw2", "path": "workspace/button_led/" + path.replace("\\", "/"), "sha256": digest})[0] for path, digest in hashes.items())
        linked = current_project_state and plan == baseline_plan == request.get("design", {}).get("plan_hash")
        build = sources.get("firmware_build", {})
        firmware_ok = (linked and build.get("status") == "completed" and build.get("build", {}).get("exit_code") == 0
                       and files_match(history.get("firmware", {}).get("artifact_sha256", {}))
                       and files_match(request.get("hashes", {})))
        observation = history.get("official_wokwi", {}).get("observation", {})
        behavior_ok = firmware_ok and observation.get("evidence_type") == "user_observation_in_current_chat" and bool(observation.get("checks")) and all(v is True for v in observation["checks"].values())
    except (KeyError, OSError, ValueError):
        issues.append("Existing project firmware contract/evidence unavailable or stale")
    report = compose_layers(reference, pcb_ok=pcb_ok, analog_ok=analog_ok, firmware_ok=bool(firmware_ok),
                            behavior_ok=bool(behavior_ok), evidence_current=current)
    return {"reference": reference, **report, "evidence_subject_current": current,
            "evidence_artifacts": manifest.get("artifacts", {}), "binding_issues": issues,
            "approval_state_modified": False, "new_simulation_or_hardware_test_executed": False}
