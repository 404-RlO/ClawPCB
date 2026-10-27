"""Persistent newline-JSON stdio transport. No network listener."""
import asyncio
import json
import sys

from .agent import run_task, run_build_task
from .projects import create_project, list_projects
from .processes import redact
from .catalog import catalog, custom_devices, import_device
from .design import DesignStore
from .specialists import discuss
from .firmware import Firmware
from .projects import ProjectFiles
from scripts.environment import ROOT


def send(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


async def serve():
    running = None
    active_id = None
    send({"event": "ready", "protocol": 2, "projects": list_projects(), "catalog": catalog()})
    def design_event(project, request_id=None):
        send({"event": "design_state", "id": request_id, "project": project,
              "design": DesignStore(project).load(), "custom_devices": custom_devices(project)})
    try:
        while line := await asyncio.to_thread(sys.stdin.readline):
            command = {}
            try:
                command = json.loads(line)
                if not isinstance(command, dict):
                    raise ValueError("命令须为JSON对象")
                request_id = command.get("id")
                action = command.get("command")
                if action == "cancel":
                    if running and not running.done():
                        running.cancel()
                        await running
                    send({"event": "cancel_ack", "id": request_id})
                elif running and not running.done():
                    raise ValueError("已有任务运行中，请等待或取消")
                elif action == "create":
                    send({"event": "created", "id": request_id, **create_project(command["project"]), "projects": list_projects()})
                    design_event(command["project"], request_id)
                elif action == "list":
                    send({"event": "projects", "id": request_id, "projects": list_projects()})
                elif action == "design":
                    design_event(command["project"], request_id)
                elif action in {"confirm_hardware", "confirm_wiring", "edit_hardware", "edit_wiring", "import_device", "retry_preview"}:
                    store = DesignStore(command["project"])
                    if action == "confirm_hardware":
                        store.confirm_hardware(command["revision"])
                    elif action == "confirm_wiring":
                        store.confirm_wiring(command["revision"])
                    elif action == "edit_hardware":
                        proposal = command["hardware"]
                        store.check_revision(store.load(), command["revision"])
                        store.propose_hardware(proposal["board"], proposal["parts"], proposal.get("explanation", "用户编辑方案"))
                    elif action == "edit_wiring":
                        proposal = command["wiring"]
                        store.check_revision(store.load(), command["revision"])
                        store.propose_wiring(proposal["connections"], proposal.get("explanation", "用户编辑接线"))
                    elif action == "import_device":
                        import_device(command["project"], command["chip_id"], command["definition"], command.get("binary"))
                    elif action == "retry_preview":
                        store.apply()
                        store.validate_sources()
                        blockers = store.preview_blockers()
                        if blockers:
                            raise ValueError("；".join(blockers))
                        def preview_event(kind, **data):
                            send({"event": kind, "id": request_id, **data})
                        firmware = Firmware(ProjectFiles(store.project_dir, ROOT / ".local/preview-reuse"), preview_event)
                        firmware.restore_build()
                        firmware.prepare_preview()
                    design_event(command["project"], request_id)
                elif action in {"run", "build", "discuss", "device_agent"}:
                    if action in {"run", "build"}:
                        store = DesignStore(command["project"])
                        state = store.require_ready()
                        command["prompt"] = state["requirement"]
                    active_id = request_id
                    def emit(value, identifier=active_id):
                        send({"id": identifier, **value})
                    async def execute(payload=command, callback=emit):
                        try:
                            if payload["command"] in {"discuss", "device_agent"}:
                                await discuss(payload["project"], payload["message"],
                                              specialist="device" if payload["command"] == "device_agent" else "hardware", sink=callback)
                            elif payload["command"] == "build":
                                await run_build_task(payload["project"], preview=payload.get("preview", True), sink=callback)
                            else:
                                await run_task(payload["project"], payload["prompt"], build=payload.get("build", True),
                                               preview=payload.get("preview", True), sink=callback)
                        except Exception as exc:
                            callback({"event": "error", "error": redact(str(exc))[:600]})
                        finally:
                            try:
                                design_event(payload["project"], payload.get("id"))
                            except (OSError, ValueError, KeyError):
                                pass
                    running = asyncio.create_task(execute())
                else:
                    raise ValueError("未知命令")
            except (ValueError, KeyError, OSError, TypeError) as exc:
                send({"event": "error", "id": command.get("id") if isinstance(command, dict) else None,
                      "error": redact(str(exc))[:600]})
    finally:
        if running and not running.done():
            running.cancel()
            await running


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(serve())
