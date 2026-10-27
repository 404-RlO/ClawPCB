"""Cancellable process trees, without arbitrary model shell access."""
import asyncio
import os
import re
import subprocess
from collections import deque


def redact(text: str) -> str:
    return re.sub(r"sk-[A-Za-z0-9_-]+", "[REDACTED]", str(text))


def child_environment() -> dict:
    return {k: v for k, v in os.environ.items() if not any(
        word in k.upper() for word in ("API_KEY", "API_TOKEN", "ACCESS_TOKEN", "CLI_TOKEN", "LANGSMITH", "LANGCHAIN_TRACING")
    )}


async def stop_tree(process):
    if process.returncode is not None:
        return
    if os.name == "nt":
        killer = await asyncio.create_subprocess_exec(
            "taskkill.exe", "/PID", str(process.pid), "/T", "/F",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        await killer.wait()
    else:
        import signal
        os.killpg(process.pid, signal.SIGKILL)
    await process.wait()


async def run_process(args, *, cwd, env, emit, timeout=600):
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    process = await asyncio.create_subprocess_exec(
        *map(str, args), cwd=str(cwd), env=env,
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT, limit=1024 * 1024, **options)
    tail = deque(maxlen=60)
    try:
        async with asyncio.timeout(timeout):
            while True:
                line = await process.stdout.readline()
                if not line:
                    break
                text = redact(line.decode("utf-8", errors="replace").rstrip())
                if len(text) > 4000:
                    text = text[:1500] + " ... [长行中部省略] ... " + text[-2300:]
                tail.append(text)
                emit("build_output", text=text)
            code = await process.wait()
    except BaseException:
        await stop_tree(process)
        raise
    return {"exit_code": code, "tail": list(tail)}
