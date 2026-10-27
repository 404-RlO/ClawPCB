"""Local Codex workflow adapter; reuse the platform's confirmation and build gates."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import quote
import uuid

from pydantic import BaseModel, Field

from scripts.environment import ROOT, vscode
from .agent import run_build_task, run_task
from .catalog import catalog, custom_devices, device, import_device
from .design import DesignStore
from .firmware import Firmware
from .processes import redact
from .projects import ProjectFiles, create_project, list_projects, project_path
from .specialists import discuss
from . import confirmations


class UserConfirmation(BaseModel):
    confirm: bool = Field(title="我已核对并确认以上方案", description="必须明确选择同意或不同意；缺少回答不能批准。")


class PluginService:
    def __init__(self):
        self.jobs = {}
        self.tasks = {}
        self.gate = asyncio.Lock()

    @asynccontextmanager
    async def edit(self):
        async with self.gate:
            if any(not task.done() for task in self.tasks.values()):
                raise ValueError("已有后台任务运行，请等待或取消后再修改工程")
            yield

    def state(self, project):
        state = DesignStore(project).load()
        # Discussion history stays local unless explicitly using the specialist.
        return {k: v for k, v in state.items() if k != "messages"}

    async def project(self, action="list", project=None):
        if action == "list":
            return {"projects": list_projects(), "workflow": ["硬件讨论", "用户确认硬件", "接线", "用户确认接线", "代码", "编译", "Wokwi"]}
        if not project:
            raise ValueError("请指定工程")
        if action == "create":
            async with self.edit():
                create_project(project)
        elif action != "state":
            raise ValueError("action须为list/create/state")
        return self.state(project)

    def search(self, project, query="", device_id=None):
        project_path(project)
        if device_id:
            return device(project, device_id)
        items = catalog()["items"] + custom_devices(project)
        needle = query.casefold()
        selected = [item for item in items if needle in (item["id"] + " " + item["name"] + " " + str(item.get("category", ""))).casefold()]
        return {"total": len(selected), "items": selected[:30], "note": "目录条目不代表本机构建或行为已经通过验收"}

    async def requirement(self, project, text):
        async with self.edit():
            DesignStore(project).record_message("user", text)
            return self.state(project)

    async def hardware(self, project, board, parts, explanation):
        async with self.edit():
            DesignStore(project).propose_hardware(board, parts, explanation)
            return self.state(project)

    async def wiring(self, project, connections, explanation):
        async with self.edit():
            DesignStore(project).propose_wiring(connections, explanation)
            return self.state(project)

    async def confirmation(self, project, phase, revision, context):
        if phase not in {"hardware", "wiring"}:
            raise ValueError("phase须为hardware或wiring")
        async with self.edit():
            store = DesignStore(project)
            state = store.load()
            store.check_revision(state, revision)
            if phase == "hardware" and not state["hardware"]:
                raise ValueError("请先提出硬件方案")
            if phase == "wiring" and (not state["hardware_confirmed"] or state["wiring"] is None):
                raise ValueError("请先确认硬件并提出接线方案")
            snapshot = {"project": project, "revision": revision, "requirement": state["requirement"],
                        "hardware": state["hardware"], "wiring": state["wiring"] if phase == "wiring" else None}
        # No accepted/confirmed argument exists on the tool. Only the MCP host
        # can return this interactive result; do not replace it with model text.
        native_started = time.perf_counter()
        try:
            result = await context.elicit("请核对" + ("硬件清单" if phase == "hardware" else "引脚接线") + "。\n" + json.dumps(snapshot, ensure_ascii=False, indent=2), UserConfirmation)
        except Exception as exc:
            error = getattr(exc, 'error', None)
            detail = {'project': project, 'phase': phase, 'revision': revision, 'error_type': type(exc).__name__,
                      'rpc_code': getattr(error, 'code', None), 'seconds': round(time.perf_counter() - native_started, 3)}
            self.confirmation_event(detail)
            raise ValueError("原生表单未完成，仍未批准；" + json.dumps(detail, ensure_ascii=False) + "。请使用默认chat通道展示用户问题并校验本地真实回复，无需反复重启。") from exc
        accepted = result.action == "accept" and result.data is not None and result.data.confirm is True
        self.confirmation_event({'project': project, 'phase': phase, 'revision': revision, 'action': result.action,
                                 'accepted': accepted, 'seconds': round(time.perf_counter() - native_started, 3)})
        async with self.edit():
            if accepted:
                store = DesignStore(project)
                getattr(store, "confirm_" + phase)(revision)
            return {"accepted": accepted, "channel": "native", "host_action": result.action, "design": self.state(project)}

    def confirmation_event(self, detail):
        directory = ROOT / '.local/plugin-confirmation-diagnostics'
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / 'events.jsonl').open('a', encoding='utf-8') as file:
            file.write(json.dumps({'time': datetime.now(timezone.utc).isoformat(), **detail}, ensure_ascii=False) + '\n')

    async def request_confirmation(self, project, phase, revision, context, channel='chat'):
        if channel == 'native':
            return await self.confirmation(project, phase, revision, context)
        if channel != 'chat':
            raise ValueError('channel须为chat或native')
        async with self.edit():
            return confirmations.prepare(project, phase, revision)

    async def complete_confirmation(self, confirmation_id, thread_id):
        async with self.edit():
            return confirmations.complete(confirmation_id, thread_id)

    async def file(self, project, action, path=None, content=None, expected_sha256=None):
        async with self.edit():
            store = DesignStore(project)
            store.apply()
            files = ProjectFiles(project_path(project), ROOT / ".local/plugin-edits" / uuid.uuid4().hex, write_policy=store.validate_source)
            if action == "list":
                return {"files": files.list()}
            if action == "read":
                return files.read(path)
            if action == "write" and isinstance(content, str) and isinstance(expected_sha256, str):
                return files.write(path, content, expected_sha256)
            raise ValueError("action须为list/read/write；写入须包含content与expected_sha256")

    async def custom(self, project, chip_id, definition, binary=None):
        async with self.edit():
            return import_device(project, chip_id, definition, binary)

    def job_path(self, job_id):
        if not re.fullmatch(r"[a-f0-9]{32}", job_id):
            raise ValueError("任务ID无效")
        return ROOT / ".local/plugin-jobs" / job_id / "status.json"

    def persist(self, job):
        path = self.job_path(job["job_id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(redact(json.dumps(job, ensure_ascii=False, indent=2)), "utf-8")
        temporary.replace(path)

    async def start(self, project, task, message="", preview=False):
        if task not in {"build", "generate", "discuss", "device", "preview"}:
            raise ValueError("task须为build/generate/discuss/device/preview")
        async with self.edit():
            project_path(project)
            if task in {"build", "generate", "preview"}:
                DesignStore(project).require_ready()
            if task in {"discuss", "device"} and (not isinstance(message, str) or not message.strip() or len(message) > 16000):
                raise ValueError("请提供最多16000字符的讨论内容")
            job_id = uuid.uuid4().hex
            job = {"job_id": job_id, "project": project, "task": task, "status": "running",
                   "started_at": datetime.now(timezone.utc).isoformat(), "events": [], "result": None}
            self.jobs[job_id] = job
            self.persist(job)
            self.tasks[job_id] = asyncio.create_task(self.execute(job, message, preview))
            return {"job_id": job_id, "status": "running", "next": "调用claw_job查询；运行期间不要修改方案或源码"}

    async def execute(self, job, message, preview):
        started = time.perf_counter()
        def emit(event):
            safe = json.loads(redact(json.dumps(event, ensure_ascii=False)))
            # Keep a compact live tail. Full build/API evidence remains in runs.
            if safe.get("event") != "text_delta":
                if safe.get("event") == "finished":
                    safe = {k: safe[k] for k in ("event", "status", "seconds", "report_path") if k in safe}
                job["events"] = (job["events"] + [safe])[-30:]
                self.persist(job)
        try:
            project, task = job["project"], job["task"]
            if task == "build":
                result = await run_build_task(project, preview=False, sink=emit)
            elif task == "generate":
                result = await run_task(project, DesignStore(project).require_ready()["requirement"], build=True, preview=False, sink=emit)
            elif task in {"discuss", "device"}:
                result = await discuss(project, message, specialist="device" if task == "device" else "hardware", sink=emit)
            else:
                result = {"status": "completed", "model_calls": 0}
            if result["status"] == "completed" and (preview or task == "preview"):
                result["simulation"] = await self.preview(project)
                if result["simulation"]["status"] in {"blocked", "failed"}:
                    result["status"] = result["simulation"]["status"]
            job.update(status=result["status"], result=result)
        except asyncio.CancelledError:
            job.update(status="cancelled", error="后台任务已取消；已完成的修改与记录保留")
        except Exception as exc:
            job.update(status="failed", error=redact(str(exc))[:600])
        finally:
            job["seconds"] = round(time.perf_counter() - started, 3)
            self.persist(job)

    async def status(self, job_id, cancel=False, wait_seconds=0):
        path = self.job_path(job_id)
        task = self.tasks.get(job_id)
        if task and not task.done():
            if cancel:
                task.cancel()
                await task
            elif wait_seconds:
                await asyncio.wait({task}, timeout=max(0, min(wait_seconds, 20)))
        if not path.exists():
            raise ValueError("未找到此任务")
        job = json.loads(path.read_text("utf-8"))
        simulation = (job.get("result") or {}).get("simulation")
        if simulation and simulation.get("status") == "pending":
            request = Path(simulation["request"])
            base = ROOT / ".local/previews"
            if (request.parent.parent == base and request.name == "request.json" and
                    re.fullmatch(r"[a-f0-9]{32}", request.parent.name)):
                receipt = request.with_name("status.json")
                if receipt.is_file() and receipt.resolve() == receipt:
                    status = json.loads(receipt.read_text("utf-8"))
                    if status["status"] in {"command_dispatched", "blocked", "failed"}:
                        simulation.update(status)
                        simulation["note"] = "启动回执不等于图形或行为验收；请观察官方Wokwi模拟器"
                        if status["status"] in {"blocked", "failed"}:
                            job["status"] = status["status"]
                        self.persist(job)
        if job["status"] == "running" and task is None:
            job.update(status="interrupted", error="原MCP进程已退出；不会自动重试。请检查源码、报告后重新启动任务")
        return job

    async def preview(self, project):
        store = DesignStore(project)
        store.apply()
        store.validate_sources()
        if blockers := store.preview_blockers():
            raise ValueError("；".join(blockers))
        firmware = Firmware(ProjectFiles(project_path(project), ROOT / ".local/plugin-preview"), lambda *args, **kwargs: None)
        firmware.restore_build()
        request = Path(firmware.prepare_preview())
        # Dedicated two-folder workspace avoids altering the user's current
        # workspace and gives the official bridge an exact firmware folder.
        folder = ROOT / ".local/plugin-workspaces"
        folder.mkdir(parents=True, exist_ok=True)
        workspace = folder / (project + ".code-workspace")
        if folder.resolve() != folder or workspace.resolve() != workspace:
            raise ValueError("工作区路径不允许链接")
        workspace.write_text(json.dumps({"folders": [{"path": str(ROOT)}, {"path": str(project_path(project))}]}, indent=2), "utf-8")
        opened = await asyncio.to_thread(vscode, ["--new-window", str(workspace)])
        if opened.returncode:
            raise ValueError("VS Code工作区打开失败")
        uri = "vscode://hardware-claw2.wokwi-preview/start?request=" + quote(str(request), safe="")
        launched = await asyncio.to_thread(vscode, ["--open-url", uri])
        if launched.returncode:
            raise ValueError("Wokwi交接失败，请查看VS Code插件状态")
        status_file = request.with_name("status.json")
        for _ in range(60):
            if status_file.exists():
                status = json.loads(status_file.read_text("utf-8"))
                if status["status"] in {"command_dispatched", "blocked", "failed"}:
                    return {"request": str(request), **status, "note": "启动回执不等于图形或行为验收；请观察官方Wokwi模拟器"}
            await asyncio.sleep(0.5)
        return {"request": str(request), "status": "pending", "note": "未收到启动回执，请检查工作区信任、官方Wokwi插件及许可证；未自动重试"}

    async def close(self):
        tasks = [task for task in self.tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
