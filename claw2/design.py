"""Persisted hardware -> wiring -> code gates. Models cannot confirm for users."""
import hashlib
import json
import os
from pathlib import Path
import re

from scripts.environment import ROOT
from .catalog import device, custom_directory
from .projects import project_path
from .build_profile import LEGACY_PROJECT, MINIMAL_PROJECT
from .platformio import profile, outputs, board_attributes, project_configuration, esp_hook, LIBRARIES, validate_libraries


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class DesignStore:
    def __init__(self, project):
        self.project = project
        self.project_dir = project_path(project)
        self.directory = ROOT / ".local/designs" / project
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.directory.resolve() != self.directory:
            raise ValueError("方案目录不允许链接")
        self.path = self.directory / "state.json"

    def load(self):
        if self.path.exists():
            return json.loads(self.path.read_text("utf-8"))
        return {"project": self.project, "revision": 0, "phase": "hardware", "requirement": "", "hardware": None,
                "hardware_confirmed": False, "wiring": None, "wiring_confirmed": False, "messages": [], "applied": None}

    def save(self, state, event):
        state["revision"] += 1
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
        os.replace(temporary, self.path)
        with (self.directory / "events.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({"event": event, "revision": state["revision"], "phase": state["phase"]}, ensure_ascii=False) + "\n")
        return state

    def check_revision(self, state, revision):
        if type(revision) is not int or revision != state["revision"]:
            raise ValueError("方案已变化，请刷新并确认当前版本")

    def record_message(self, role, text):
        if not isinstance(text, str) or not text.strip() or len(text) > 16000:
            raise ValueError("消息不能为空，且最多16000字符")
        state = self.load()
        if role == "user":
            state["requirement"] = text if not state["requirement"] else state["requirement"] + "\n补充：" + text
            if len(state["requirement"]) > 32000:
                raise ValueError("需求过长，请新建工程整理需求")
            if state["wiring_confirmed"]:
                state.update(wiring_confirmed=False, phase="wiring", applied=None)
        state["messages"] = (state["messages"] + [{"role": role, "content": text}])[-20:]
        return self.save(state, "message_" + role)

    def propose_hardware(self, board_id, parts, explanation):
        board = device(self.project, board_id)
        if board["kind"] != "board" or not board["pins"]:
            raise ValueError("请选择有已核对引脚定义的开发板")
        if not isinstance(parts, list) or len(parts) > 30:
            raise ValueError("器件清单须为列表，最多30项")
        selected, ids = [], {"mcu"}
        for part in parts:
            if not isinstance(part, dict) or not re.fullmatch(r"[a-z][a-z0-9_]{0,29}", str(part.get("id", ""))):
                raise ValueError("每个器件实例须提供id（小写字母开头，字母数字下划线）")
            entry = device(self.project, part.get("type"))
            if entry["kind"] != "part" or not entry["pins"]:
                raise ValueError("器件须有已核对引脚定义；未知器件先导入或生成JSON")
            if part["id"] in ids:
                raise ValueError("器件实例id重复")
            ids.add(part["id"])
            attrs = part.get("attrs", {})
            if not isinstance(attrs, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in attrs.items()):
                raise ValueError("器件attrs须为字符串到字符串的映射")
            if entry["source"] == "official_wokwi" and set(attrs) - set(entry.get("attributes", [])):
                raise ValueError("器件属性未在官方表中核对：" + entry["id"] + "；可用属性：" + ",".join(entry.get("attributes", [])))
            selected.append({"id": part["id"], "type": entry["id"], "attrs": attrs,
                             "name": entry["name"], "pins": entry["pins"], "simulator": entry["simulator"],
                             "definition_hash": entry.get("definition_hash")})
        state = self.load()
        signature = digest({k: board.get(k) for k in ("pins", "pin_map", "target")})
        state.update(hardware={"board": board_id, "board_signature": signature, "parts": selected, "explanation": str(explanation)[:4000]},
                     hardware_confirmed=False, wiring=None, wiring_confirmed=False, phase="hardware", applied=None)
        return self.save(state, "hardware_proposed")

    def confirm_hardware(self, revision):
        state = self.load()
        self.check_revision(state, revision)
        if not state["hardware"]:
            raise ValueError("请先与模型讨论并生成硬件方案")
        self.check_hardware(state["hardware"])
        state.update(hardware_confirmed=True, wiring_confirmed=False, wiring=None, phase="wiring", applied=None)
        return self.save(state, "hardware_confirmed_by_user")

    def validate_wiring(self, hardware, connections):
        entries = {"mcu": device(self.project, hardware["board"])}
        entries.update({p["id"]: device(self.project, p["type"]) for p in hardware["parts"]})
        if not isinstance(connections, list) or len(connections) > 150:
            raise ValueError("接线须为列表，最多150条")
        if hardware["parts"] and not connections:
            raise ValueError("存在外设时接线不能为空")
        result, seen, touched = [], set(), set()
        board = entries["mcu"]
        for item in connections:
            if not isinstance(item, dict):
                raise ValueError("接线项须为对象")
            endpoints = []
            for key in ("from", "to"):
                endpoint = item.get(key, "")
                if not isinstance(endpoint, str) or endpoint.count(":") != 1:
                    raise ValueError("接线端点格式须为实例id:引脚")
                part_id, pin = endpoint.split(":")
                if part_id not in entries or pin not in entries[part_id]["pins"]:
                    raise ValueError("未定义器件或引脚：" + endpoint)
                endpoints.append(endpoint)
                touched.add(part_id)
            if endpoints[0] == endpoints[1] or tuple(sorted(endpoints)) in seen:
                raise ValueError("接线重复或自身相连")
            seen.add(tuple(sorted(endpoints)))
            result.append({"from": endpoints[0], "to": endpoints[1], "purpose": str(item.get("purpose", ""))[:200]})
        if set(entries) - touched and hardware["parts"]:
            raise ValueError("有器件完全未连接：" + ",".join(sorted(set(entries) - touched)))
        # Reject a direct or transitive short between power rails, including the MCU.
        parent = {}
        def find(pin):
            parent.setdefault(pin, pin)
            if parent[pin] != pin:
                parent[pin] = find(parent[pin])
            return parent[pin]
        for wire in result:
            parent[find(wire["from"])] = find(wire["to"])
        rails = {}
        for endpoint in list(parent):
            instance, pin = endpoint.split(":")
            target = entries[instance].get("pin_map", {}).get(pin, pin).upper()
            voltage = "gnd" if target == "GND" or pin.startswith("GND") else "3.3" if target == "POWER(3.3)" else "5" if target == "POWER(5)" else None
            if voltage:
                rails.setdefault(find(endpoint), set()).add(voltage)
        if any(len(values) > 1 for values in rails.values()):
            raise ValueError("接线把不同电源轨直接短接，请修正")
        return result

    def propose_wiring(self, connections, explanation):
        state = self.load()
        if not state["hardware_confirmed"]:
            raise ValueError("用户尚未确认硬件，不能进入接线阶段")
        wires = self.validate_wiring(state["hardware"], connections)
        state.update(wiring={"connections": wires, "explanation": str(explanation)[:4000]},
                     wiring_confirmed=False, phase="wiring", applied=None)
        return self.save(state, "wiring_proposed")

    def confirm_wiring(self, revision):
        state = self.load()
        self.check_revision(state, revision)
        if not state["hardware_confirmed"] or state["wiring"] is None:
            raise ValueError("请先确认硬件并生成接线方案")
        self.validate_wiring(state["hardware"], state["wiring"]["connections"])
        state.update(wiring_confirmed=True, phase="ready")
        return self.save(state, "wiring_confirmed_by_user")

    def require_ready(self):
        state = self.load()
        if not state["hardware_confirmed"] or not state["wiring_confirmed"] or state["phase"] != "ready":
            raise ValueError("请先与模型沟通并依次确认硬件、引脚接线，才能写代码或编译")
        board = device(self.project, state["hardware"]["board"])
        self.check_hardware(state["hardware"])
        self.validate_wiring(state["hardware"], state["wiring"]["connections"])
        profile(board["id"])
        for part in state["hardware"]["parts"]:
            current = device(self.project, part["type"])
            if current.get("definition_hash") != part.get("definition_hash"):
                raise ValueError("器件定义已变化，请重新确认硬件和接线")
        return state

    def check_hardware(self, hardware):
        board = device(self.project, hardware["board"])
        signature = digest({k: board.get(k) for k in ("pins", "pin_map", "target")})
        if hardware.get("board_signature") != signature:
            raise ValueError("开发板定义已变化，请更新硬件提案后重新确认")
        for part in hardware["parts"]:
            current = device(self.project, part["type"])
            if current.get("definition_hash") != part.get("definition_hash") or current["pins"] != part["pins"]:
                raise ValueError("器件定义已变化，请重新提出硬件方案")
            if current["source"] == "official_wokwi" and set(part["attrs"]) - set(current.get("attributes", [])):
                raise ValueError("存在未核对的器件属性，请更新硬件提案")

    def plan_hash(self, state):
        return digest({"hardware": state["hardware"], "wiring": state["wiring"], "requirement": state["requirement"]})

    def assert_contract(self, expected=None):
        state = self.require_ready()
        if expected is not None and self.plan_hash(state) != expected:
            raise ValueError("确认方案在运行期间变化，任务已停止")
        if state["applied"]:
            for relative, sha in state["applied"]["hashes"].items():
                path = self.project_dir / relative
                if path.resolve() != path or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                    raise ValueError("已确认的硬件/接线文件变化，请重新讨论并确认：" + relative)
        return state

    def apply(self):
        state = self.assert_contract()
        build = profile(state["hardware"]["board"])
        hook = esp_hook() if build["framework"] == "espidf" else ""
        build_signature = digest({"profile": build, "configuration": project_configuration(build),
                                  "hook": hook, "board_attributes": board_attributes(build)})
        if (state["applied"] and state["applied"].get("build_backend") == "platformio" and
                state["applied"].get("build_signature") == build_signature):
            return state
        board = device(self.project, state["hardware"]["board"])
        parts = [{"type": board["id"], "id": "mcu", "top": 0, "left": 0, "attrs": board_attributes(build)}]
        for index, part in enumerate(state["hardware"]["parts"]):
            parts.append({"type": part["type"], "id": part["id"], "attrs": part["attrs"],
                          "top": (index // 3) * 120, "left": 220 + (index % 3) * 130})
        diagram = {"version": 1, "author": "Hardware-CLAW 2", "editor": "wokwi", "parts": parts,
                   "connections": [[w["from"], w["to"], "green", []] for w in state["wiring"]["connections"]]}
        artifacts = outputs(build)
        config = '[wokwi]\nversion = 1\nfirmware = "' + artifacts["firmware"] + '"\nelf = "' + artifacts["elf"] + '"\n'
        pending = {"diagram.json": json.dumps(diagram, ensure_ascii=False, indent=2),
                   "platformio.ini": project_configuration(build),
                   "hardware.json": json.dumps({"board": board["id"], "target": build["target"], "build_backend": "platformio",
                                                "build": build, "plan_hash": self.plan_hash(state)}, indent=2)}
        if build["framework"] == "espidf":
            cmake = self.project_dir / "CMakeLists.txt"
            pending["CMakeLists.txt"] = (cmake.read_text("utf-8") if cmake.exists() and cmake.read_text("utf-8") not in
                                         (LEGACY_PROJECT, MINIMAL_PROJECT) else MINIMAL_PROJECT)
            pending["sdkconfig.defaults"] = 'CONFIG_IDF_TARGET="' + build["target"] + '"\n'
            pending["claw_platformio.py"] = hook
        for part in state["hardware"]["parts"]:
            if not part["type"].startswith("chip-"):
                continue
            chip_id = part["type"][5:]
            source = custom_directory(self.project) / (chip_id + ".chip.json")
            pending["chips/" + source.name] = source.read_text("utf-8")
            binary = source.with_suffix(".wasm")
            if binary.exists():
                pending["chips/" + binary.name] = binary.read_bytes()
                config += '\n[[chip]]\nname = "' + chip_id + '"\nbinary = "chips/' + binary.name + '"\n'
        pending["wokwi.toml"] = config
        backup = self.directory / "before-apply" / str(state["revision"])
        hashes = {}
        for name, content in pending.items():
            path = self.project_dir / name
            if path.resolve() != path:
                raise ValueError("硬件文件不允许链接")
            raw = content if isinstance(content, bytes) else content.encode("utf-8")
            if path.exists() and path.read_bytes() == raw:
                hashes[name] = hashlib.sha256(raw).hexdigest()
                continue
            if path.exists():
                old = backup / name
                old.parent.mkdir(parents=True, exist_ok=True)
                old.write_bytes(path.read_bytes())
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        libraries = self.project_dir / "claw-libraries.ini"
        if not libraries.exists():
            libraries.write_text(LIBRARIES, "utf-8")
        validate_libraries(libraries.read_text("utf-8"))
        if build["framework"] == "espidf":
            main = self.project_dir / "main"
            main.mkdir(exist_ok=True)
            if not (main / "main.c").exists() and not (main / "main.cpp").exists():
                (main / "main.c").write_text('#include "freertos/FreeRTOS.h"\n#include "freertos/task.h"\nvoid app_main(void) { while (1) vTaskDelay(pdMS_TO_TICKS(1000)); }\n', "utf-8")
            if not (main / "CMakeLists.txt").exists():
                (main / "CMakeLists.txt").write_text('idf_component_register(SRCS "main.c" INCLUDE_DIRS ".")\n', "utf-8")
        else:
            source = self.project_dir / "src/main.cpp"
            source.parent.mkdir(exist_ok=True)
            if not any(source.parent.glob("*.c")) and not any(source.parent.glob("*.cpp")):
                source.write_text('#include <Arduino.h>\nvoid setup() {}\nvoid loop() { delay(1000); }\n', "utf-8")
        state["applied"] = {"plan_hash": self.plan_hash(state), "hashes": hashes,
                            "build_backend": "platformio", "build_profile": build, "build_signature": build_signature}
        return self.save(state, "confirmed_design_applied")

    def preview_blockers(self):
        state = self.assert_contract()
        return [p["name"] + "只有JSON引脚定义，尚无WASM行为模型" for p in state["hardware"]["parts"] if p["simulator"] == "json_only"]

    def validate_source(self, relative, content):
        state = self.assert_contract()
        if relative in (state.get("applied") or {}).get("hashes", {}) or relative.startswith("chips/"):
            raise ValueError("此文件由用户确认方案生成，不能由代码Agent修改；请先重新确认硬件/接线")
        if relative == "claw-libraries.ini":
            validate_libraries(content)
        if Path(relative).suffix.lower() not in {".c", ".h", ".cpp", ".hpp"}:
            return
        board = device(self.project, state["hardware"]["board"])
        allowed = set()
        for connection in state["wiring"]["connections"]:
            for endpoint in (connection["from"], connection["to"]):
                if endpoint.startswith("mcu:"):
                    target = board["pin_map"].get(endpoint[4:], endpoint[4:])
                    if re.fullmatch(r"GPIO\d+", target):
                        allowed.add(int(target[4:]))
        # Ignore comments and string literals; this is a conservative GPIO lint,
        # not a full C/C++ proof of dynamically calculated pin usage.
        content = re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', "", content, flags=re.S)
        referenced = {int(pin) for pin in re.findall(r"\bGPIO_NUM_(\d+)\b", content)}
        referenced.update(int(pin) for pin in re.findall(r"#define\s+\w*(?:GPIO|PIN)\w*\s+\(?\s*(\d+)\b", content))
        referenced.update(int(pin) for pin in re.findall(r"\bgpio_\w+\(\s*(\d+)\s*[,)]", content))
        if referenced - allowed:
            raise ValueError("源码引用未确认GPIO：" + ",".join(map(str, sorted(referenced - allowed))))

    def validate_sources(self):
        libraries = self.project_dir / "claw-libraries.ini"
        if libraries.exists():
            validate_libraries(libraries.read_text("utf-8"))
        state = self.assert_contract()
        framework = profile(state["hardware"]["board"])["framework"]
        folders = ("main", "components", "include", "lib") if framework == "espidf" else ("src", "include", "lib")
        for folder in (self.project_dir / name for name in folders):
            if not folder.exists():
                continue
            for path in folder.rglob("*"):
                if path.is_file() and path.suffix.lower() in {".c", ".h", ".cpp", ".hpp"}:
                    if path.resolve() != path:
                        raise ValueError("源码不允许链接")
                    self.validate_source(path.relative_to(self.project_dir).as_posix(), path.read_text("utf-8"))
