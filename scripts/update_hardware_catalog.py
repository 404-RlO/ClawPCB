"""Refresh public Wokwi metadata from official source repos, without a CLI/token."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
from pathlib import Path
import re
import urllib.request
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from claw2.platformio import PROFILES, profile

ROOT = Path(__file__).resolve().parents[1]
DOCS = "https://raw.githubusercontent.com/wokwi/wokwi-docs/main/docs/"
BOARDS = {
    "board-esp32-s3-devkitc-1": ("esp32s3", "ESP32-S3 DevKitC-1"),
    "board-esp32-devkit-c-v4": ("esp32", "ESP32 DevKitC V4"),
    "board-esp32-c3-devkitm-1": ("esp32c3", "ESP32-C3 DevKitM-1"),
    "board-esp32-s2-devkitm-1": ("esp32s2", "ESP32-S2 DevKitM-1"),
    "board-esp32-c6-devkitc-1": ("esp32c6", "ESP32-C6 DevKitC-1"),
}


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Hardware-CLAW2-catalog"})
    with urllib.request.urlopen(request, timeout=25) as response:
        return response.read(1024 * 1024).decode("utf-8")


def pin_table(markdown):
    match = re.search(r"## Pin (?:names|connections|description|configuration)(.*?)(?=\n## |\Z)", markdown, re.S | re.I)
    pins = []
    if match:
        for line in match[1].splitlines():
            if not line.startswith("|"):
                continue
            value = line.split("|")[1].strip().replace("`", "").replace("**", "")
            for token in re.split(r"\s*[,/]\s*", value):
                if re.fullmatch(r"[A-Za-z0-9_.+-]{1,30}", token) and token.lower() not in {"name", "pin"} and set(token) != {"-"}:
                    pins.append(token)
    return sorted(set(pins))


def attributes(markdown):
    match = re.search(r"## Attributes(.*?)(?=\n## |\Z)", markdown, re.S | re.I)
    names = []
    if match:
        started = False
        for line in match[1].splitlines():
            if line.startswith("|"):
                started = True
                name = line.split("|")[1].strip().replace("`", "").replace("**", "")
                if re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,60}", name) and name.lower() not in {"name", "attribute"}:
                    names.append(name)
            elif started:
                break
    return sorted(set(names))


def apply_build_profiles(items, read=fetch):
    """Attach build profiles and exact pins, including ranges omitted by tables."""
    for item in items:
        if item["id"] not in PROFILES:
            continue
        part = item["id"]
        build = profile(part)
        if part.startswith("board-") and not part.startswith("board-esp32"):
            url = "https://raw.githubusercontent.com/wokwi/wokwi-boards/main/boards/" + part[6:] + "/board.json"
            raw = re.sub(r'("(?:\\.|[^"\\])*")|//[^\r\n]*|/\*.*?\*/', lambda m: m.group(1) or "", read(url), flags=re.S)
            raw = re.sub(r'("(?:\\.|[^"\\])*")|,\s*([}\]])', lambda m: m.group(1) or m.group(2), raw)
            definition = json.loads(raw)
            item["pin_map"] = {pin: info.get("target", "") for pin, info in definition["pins"].items()}
            item["pins"] = list(item["pin_map"])
            item["pin_source"] = url
        elif part in {"wokwi-arduino-uno", "wokwi-arduino-nano", "wokwi-arduino-mega"}:
            mega, nano = part.endswith("mega"), part.endswith("nano")
            digital, analog = (54, 16) if mega else (14, 8 if nano else 6)
            pins = [str(i) for i in range(digital)] + ["A" + str(i) for i in range(analog)]
            pins += ["GND." + str(i) for i in range(1, 6 if mega else 3 if nano else 4)] + ["VIN", "5V"]
            if mega:
                pins += ["5V.1", "5V.2"]
            item["pins"] = pins
            item["pin_map"] = {p: "GPIO" + p if p.isdigit() else "GND" if p.startswith("GND") else
                               "power(5)" if p in {"VIN", "5V", "5V.1", "5V.2"} else p for p in pins}
            item["pin_source"] = item["docs"]
        elif part == "wokwi-attiny85":
            item["pins"] = ["PB" + str(i) for i in range(6)] + ["GND", "VCC"]
            item["pin_map"] = {p: "GPIO" + p[2:] if p.startswith("PB") else "power(5)" if p == "VCC" else p for p in item["pins"]}
            item["pin_source"] = item["docs"]
        elif part == "wokwi-pi-pico":
            pins = ["GP" + str(i) for i in list(range(23)) + [26, 27, 28]]
            pins += ["GND." + str(i) for i in range(1, 9)] + ["VSYS", "VBUS", "3V3", "TP4", "TP5"]
            item["pins"] = pins
            item["pin_map"] = {p: "GPIO" + p[2:] if p.startswith("GP") else "GND" if p.startswith("GND") else
                               "power(3.3)" if p == "3V3" else "power(5)" if p in {"VSYS", "VBUS"} else
                               "GPIO23" if p == "TP4" else "GPIO25" for p in pins}
            item["pin_source"] = item["docs"]
        item.update(target=build["target"], build_backend="platformio", build=build, status="adapter_available")
    return items


def main():
    index = fetch(DOCS + "getting-started/supported-hardware.md")
    references = {}
    category = "other"
    for line in index.splitlines():
        if line.startswith("## "):
            category = line[3:].strip()
        for label, slug in re.findall(r"\[([^\]]+)\]\(\.\./parts/([^\)]+)\)", line):
            references[slug.removesuffix(".md")] = (label, category)
    errors = []
    def read_part(item):
        slug, (label, category) = item
        try:
            markdown = fetch(DOCS + "parts/" + slug + ".md")
            pins = pin_table(markdown)
            attrs = attributes(markdown)
        except Exception as exc:
            errors.append({"id": slug, "error": type(exc).__name__})
            pins = []
            attrs = []
        is_board = category == "Microcontrollers"
        return {"id": slug, "name": label, "category": category, "kind": "board" if is_board else "part",
                "pins": pins, "attributes": attrs, "pin_map": {}, "source": "official_wokwi", "simulator": "builtin",
                "docs": "https://docs.wokwi.com/parts/" + slug, "target": None,
                "build_backend": None, "status": "pins_known" if pins else "needs_pin_definition"}
    with ThreadPoolExecutor(max_workers=8) as pool:
        items = list(pool.map(read_part, references.items()))
    for part_id, (target, label) in BOARDS.items():
        slug = part_id.removeprefix("board-")
        url = "https://raw.githubusercontent.com/wokwi/wokwi-boards/main/boards/" + slug + "/board.json"
        raw = fetch(url)
        # Official board definitions may contain JSONC comments.
        raw = re.sub(r'("(?:\\.|[^"\\])*")|//[^\r\n]*|/\*.*?\*/', lambda m: m.group(1) or "", raw, flags=re.S)
        definition = json.loads(raw)
        mapping = {pin: info.get("target", "") for pin, info in definition["pins"].items()}
        items = [i for i in items if i["id"] != part_id]
        items.append({"id": part_id, "name": label, "kind": "board", "category": "Microcontrollers",
                      "pins": list(mapping), "pin_map": mapping, "target": target, "build_backend": "esp-idf",
                      "source": "official_wokwi", "simulator": "builtin", "status": "adapter_available",
                      "docs": "https://docs.wokwi.com/guides/esp32", "pin_source": url})
    # These exact pins are documented in the official reference; reject guesses.
    known = {"wokwi-pushbutton": ["1.l", "1.r", "2.l", "2.r"], "wokwi-resistor": ["1", "2"],
             "wokwi-led": ["A", "C"], "wokwi-pushbutton-6mm": ["1.l", "1.r", "2.l", "2.r"]}
    for item in items:
        if item["id"] in known:
            item["pins"] = known[item["id"]]
            item["status"] = "pins_known"
    output = ROOT / "configs/hardware_catalog.json"
    apply_build_profiles(items)
    output.write_text(json.dumps({"version": 1, "checked_on": date.today().isoformat(),
        "source": "https://docs.wokwi.com/getting-started/supported-hardware", "items": items,
        "refresh_errors": errors}, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(json.dumps({"items": len(items), "pin_tables": sum(bool(i["pins"]) for i in items), "refresh_errors": errors}))


if __name__ == "__main__":
    main()
