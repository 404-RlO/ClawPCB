"""Project-bound validation overview and product-board candidates. No EDA execution."""
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import uuid

from scripts.environment import ROOT
from .design import DesignStore, digest
from .validation import ValidationRegistry, read_json, sha256
from .validation_evidence import capture_s3_evidence, assess_s3_evidence, REFERENCE_ID

STAGES = ("firmware_build", "firmware_behavior", "reference_review", "local_analog",
          "pcb_checks", "native_drc", "factory_dfm", "physical_board", "whole_board_analog")
NUMBERS = {"input_voltage_V": (0, 60), "output_voltage_V": (0, 60),
           "target_current_A": (0, 100), "board_width_mm": (0, 1000), "board_height_mm": (0, 1000)}


class Followup:
    def __init__(self, project, *, root=None, design=None):
        self.root = Path(root or ROOT).resolve()
        self.design = design or DesignStore(project)  # validates project name/path
        if self.design.project != project or self.design.project_dir.name != project:
            raise ValueError("工程标识不匹配")
        self.project = project
        self.directory = self.root / ".local/followup" / project
        self._path("product.json")

    def _path(self, name):
        path = self.directory / name
        if path.resolve() != path or not path.is_relative_to(self.root):
            raise ValueError("后续设计目录不允许链接或越界")
        return path

    def _read(self, name):
        path = self._path(name)
        return read_json(path) if path.is_file() else None

    def _write(self, name, value):
        path = self._path(name)
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self._path(uuid.uuid4().hex + ".tmp")
        try:
            with temporary.open("x", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def _ready(self):
        try:
            self.design.require_ready()
            return True
        except (ValueError, OSError, KeyError):
            return False

    def _registry(self):
        return ValidationRegistry(self.root)

    def product(self):
        value = self._read("product.json")
        if value is None:
            return {"revision": 0, "state": "not_created", "spec": None, "issues": []}
        if value.get("project") != self.project:
            raise ValueError("产品方案不属于当前工程")
        issues = []
        state = self.design.load()
        if not self._ready() or value["source_plan_hash"] != self.design.plan_hash(state):
            issues.append("硬件/接线方案已变化或尚未确认；请复核后重新保存产品方案")
        try:
            registry = self._registry()
            if value["catalog_sha256"] != registry.catalog_sha256 or value["registry_sha256"] != registry.registry_sha256:
                issues.append("器件目录或验证能力版本已变化")
            ref_id = value["spec"]["reference_id"]
            if ref_id:
                reference = registry.reference(ref_id)
                if (reference["input_fingerprint"] != value["reference_fingerprint"]
                        or not reference["source_bindings_valid"] or reference["status"] == "retired"):
                    issues.append("参考电路版本或输入资产已失效/缺失")
        except (OSError, ValueError, KeyError):
            issues.append("验证能力或参考资料不可用")
        return {**value, "state": "stale" if issues else "candidate", "issues": issues,
                "product_fingerprint": digest(value)}

    @staticmethod
    def validate_spec(spec):
        expected = {"mode", "reference_id", "interfaces", "notes", *NUMBERS}
        if not isinstance(spec, dict) or set(spec) != expected:
            raise ValueError("产品方案字段不完整或含未知字段")
        if spec["mode"] not in {"carrier", "module"}:
            raise ValueError("请选择开发板扩展板或模组主板")
        for name, (low, high) in NUMBERS.items():
            value = spec[name]
            if type(value) not in {int, float} or not math.isfinite(value) or not low < value <= high:
                raise ValueError("供电、负载和尺寸必须填写有效正数：" + name)
        for name, limit in [("interfaces", 2000), ("notes", 4000), ("reference_id", 96)]:
            if not isinstance(spec[name], str) or len(spec[name]) > limit:
                raise ValueError("文本字段类型或长度不正确：" + name)
        if not spec["interfaces"].strip():
            raise ValueError("请描述接口及需要保留的引脚")
        if spec["reference_id"] and spec["mode"] != "module":
            raise ValueError("当前参考电路用于模组主板，请核对产品形式")
        return spec

    def save_product(self, spec, *, revision, design_revision):
        self.validate_spec(spec)
        state = self.design.require_ready()
        self.design.check_revision(state, design_revision)
        previous = self._read("product.json")
        current_revision = previous["revision"] if previous else 0
        if type(revision) is not int or revision != current_revision:
            raise ValueError("产品方案已变化，请刷新后再保存")
        registry = self._registry()
        reference = registry.reference(spec["reference_id"]) if spec["reference_id"] else None
        if reference and reference["status"] == "retired":
            raise ValueError("参考电路已退役")
        if reference and spec["reference_id"] == REFERENCE_ID and state["hardware"]["board"] != "board-esp32-s3-devkitc-1":
            raise ValueError("当前S3参考电路不适用于所选开发板")
        # The candidate does not change wiring or assert that a reference fits it.
        value = {"schema_version": 1, "project": self.project, "revision": current_revision + 1,
                 "saved_at": datetime.now(timezone.utc).isoformat(), "spec": spec,
                 "source_plan_hash": self.design.plan_hash(state), "source_design_revision": state["revision"],
                 "catalog_sha256": registry.catalog_sha256, "registry_sha256": registry.registry_sha256,
                 "reference_fingerprint": reference["input_fingerprint"] if reference else None,
                 "reference_usage": "requires_pin_electrical_and_layout_review" if reference else "manual_design_required"}
        history = self._path("product-%06d.json" % value["revision"])
        self.directory.mkdir(parents=True, exist_ok=True)
        with history.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        self._write("product.json", value)
        return self.product()

    def _evidence(self, state, product):
        """Only importer-backed evidence can supply passed states; snapshots are not approvals."""
        layers = {key: {"state": "not_executed", "scope": "current_project", "conditions": ["尚无本阶段的绑定证据"]} for key in STAGES}
        issues = []
        evidence = self._read("evidence.json")
        source = None
        if evidence:
            if evidence.get("project") != self.project:
                raise ValueError("证据不属于当前工程")
            if evidence.get("adapter") != "existing_s3_v1":
                issues.append("证据适配器未知")
            elif self.project != "button_led":
                issues.append("S3历史证据不适用于当前工程")
            else:
                source = assess_s3_evidence(self.root, evidence["manifest"])
                layers = source["layers"]
                issues.extend(source["binding_issues"])
                if evidence["source_plan_hash"] != self.design.plan_hash(state) or not self._ready():
                    for layer in layers.values():
                        if layer["state"] == "passed":
                            layer["state"] = "stale"
                    issues.append("证据与当前已确认方案不一致")
        # Reuse the existing read-only cache verifier for every project. A
        # completed task or an exit code alone cannot establish current input binding.
        cache = self.root / ".local/build-cache" / self.project / "success.json"
        if cache.is_file() and cache.resolve() == cache and self._ready():
            try:
                from .firmware import Firmware
                from .projects import ProjectFiles
                from . import firmware as firmware_module
                if firmware_module.ROOT.resolve() != self.root:
                    raise ValueError("构建缓存工作区不匹配")
                self.design.assert_contract()
                verifier = Firmware(ProjectFiles(self.design.project_dir, self.directory), lambda *a, **kw: None)
                verifier.restore_build()
                layers["firmware_build"] = {"state": "passed", "scope": "current_project_cached_build",
                    "conditions": ["当前源码、构建配置、工具链及固件产物与成功缓存匹配；未重新编译"],
                    "evidence_path": cache.relative_to(self.root).as_posix(), "evidence_sha256": sha256(cache)}
            except (OSError, ValueError, KeyError, TypeError):
                if layers["firmware_build"]["state"] != "passed":
                    layers["firmware_build"] = {"state": "stale", "scope": "current_project_cached_build",
                                                "conditions": ["成功缓存与当前源码、工具链或产物不匹配，请重新编译"]}
        # Historical module-board evidence remains a separate reference, until a
        # product candidate with the exact case constraints has been saved.
        product_match = self._matches_s3_product(product, source)
        for key in ("reference_review", "local_analog", "pcb_checks", "native_drc", "factory_dfm", "physical_board", "whole_board_analog"):
            if source and not product_match:
                layers[key] = {"state": "not_executed", "scope": "current_product_candidate",
                               "conditions": ["已有S3主板案例尚未绑定到当前产品方案；不沿用其通过状态"]}
        return layers, issues, evidence, product_match

    def _matches_s3_product(self, product, source):
        if not source or product["state"] != "candidate":
            return False
        spec = product["spec"]
        constraints = source["reference"]["constraints"]
        return (self.project == "button_led" and spec["mode"] == "module" and spec["reference_id"] == REFERENCE_ID
                and spec["interfaces"].strip() == "GPIO4 按钮；GPIO5 LED；3.3V UART 烧录"
                and not spec["notes"].strip() and all(spec[key] == constraints[key] for key in NUMBERS))

    def overview(self):
        state = self.design.load()
        product = self.product()
        capabilities, references, issues = {}, [], []
        try:
            registry = self._registry()
            if state.get("hardware"):
                ids = [state["hardware"]["board"]] + [p["type"] for p in state["hardware"]["parts"]]
                capabilities = {domain: registry.selection(ids, domain) for domain in ("firmware", "analog", "physical")}
            for path in sorted((self.root / "component_database/reference_circuits").glob("*.json")):
                ref = registry.reference(path.stem)
                references.append({"id": ref["reference_id"], "status": ref["status"],
                                   "source_bindings_valid": ref["source_bindings_valid"], "constraints": ref["constraints"]})
        except (OSError, ValueError, KeyError):
            issues.append("能力表或参考电路不可用；状态保持未验证")
        layers, evidence_issues, evidence, matched = self._evidence(state, product)
        from .pcb import PCBService
        pcb = PCBService(self.project, root=self.root, design=self.design, followup=self).view(product)
        if pcb['latest']:
            latest = pcb['latest']
            layers['pcb_checks'] = {'state': 'passed' if latest['effective_status'] == 'completed' and latest['checks_passed'] else
                                   'stale' if latest['effective_status'] == 'stale' else 'not_verified',
                'scope': 'current_project_pcb_adapter_run', 'conditions': ['本工程批次 ' + latest['run_id'] + '；所选官方/物理/Gerber检查，不等于原生DRC、DFM或实物验收']}
        return {"project": self.project, "source_plan_hash": self.design.plan_hash(state),
                "design_revision": state["revision"], "product": product, "can_save_product": self._ready(),
                "capabilities": capabilities, "references": references, "layers": layers,
                "issues": issues + evidence_issues, "evidence_revision": evidence["revision"] if evidence else 0,
                "evidence_adapter": evidence["adapter"] if evidence else None,
                "can_import_existing_s3": self.project == "button_led" and self._ready(),
                "product_matches_existing_case": matched, "whole_board_verified": False,
                "pcb_generation_available": pcb['available'], "pcb": pcb, "physical_verified": False}

    def import_existing_s3(self, *, design_revision):
        if self.project != "button_led":
            raise ValueError("当前适配器仅支持已有button_led案例；其他工程不借用其证据")
        state = self.design.require_ready()
        self.design.check_revision(state, design_revision)
        manifest = capture_s3_evidence(self.root, self.project)
        # Check now as well as on every read; never store a global passed flag.
        report = assess_s3_evidence(self.root, manifest)
        if not report["evidence_subject_current"] or report["binding_issues"]:
            raise ValueError("已有证据已失效或缺失，未导入")
        previous = self._read("evidence.json")
        value = {"schema_version": 1, "project": self.project, "adapter": "existing_s3_v1",
                 "revision": previous["revision"] + 1 if previous else 1,
                 "source_plan_hash": self.design.plan_hash(state), "manifest": manifest}
        history = self._path("evidence-%06d.json" % value["revision"])
        self.directory.mkdir(parents=True, exist_ok=True)
        with history.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
        self._write("evidence.json", value)
        return self.overview()
