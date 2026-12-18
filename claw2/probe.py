"""Opt-in Blue Pill diagnostics over a local OpenOCD Tcl RPC session."""
import asyncio
import hashlib
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from scripts.environment import ROOT
from .firmware import Firmware
from .platformio import outputs
from .projects import ProjectFiles


BOARD = "board-stm32-bluepill"
FLASH = 0x08000000


async def inspect_target(image):
    reader, writer = await asyncio.open_connection("127.0.0.1", 6666, limit=8192)

    async def read(address, width=32, count=1):
        # Only internal constants and bounded image offsets enter Tcl.
        writer.write(f"read_memory 0x{address:08x} {width} {count}\x1a".encode("ascii"))
        await writer.drain()
        try:
            frame = await reader.readuntil(b"\x1a")
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
            raise ValueError("OpenOCD 回包不完整或过长") from exc
        tokens = frame[:-1].split()
        if len(tokens) != count or any(not re.fullmatch(rb"0[xX][0-9a-fA-F]{1,8}|[0-9]{1,10}", t) for t in tokens):
            raise ValueError(f"无法读取 0x{address:08X}，请检查 OpenOCD 版本、探针和目标状态")
        values = [int(t, 16 if t.lower().startswith(b"0x") else 10) for t in tokens]
        if any(v >= 1 << width for v in values):
            raise ValueError("OpenOCD 返回值超出位宽")
        return values

    try:
        cpu, = await read(0xE000ED00)
        if (cpu >> 4) & 0xFFF != 0xC23:
            return dict(status="wrong_target", cpuid=hex(cpu), text="内核不是 Cortex-M3，停止读取")
        chip, = await read(0xE0042000)
        identity = dict(cpuid=hex(cpu), dbgmcu_idcode=hex(chip))
        if chip & 0xFFF != 0x410:
            return dict(identity, status="wrong_target", text="器件 ID 与 STM32F1 中容量系列不符，停止读取")
        actual = bytearray()
        for offset in range(0, len(image), 256):
            actual.extend(await read(FLASH + offset, 8, min(256, len(image) - offset)))
        identity.update(flash_sha256=hashlib.sha256(actual).hexdigest(), compared_bytes=len(image))
        if actual != image:
            first = next(i for i, (a, b) in enumerate(zip(actual, image)) if a != b)
            return dict(identity, status="mismatch", first_difference=hex(FLASH + first),
                        text=f"板上 Flash 与当前 BIN 不同，首处差异 0x{FLASH + first:08X}，请核对目标板和烧录版本")
        icsr, vtor = await read(0xE000ED04, 32, 2)
        cfsr, hfsr = await read(0xE000ED28, 32, 2)
        notes = []
        if vtor not in (0, FLASH):
            notes.append(f"向量表重定位到 0x{vtor:08X}")
        if (icsr & 0x1FF) in (3, 4, 5, 6):
            notes.append("采样时正在处理故障异常")
        for shift, name in ((0, "MemManage"), (8, "BusFault"), (16, "UsageFault")):
            if (cfsr >> shift) & (0xFFFF if shift == 16 else 0xFF):
                notes.append(name + " 标志置位")
        if hfsr:
            notes.append(f"HFSR=0x{hfsr:08X}")
        return dict(identity, status="flags" if notes else "matched",
                    registers=dict(ICSR=hex(icsr), VTOR=hex(vtor), CFSR=hex(cfsr), HFSR=hex(hfsr)),
                    text=f"Flash 与 BIN 一致（{len(image)} 字节）。" +
                    ("；".join(notes) if notes else "未见故障标志") + "。分次采样，未验收运行行为。")
    finally:
        writer.close()


def checked_build(store, revision):
    state = store.assert_contract()
    store.check_revision(state, revision)
    if state["hardware"]["board"] != BOARD:
        raise ValueError("真机快照仅支持 STM32F103C8 Blue Pill")
    plan = store.plan_hash(state)
    if (state.get("applied") or {}).get("plan_hash") != plan:
        raise ValueError("请先编译当前确认方案")
    store.validate_sources()
    fw = Firmware(ProjectFiles(store.project_dir, ROOT / ".local/probes"), lambda *a, **kw: None)
    if fw.board != BOARD:
        raise ValueError("工程与确认板型不符")
    fw.restore_build()
    names = outputs(fw.profile)
    hashes = fw.built["artifacts"]
    image = (store.project_dir / names["firmware"]).read_bytes()
    if not 8 <= len(image) <= 65536 or hashlib.sha256(image).hexdigest() != hashes[names["firmware"]]:
        raise ValueError("BIN 长度或哈希异常")
    return image, dict(plan_hash=plan, revision=revision, board=BOARD,
                       bin_sha256=hashes[names["firmware"]], elf_sha256=hashes[names["elf"]])


async def snapshot(store, revision):
    image, binding = checked_build(store, revision)
    try:
        result = await asyncio.wait_for(inspect_target(image), timeout=12)
    except TimeoutError:
        result = dict(status="blocked", text="OpenOCD 读取超时，请检查目标连接")
    except OSError:
        result = dict(status="blocked", text="无法连接本机 OpenOCD Tcl 端口 6666 或连接中断，请检查服务与探针")
    except ValueError as exc:
        result = dict(status="blocked", text=str(exc))
    if checked_build(store, revision)[1] != binding:
        raise ValueError("采样期间固件发生变化，结果已丢弃")
    directory = ROOT / ".local/probes" / store.project
    if directory.resolve() != directory:
        raise ValueError("真机快照目录不允许链接")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (uuid4().hex + ".json")
    record = dict(binding, **result, project=store.project, captured_at=datetime.now(timezone.utc).isoformat(),
                  backend="openocd-tcl", behavior_verified=False)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
    return dict(event="probe_result", project=store.project, revision=revision, status=result["status"],
                text=result["text"], path=str(path))
