"""Bound all model file operations to one firmware project."""
import hashlib
import json
from pathlib import Path
import re

from scripts.environment import ROOT

WORKSPACE = ROOT / "workspace"
SUFFIXES = {".c", ".h", ".cpp", ".hpp", ".txt", ".json", ".toml", ".md", ".defaults", ".ini", ".yaml", ".yml", ".ld", ".s"}
BLOCKED = {"build", "managed_components", "dependencies.lock", "sdkconfig", "sdkconfig.claw", "secrets", "credentials"}


def project_path(name: str, *, exists=True) -> Path:
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name):
        raise ValueError("工程名只能包含字母、数字、下划线和连字符（最多64字符）")
    WORKSPACE.mkdir(exist_ok=True)
    if WORKSPACE.is_symlink() or WORKSPACE.resolve() != WORKSPACE:
        raise ValueError("workspace 不允许链接或重解析路径")
    path = WORKSPACE / name
    if path.resolve() != path or (exists and not path.is_dir()):
        raise ValueError("工程不存在或路径不安全")
    return path


def create_project(name: str) -> dict:
    target = project_path(name, exists=False)
    if target.exists():
        raise ValueError("同名工程已存在，请选择它或使用新名称")
    # No source or board configuration until the user confirms hardware + wiring.
    target.mkdir()
    return {"project": name, "path": str(target)}


def list_projects() -> list[str]:
    WORKSPACE.mkdir(exist_ok=True)
    return sorted(p.name for p in WORKSPACE.iterdir() if p.is_dir() and not p.is_symlink()
                  and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", p.name))


class ProjectFiles:
    def __init__(self, project: Path, run_dir: Path, write_policy=None):
        self.root = project.resolve()
        self.run_dir = run_dir
        self.changed = []
        self.write_policy = write_policy

    def path(self, relative: str) -> Path:
        if not isinstance(relative, str) or "\\" in relative or ":" in relative:
            raise ValueError("使用工程内以 / 分隔的相对路径")
        rel = Path(relative)
        if rel.is_absolute() or not rel.parts or any(
            p.startswith(".") or p.lower() in BLOCKED or "secret" in p.lower()
            or "credential" in p.lower() or p.lower().endswith(".dpapi") for p in rel.parts
        ) or ".." in rel.parts:
            raise ValueError("文件路径不允许")
        if rel.suffix.lower() not in SUFFIXES and relative != "claw_platformio.py":
            raise ValueError("仅允许工程文本文件")
        candidate = self.root / rel
        if not candidate.resolve().is_relative_to(self.root) or candidate.resolve() != candidate:
            raise ValueError("文件路径越界或含链接")
        return candidate

    def list(self) -> list[str]:
        result = []
        # Walk only allowed directories; build output is never sent to the model.
        import os
        for parent, dirs, files in os.walk(self.root, followlinks=False):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in BLOCKED
                       and not (Path(parent) / d).is_symlink()]
            for name in files:
                relative = (Path(parent) / name).relative_to(self.root).as_posix()
                try:
                    self.path(relative)
                except ValueError:
                    continue
                result.append(relative)
                if len(result) >= 200:
                    return sorted(result)
        return sorted(result)

    def read(self, relative: str) -> dict:
        path = self.path(relative)
        if path.stat().st_size > 65536:
            raise ValueError("单个文件上限64 KiB，请缩小工程文件")
        content = path.read_text("utf-8")
        return {"path": relative, "content": content,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def write(self, relative: str, content: str, expected_sha256: str) -> dict:
        if self.write_policy:
            self.write_policy(relative, content)
        path = self.path(relative)
        raw = content.encode("utf-8")
        if re.search(r"sk-[A-Za-z0-9_-]{12,}", content):
            raise ValueError("不允许将模型密钥写入工程")
        if len(raw) > 65536:
            raise ValueError("单个文件上限64 KiB")
        before = path.read_bytes() if path.exists() else None
        actual = hashlib.sha256(before).hexdigest() if before is not None else "new"
        if actual != expected_sha256:
            raise ValueError("文件已变化；请重新读取并用最新sha256修改。新文件使用new")
        if before == raw:
            return {"path": relative, "sha256": actual, "bytes": len(raw), "unchanged": True}
        backup = self.run_dir / "before" / relative
        if not backup.exists() and not backup.with_name(backup.name + ".new-file").exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            if before is not None:
                backup.write_bytes(before)
            else:
                marker = backup.with_name(backup.name + ".new-file")
                marker.write_text("new file", "utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        if relative not in self.changed:
            self.changed.append(relative)
        result = {"path": relative, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
        (self.run_dir / "changes.json").write_text(json.dumps(self.changed, ensure_ascii=False), "utf-8")
        return result

    def fingerprint(self) -> dict:
        return {p: hashlib.sha256(self.path(p).read_bytes()).hexdigest() for p in self.list()}
