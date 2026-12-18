"""Official MCP SDK stdio entrypoint for the Hardware-CLAW Codex plugin."""
from contextlib import asynccontextmanager
import sys
from typing import Literal

from mcp.server.fastmcp import FastMCP, Context
from mcp.types import ToolAnnotations

from .plugin_service import PluginService
from scripts.environment import ROOT, configuration
from pathlib import Path
from .platformio import runtime_settings, CORE_VERSION

service = PluginService()


@asynccontextmanager
async def lifespan(server):
    try:
        yield {}
    finally:
        await service.close()


mcp = FastMCP("Hardware-CLAW", instructions="需求、两次用户确认、代码和编译均在Codex聊天推进。默认claw_request_confirmation返回awaiting_user及绑定版本的question/options，不是拒绝。用Codex request_user_input_async向用户提问，等待真实回复；再用claw_complete_confirmation提供confirmation_id和当前thread_id（任务ID/CODEX_THREAD_ID），后端只读该会话的原始user角色消息验证回执。不得代填批准、转述助手文本或修改会话/状态文件。原生MCP表单为可选native通道，失败不反复重启。默认preview=false，只有用户明确要求Wokwi时才由CLI/URI打开VS Code；不使用Computer Use/CUA/Sky、截图或鼠标键盘自动化。图形和授权提示由用户手动确认。", lifespan=lifespan, log_level="WARNING")
read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
external = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)


@mcp.tool(annotations=read)
def claw_environment() -> dict:
    """无模型调用地检查本地工程、PlatformIO/Python路径和确认方式；不读取凭据。"""
    settings = runtime_settings()
    return {"root": str(ROOT), "python_exists": Path(settings["python"]).is_file(),
            "build_backend": "platformio", "core_version": CORE_VERSION, "core_dir": settings["core_dir"],
            "confirmation": "Codex chat question + backend-verified local user-message receipt; optional native MCP form",
            "simulation": "VS Code CLI + official Wokwi URI; trust/license/visual verification require the user",
            "development_ui": "Codex conversation; VS Code opens only when the user explicitly requests Wokwi simulation",
            "interaction_policy": "No Computer Use, CUA, Sky, screenshots or GUI automation in this workflow, including fallback/verification"}


@mcp.tool(annotations=write)
async def claw_projects(action: Literal["list", "create", "state"] = "list", project: str | None = None) -> dict:
    """列出、创建空白工程或查看当前方案、确认状态和revision；create会创建本地文件夹。"""
    return await service.project(action, project)


@mcp.tool(annotations=read)
def claw_catalog(project: str, query: str = "", device_id: str | None = None) -> dict:
    """查询官方器件目录和用户自定义器件；指定device_id核对精确引脚及本机构建适配。"""
    return service.search(project, query, device_id)


@mcp.tool(annotations=write)
async def claw_requirement(project: str, text: str) -> dict:
    """记录用户真实需求/补充，已有接线确认会失效。不要把助手建议当用户确认。"""
    return await service.requirement(project, text)


@mcp.tool(annotations=write)
async def claw_propose_hardware(project: str, board: str, parts: list[dict], explanation: str) -> dict:
    """提交待确认硬件清单。parts每项为id/type/attrs；不批准、不生成代码。"""
    return await service.hardware(project, board, parts, explanation)


@mcp.tool(annotations=write)
async def claw_propose_wiring(project: str, connections: list[dict], explanation: str) -> dict:
    """已确认硬件后提交接线：每项from/to为实例id:精确引脚，purpose说明用途。"""
    return await service.wiring(project, connections, explanation)


@mcp.tool(annotations=write)
async def claw_request_confirmation(project: str, phase: Literal["hardware", "wiring"], revision: int, ctx: Context,
                                    channel: Literal["chat", "native"] = "chat") -> dict:
    """生成绑定方案版本的待确认question/options；用Codex提问等待用户。默认不依赖MCP表单；没有同意参数。"""
    return await service.request_confirmation(project, phase, revision, ctx, channel)


@mcp.tool(annotations=write)
async def claw_complete_confirmation(confirmation_id: str, thread_id: str) -> dict:
    """用户答复后只读指定Codex本地会话核验原始user回执；不接受同意文本/布尔值。thread_id取当前任务ID或CODEX_THREAD_ID。"""
    return await service.complete_confirmation(confirmation_id, thread_id)


@mcp.tool(annotations=write)
async def claw_files(project: str, action: Literal["list", "read", "write"], path: str | None = None,
                     content: str | None = None, expected_sha256: str | None = None) -> dict:
    """两次人工确认后访问工程文本；写入需先read获取sha256，新文件用new；锁定图纸和配置。"""
    return await service.file(project, action, path, content, expected_sha256)


@mcp.tool(annotations=write)
async def claw_custom_device(project: str, chip_id: str, definition: dict, binary: str | None = None) -> dict:
    """校验保存自定义chip JSON；可选binary为用户提供WASM的base64。JSON-only不能仿真。"""
    return await service.custom(project, chip_id, definition, binary)


@mcp.tool(annotations=external)
async def claw_start(project: str, task: Literal["build", "generate", "discuss", "device", "preview"],
                     message: str = "", preview: bool = False) -> dict:
    """启动后台任务并立即返回job_id。build本机编译；generate/discuss/device调用DeepSeek；preview通过VS Code CLI/URI复用固件启动官方Wokwi，无需Computer Use。"""
    return await service.start(project, task, message, preview)


@mcp.tool(annotations=write)
async def claw_job(job_id: str, cancel: bool = False, wait_seconds: int = 0) -> dict:
    """读取任务进度、真实编译/模型报告或取消任务；可等待0至20秒，未完成时稍后继续查询。"""
    return await service.status(job_id, cancel, wait_seconds)


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    mcp.run(transport="stdio")
