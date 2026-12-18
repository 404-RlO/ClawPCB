"""Check a two-channel Wokwi VCD against the S3 button/LED behavior."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import uuid


FEMTOSECONDS_PER_MS = 10**12
TIMESCALE = {unit: 1000**power for power, unit in enumerate(("fs", "ps", "ns", "us", "ms", "s"))}
CHANNELS = ("D0", "D1")  # GPIO4 button (active low), GPIO5 LED command (active high)
MAX_VCD_BYTES = 8 * 1024 * 1024
CAPTURE_FILES = ("diagram.json", "wokwi.toml", "firmware.bin", "firmware.elf")
BOUNCE_MS = 5
IDLE_MS = 100
SHORT_PRESS_MS = (80, 400)
LONG_PRESS_MS = 600
RESPONSE_MS = 80


def read_channels(vcd):
    commands = re.finditer(r"\$(\w+)\b(.*?)\$end(?=\s|$)", vcd, re.S)
    symbols, multiplier = {}, None
    for command in commands:
        name, value = command.groups()
        fields = value.split()
        if name == "timescale":
            match = re.fullmatch(r"(1|10|100)\s*(fs|ps|ns|us|ms|s)", value.strip())
            if not match or multiplier is not None:
                raise ValueError("VCD 时间单位缺失、重复或不支持")
            multiplier = int(match[1]) * TIMESCALE[match[2]]
        elif name == "var" and len(fields) >= 4 and fields[3] in CHANNELS:
            if fields[1] != "1" or fields[3] in symbols or fields[2] in symbols.values():
                raise ValueError("D0 和 D1 必须是两个独立的单比特通道")
            symbols[fields[3]] = fields[2]
        elif name == "enddefinitions":
            body = vcd[command.end():]
            break
    else:
        raise ValueError("VCD 缺少完整的信号定义")
    if multiplier is None or set(symbols) != set(CHANNELS):
        raise ValueError("VCD 必须包含时间单位和 D0、D1 通道")

    # Remove comments first so their text cannot be mistaken for sample data.
    body = re.sub(r"\$comment\b.*?\$end(?=\s|$)", "", body, flags=re.S)
    tokens = iter(re.finditer(r"\S+", body))
    changes = {symbol: [] for symbol in symbols.values()}
    tick = 0
    for match in tokens:
        token = match[0]
        if token.startswith("#"):
            value = token[1:]
            if not value.isdecimal() or len(value) > 20 or int(value) < tick:
                raise ValueError("VCD 时间戳无效或逆序")
            tick = int(value)
        elif token in {"$dumpvars", "$dumpall", "$dumpon", "$end"}:
            continue
        elif token.startswith("$"):
            raise ValueError("捕获停止记录或包含无法判定的 VCD 指令")
        else:
            kind = token[0].lower()
            value = kind
            if value in {"b", "r"}:
                symbol_token = next(tokens, None)
                if symbol_token is None:
                    raise ValueError("VCD 信号记录不完整")
                symbol = symbol_token[0]
                value = token[1:].lower()
            else:
                symbol = token[1:]
                if value not in {"0", "1", "x", "z"} or not symbol:
                    raise ValueError("VCD 信号记录格式不支持")
            if symbol in changes:
                if kind == "r" or value not in {"0", "1", "x", "z"}:
                    raise ValueError("VCD 包含无效的单比特样本")
                channel = changes[symbol]
                if not channel or channel[-1][1] != value:
                    channel.append((tick * multiplier, value))
    return tuple(changes[symbols[name]] for name in CHANNELS)


def verify_trace(vcd):
    """Apply the short/long/short test and report measured digital transitions."""
    button, led = read_channels(vcd)
    idle_start = next((time for time, level in button if level == "1"), None)
    if idle_start is None or not led:
        return {"status": "inconclusive", "reason": "未观察到空闲按键和 LED 输出"}
    # Require stable button levels for 5 ms to group contact bounce into one press.
    # The final observed release can be the last timestamp in a Wokwi VCD.
    stable = [(time, level) for index, (time, level) in enumerate(button)
              if time >= idle_start and (index == len(button) - 1
                                         or button[index + 1][0] - time >= BOUNCE_MS * FEMTOSECONDS_PER_MS)]
    edges = []
    for time, level in stable:
        if not edges or edges[-1][1] != level:
            edges.append((time, level))
    if [level for _, level in edges] != list("1010101"):
        return {"status": "inconclusive", "reason": "需要完整的短按、长按、短按及三次松开"}
    if any(level in {"x", "z"} for time, level in button if time >= edges[0][0]):
        return {"status": "inconclusive", "reason": "测试期间按键信号含未知或高阻电平"}
    presses = list(zip((time for time, _ in edges[1::2]), (time for time, _ in edges[2::2])))
    lengths = [(stop - start) / FEMTOSECONDS_PER_MS for start, stop in presses]
    if not (SHORT_PRESS_MS[0] <= lengths[0] <= SHORT_PRESS_MS[1] and
            lengths[1] >= LONG_PRESS_MS and SHORT_PRESS_MS[0] <= lengths[2] <= SHORT_PRESS_MS[1]):
        return {"status": "inconclusive", "reason": "按键持续时间未覆盖短按、长按和再次短按",
                "press_ms": lengths}
    first_known = next((time for time, level in led if level in {"0", "1"}), None)
    if first_known is None:
        return {"status": "inconclusive", "reason": "没有可判定的 LED 输出样本"}
    start = max(edges[0][0], first_known)
    idle_gaps = [presses[0][0] - start, presses[1][0] - presses[0][1],
                 presses[2][0] - presses[1][1]]
    if min(idle_gaps) < IDLE_MS * FEMTOSECONDS_PER_MS:
        return {"status": "inconclusive", "reason": "按键前及两次操作之间须有至少 100 ms 的可观测空闲"}
    if any(level in {"x", "z"} for time, level in led if time >= start):
        return {"status": "inconclusive", "reason": "测试期间 LED 输出含未知或高阻电平"}

    initial = [level for time, level in led if time <= start][-1]
    observed = [(time, level) for time, level in led if time > start]
    checks = {"initial_off": initial == "0"}
    responses = []
    press_transition_count = 0
    for number, ((pressed, released), expected, duration) in enumerate(zip(presses, "101", lengths), 1):
        during_press = [(time, level) for time, level in observed if pressed <= time < released]
        latencies = [(time - pressed) / FEMTOSECONDS_PER_MS for time, _ in during_press]
        checks[f"press_{number}"] = (len(during_press) == 1 and during_press[0][1] == expected
                                    and latencies[0] <= RESPONSE_MS)
        press_transition_count += len(during_press)
        responses.append({"press_ms": duration, "expected_level": int(expected),
                          "transitions": [{"after_press_ms": latency, "level": int(level)}
                                          for latency, (_, level) in zip(latencies, during_press)]})
    checks["no_changes_outside_presses"] = press_transition_count == len(observed)
    return {"status": "passed" if all(checks.values()) else "failed", "checks": checks, "presses": responses}


def prepare_capture():
    """Copy the currently verified S3 build into an isolated measurement project."""
    import tomllib
    from scripts.environment import ROOT
    from .design import DesignStore
    from .firmware import Firmware
    from .projects import ProjectFiles

    design = DesignStore("button_led")
    state = design.assert_contract()
    project = design.project_dir
    output = ROOT / ".local" / "behavior-captures" / uuid.uuid4().hex
    if output.resolve() != output:
        raise ValueError("捕获目录不能通过链接")
    firmware = Firmware(ProjectFiles(project, output), lambda *args, **kwargs: None)
    firmware.restore_build()
    diagram = json.loads((project / "diagram.json").read_text("utf-8"))
    # This experiment is deliberately tied to the existing, fixed S3 GPIO contract.
    required = {frozenset(pair) for pair in (("btn1:2.l", "mcu:4"), ("btn1:1.l", "mcu:GND.1"),
                                             ("mcu:5", "r1:1"), ("r1:2", "led1:A"),
                                             ("led1:C", "mcu:GND.2"))}
    actual = {frozenset(connection[:2]) for connection in diagram["connections"]}
    parts = {part["id"]: part["type"] for part in diagram["parts"]}
    if actual != required or parts != {"mcu": "board-esp32-s3-devkitc-1", "btn1": "wokwi-pushbutton",
                                       "r1": "wokwi-resistor", "led1": "wokwi-led"}:
        raise ValueError("捕获准备只支持现有 button_led 的 S3 参考接线")
    diagram["parts"].append({"type": "wokwi-logic-analyzer", "id": "logic", "top": 155, "left": 225})
    diagram["connections"].extend([[source, "logic:" + pin, "blue", []]
                                   for source, pin in (("mcu:4", "D0"), ("mcu:5", "D1"),
                                                       ("mcu:GND.1", "GND"))])
    config = tomllib.loads((project / "wokwi.toml").read_text("utf-8"))["wokwi"]
    image = (project / config["firmware"]).read_bytes()
    elf = (project / config["elf"]).read_bytes()
    source_hashes = firmware.built["artifacts"]
    copies = {"firmware.bin": (image, config["firmware"]), "firmware.elf": (elf, config["elf"])}
    if any(hashlib.sha256(data).hexdigest() != source_hashes[source] for data, source in copies.values()):
        raise ValueError("读取时固件文件已变化")
    if source_hashes != firmware.artifact_hashes() or design.assert_contract() != state:
        raise ValueError("测量工程准备期间原始项目已变化")
    output.mkdir(parents=True)
    for name, (data, _) in copies.items():
        (output / name).write_bytes(data)
    (output / "diagram.json").write_text(json.dumps(diagram, ensure_ascii=False, indent=2), "utf-8")
    (output / "wokwi.toml").write_text(
        '[wokwi]\nversion = 1\nfirmware = "firmware.bin"\nelf = "firmware.elf"\nvcdFile = "wokwi.vcd"\n',
        "utf-8",
    )
    manifest = {"status": "prepared", "directory": str(output), "trace": str(output / "wokwi.vcd"),
                "project": "button_led", "plan_sha256": design.plan_hash(state), "source_artifacts": source_hashes,
                "capture_inputs": {name: hashlib.sha256((output / name).read_bytes()).hexdigest()
                                   for name in CAPTURE_FILES}}
    (output / "capture.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8")
    return manifest


def check_capture(source):
    """Check a supplied trace, optionally with the inputs of a prepared capture."""
    manifest = None
    if source.is_dir():
        manifest = json.loads((source / "capture.json").read_text("utf-8"))
        inputs = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in CAPTURE_FILES}
        if manifest["project"] != "button_led" or manifest["capture_inputs"] != inputs:
            raise ValueError("测量工程的接线、配置或固件已变更，请准备新批次")
        source = source / "wokwi.vcd"
        if not source.is_file():
            raise ValueError("尚未生成 wokwi.vcd，请完成操作并停止 VS Code 中的 Wokwi 模拟")
    with source.open("rb") as handle:
        data = handle.read(MAX_VCD_BYTES + 1)
    if len(data) > MAX_VCD_BYTES:
        raise ValueError("VCD 超过 8 MiB，请缩短采集")
    result = {**verify_trace(data.decode("ascii")), "trace_sha256": hashlib.sha256(data).hexdigest(),
              "scope": "provided_s3_digital_trace"}
    if manifest is not None:
        result["capture_inputs_verified"] = True
        result["snapshot_plan_sha256"] = manifest["plan_sha256"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="Prepare an isolated official Wokwi project from the verified S3 build")
    check = commands.add_parser("check", help="Classify a prepared capture directory or supplied VCD")
    check.add_argument("source", type=Path)
    args = parser.parse_args()
    try:
        result = prepare_capture() if args.command == "prepare" else check_capture(args.source)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        result = {"status": "inconclusive", "reason": str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return {"passed": 0, "prepared": 0, "failed": 1, "inconclusive": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
