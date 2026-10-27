"""Public Wokwi catalog and project-local custom chip definitions."""
import base64
import hashlib
import json
import math
import re

from scripts.environment import ROOT
from .projects import project_path


def catalog():
    return json.loads((ROOT / "configs/hardware_catalog.json").read_text("utf-8"))


def custom_directory(project):
    project_path(project)
    directory = ROOT / ".local/custom-devices" / project
    directory.mkdir(parents=True, exist_ok=True)
    if directory.resolve() != directory:
        raise ValueError("自定义器件目录不允许链接")
    return directory


def validate_chip(definition):
    if not isinstance(definition, dict) or set(definition) - {"name", "author", "pins", "controls", "display"}:
        raise ValueError("器件JSON仅允许name、author、pins、controls、display")
    if not isinstance(definition.get("name"), str) or not 1 <= len(definition["name"]) <= 100:
        raise ValueError("器件name不能为空且最多100字符")
    if not isinstance(definition.get("author", ""), str):
        raise ValueError("author须为字符串")
    pins = definition.get("pins")
    if not isinstance(pins, list) or not 1 <= len(pins) <= 128:
        raise ValueError("pins须为1至128个引脚名称")
    if any(not isinstance(pin, str) or (pin and not re.fullmatch(r"[A-Za-z0-9_.+-]{1,30}", pin)) for pin in pins):
        raise ValueError("引脚名只允许字母、数字、点、下划线、加减号；空串只用于布局占位")
    actual = [p for p in pins if p]
    if not actual or len(set(actual)) != len(actual):
        raise ValueError("引脚须非空且不能重名")
    controls = definition.get("controls", [])
    if not isinstance(controls, list) or len(controls) > 20:
        raise ValueError("controls须为列表，最多20项")
    ids = []
    for control in controls:
        if not isinstance(control, dict) or control.get("type") != "range":
            raise ValueError("当前Chips API只支持range控件")
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,39}", str(control.get("id", ""))):
            raise ValueError("控件id不合法")
        ids.append(control["id"])
        if not isinstance(control.get("label"), str):
            raise ValueError("控件须提供label")
        values = [control.get(k) for k in ("min", "max", "step")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
            raise ValueError("控件范围须为有限数值")
        if values[0] >= values[1] or values[2] <= 0:
            raise ValueError("控件范围或步长无效")
    if len(set(ids)) != len(ids):
        raise ValueError("控件id重复")
    if "display" in definition:
        display = definition["display"]
        if not isinstance(display, dict) or any(type(display.get(k)) is not int or not 1 <= display[k] <= 1024 for k in ("width", "height")):
            raise ValueError("display宽高须为1至1024的整数")
    if len(json.dumps(definition, ensure_ascii=False).encode()) > 65536:
        raise ValueError("器件JSON过大")
    if re.search(r"sk-[A-Za-z0-9_-]{12,}", json.dumps(definition)):
        raise ValueError("器件定义不允许包含模型密钥")
    return definition


def import_device(project, chip_id, definition, binary=None):
    if not isinstance(chip_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", chip_id):
        raise ValueError("器件标识须为小写字母开头，最多40个小写字母、数字、连字符")
    definition = validate_chip(definition)
    directory = custom_directory(project)
    target = directory / (chip_id + ".chip.json")
    if target.exists():
        raise ValueError("同名自定义器件已存在，请使用新的标识，避免修改已确认的定义")
    raw = None
    if binary is not None:
        try:
            raw = base64.b64decode(binary, validate=True)
        except Exception as exc:
            raise ValueError("WASM须为有效base64数据") from exc
        if not raw.startswith(b"\x00asm\x01\x00\x00\x00") or len(raw) > 4 * 1024 * 1024:
            raise ValueError("WASM文件头无效或超过4MiB")
    target.write_text(json.dumps(definition, ensure_ascii=False, indent=2) + "\n", "utf-8")
    if raw is not None:
        target.with_suffix(".wasm").write_bytes(raw)
    return device(project, "chip-" + chip_id)


def custom_devices(project):
    directory = custom_directory(project)
    return [device(project, "chip-" + file.name.removesuffix(".chip.json")) for file in sorted(directory.glob("*.chip.json"))]


def device(project, part_id):
    if not isinstance(part_id, str):
        raise ValueError("器件类型须为字符串")
    if part_id.startswith("chip-"):
        chip_id = part_id[5:]
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", chip_id):
            raise ValueError("自定义器件标识无效")
        path = custom_directory(project) / (chip_id + ".chip.json")
        if path.resolve() != path:
            raise ValueError("器件定义不允许链接")
        definition = validate_chip(json.loads(path.read_text("utf-8")))
        binary = path.with_suffix(".wasm")
        if binary.resolve() != binary:
            raise ValueError("器件模型不允许链接")
        digest = hashlib.sha256(path.read_bytes() + (binary.read_bytes() if binary.exists() else b"")).hexdigest()
        return {"id": part_id, "name": definition["name"], "kind": "part", "category": "Custom",
                "pins": [p for p in definition["pins"] if p], "pin_map": {}, "source": "user_custom",
                "simulator": "custom_wasm" if binary.exists() else "json_only", "definition": definition,
                "definition_hash": digest, "docs": "https://docs.wokwi.com/chips-api/chip-json"}
    for item in catalog()["items"]:
        if item["id"] == part_id:
            return item
    raise ValueError("器件不在已核对的官方目录或当前工程自定义库中：" + part_id)
