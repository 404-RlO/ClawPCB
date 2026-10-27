"""ESP-IDF build and hash-verified official Wokwi handoff."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import tomllib
import uuid

from scripts.environment import ROOT, configuration
from .processes import child_environment, run_process
from .build_profile import bootstrap_requirements


class Firmware:
    def __init__(self, files, emit):
        self.files, self.emit = files, emit
        self.built = None
        self.last_result = None
        self.environment = None
        self.jobs = configuration()["esp_idf"].get("build_jobs", 4)
        if type(self.jobs) is not int or not 1 <= self.jobs <= 16:
            raise ValueError("esp_idf.build_jobs须为1至16的整数")
        manifest = self.files.root / "hardware.json"
        self.target = json.loads(manifest.read_text("utf-8"))["target"] if manifest.exists() else "esp32s3"
        if self.target not in {"esp32", "esp32s2", "esp32s3", "esp32c3", "esp32c6"}:
            raise ValueError("当前编译适配器不支持该芯片目标")

    @property
    def cache_path(self):
        return ROOT / ".local/build-cache" / self.files.root.name / "success.json"

    def compile_fingerprint(self):
        # Circuit layout and chip behavior are simulator inputs, independent of
        # the MCU executable. Snapshot them separately when handing off Wokwi.
        hashes = {p: sha for p, sha in self.files.fingerprint().items()
                  if p not in {"diagram.json", "wokwi.toml", "hardware.json"} and not p.startswith("chips/")}
        for name in ("sdkconfig", "dependencies.lock"):
            path = self.files.root / name
            if path.exists():
                if path.resolve() != path:
                    raise ValueError("编译配置不允许链接")
                hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        # Component-manager dependencies are excluded from model file tools,
        # but their edits must still invalidate reuse.
        managed = self.files.root / "managed_components"
        if managed.exists():
            for path in managed.rglob("*"):
                if path.is_file():
                    if path.resolve() != path:
                        raise ValueError("依赖文件不允许链接")
                    hashes[path.relative_to(self.files.root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        return hashes

    def toolchain_signature(self):
        settings = configuration()["esp_idf"]
        version = Path(settings["root"]) / "tools/cmake/version.cmake"
        identity = {k: str(settings[k]) for k in ("root", "tools", "python")}
        identity["version"] = hashlib.sha256(version.read_bytes()).hexdigest() if version.exists() else None
        return identity

    def restore_build(self):
        """Reuse a successful executable only when all compilation inputs match."""
        self.built = None
        try:
            saved = json.loads(self.cache_path.read_text("utf-8"))
            if (saved["version"] != 1 or saved["target"] != self.target or
                    saved["toolchain"] != self.toolchain_signature() or saved["inputs"] != self.compile_fingerprint()):
                raise ValueError("源码、板型或编译配置已变化")
            artifacts = self.artifact_hashes()
            if saved["artifacts"] != {p: sha for p, sha in artifacts.items() if p.startswith("build/")}:
                raise ValueError("编译产物已变化")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ValueError("没有匹配的成功固件，请先点击仅编译：" + str(exc)[:160]) from exc
        self.built = {"sources": self.files.fingerprint(), "artifacts": artifacts}
        self.emit("build_reused", text="已核对源码、配置和固件哈希，复用已有固件；未调用模型或编译器")

    def save_build(self):
        destination = self.cache_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        document = {"version": 1, "target": self.target, "toolchain": self.toolchain_signature(),
                    "inputs": self.compile_fingerprint(),
                    "artifacts": {p: sha for p, sha in self.built["artifacts"].items() if p.startswith("build/")}}
        temporary = destination.with_suffix(".tmp")
        temporary.write_text(json.dumps(document, indent=2), "utf-8")
        os.replace(temporary, destination)

    async def prepare_environment(self):
        if self.environment is not None:
            return self.environment
        started = time.perf_counter()
        self.emit("environment_start", text="正在准备独立ESP-IDF环境，最多30秒")
        settings = configuration()["esp_idf"]
        env = child_environment()
        # VS Code can inherit another project's Python/MSYS/IDF environment.
        # Use configured ESP-IDF paths and a small deterministic Windows PATH.
        for key in list(env):
            if key.startswith(("IDF_", "ESP_IDF", "VSCODE_")) or key in {"PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "MSYSTEM", "ELECTRON_RUN_AS_NODE"}:
                env.pop(key, None)
        env.update(IDF_PATH=str(Path(settings["root"]).resolve()), IDF_TOOLS_PATH=str(Path(settings["tools"]).resolve()),
                   IDF_PYTHON_ENV_PATH=str(Path(settings["python"]).parent.parent),
                   IDF_TARGET=self.target, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        env["CMAKE_BUILD_PARALLEL_LEVEL"] = str(self.jobs)
        if os.name == "nt":
            windows = Path(env.get("SYSTEMROOT", "C:/Windows"))
            git = settings.get("git") or shutil.which("git.exe")
            paths = [str(Path(settings["python"]).parent), str(windows / "System32"), str(windows)]
            if git:
                paths.append(str(Path(git).parent))
            env["PATH"] = os.pathsep.join(paths)
        else:
            env["PATH"] = str(Path(settings["python"]).parent) + os.pathsep + env.get("PATH", "")
        self.files.run_dir.mkdir(parents=True, exist_ok=True)
        (self.files.run_dir / "build-environment.json").write_text(json.dumps(
            {k: v for k, v in env.items() if k in {"PATH", "IDF_PATH", "IDF_TOOLS_PATH", "IDF_PYTHON_ENV_PATH", "MSYSTEM", "PYTHONPATH", "PYTHONHOME"}}, indent=2), "utf-8")
        exported = []
        def collect(kind, **data):
            exported.append(data["text"])
        try:
            result = await run_process([settings["python"], Path(settings["root"]) / "tools/idf_tools.py",
                                        "export", "--format", "key-value"],
                                       cwd=self.files.root, env=env, emit=collect, timeout=30)
        except TimeoutError as exc:
            raise RuntimeError("ESP-IDF环境准备超过30秒，已终止进程。请检查配置中的IDF工具、Python和Git路径；尚未开始编译。") from exc
        if result["exit_code"]:
            for line in exported:
                self.emit("build_output", text=line)
            raise RuntimeError("ESP-IDF环境导出失败，请检查工具安装：" + "\n".join(result["tail"][-4:]))
        for line in exported:
            if "=" in line:
                key, value = line.split("=", 1)
                if key == "PATH":
                    value = value.replace("%PATH%", env["PATH"]).replace("$PATH", env["PATH"])
                if key in {"PATH", "OPENOCD_SCRIPTS", "IDF_CCACHE_ENABLE", "ESP_ROM_ELF_DIR", "ESP_IDF_VERSION"}:
                    env[key] = value
        self.environment = env
        # ESP-IDF exports the installed ccache directory onto PATH. Explicitly
        # enable it; keep a shared project-external cache across new projects.
        ccache = shutil.which("ccache", path=env["PATH"])
        if ccache:
            env["IDF_CCACHE_ENABLE"] = "1"
            env["CCACHE_DIR"] = str(ROOT / ".local/ccache")
            env["CCACHE_BASEDIR"] = str(ROOT / "workspace")
        self.emit("build_output", text="ccache已启用，跨工程复用编译缓存" if ccache else "未找到ccache；保留当前工程的增量构建缓存")
        self.emit("environment_end", seconds=round(time.perf_counter() - started, 3))
        return env

    async def build(self):
        started = time.perf_counter()
        self.built = None
        self.cache_path.unlink(missing_ok=True)
        settings = configuration()["esp_idf"]
        requirements = bootstrap_requirements(self.files.root, settings["root"])
        if requirements:
            # Only the untouched generated scaffold is migrated. Track the
            # change with the same backup and conflict checks as agent edits.
            current = self.files.read("main/CMakeLists.txt")
            self.files.write("main/CMakeLists.txt", requirements, current["sha256"])
            self.emit("file_changed", path="main/CMakeLists.txt")
        before = self.files.fingerprint()
        sdkconfig = self.files.root / "sdkconfig"
        if sdkconfig.exists():
            import re
            match = re.search(r'^CONFIG_IDF_TARGET="([^"]+)"', sdkconfig.read_text("utf-8"), re.M)
            if match and match.group(1) != self.target:
                archive = ROOT / ".local/build-archives" / self.files.root.name / uuid.uuid4().hex
                archive.mkdir(parents=True)
                for name in ("build", "sdkconfig", "sdkconfig.old"):
                    original = self.files.root / name
                    if original.exists():
                        if original.resolve() != original or not original.is_relative_to(ROOT / "workspace"):
                            raise ValueError("旧构建目录路径不安全")
                        original.rename(archive / name)
                self.emit("build_output", text="板型目标变化；旧构建已保存在" + str(archive))
        env = await self.prepare_environment()
        self.emit("build_start", project=self.files.root.name, target=self.target)
        result = await run_process([settings["python"], Path(settings["root"]) / "tools/idf.py",
                                   "-D", "CMAKE_JOB_POOLS=claw_compile=" + str(self.jobs) + ";claw_link=1",
                                   "-D", "CMAKE_JOB_POOL_COMPILE=claw_compile", "-D", "CMAKE_JOB_POOL_LINK=claw_link", "build"],
                                   cwd=self.files.root, env=env, emit=self.emit)
        result["seconds"] = round(time.perf_counter() - started, 3)
        if result["exit_code"] == 0 and before == self.files.fingerprint():
            self.built = {"sources": before, "artifacts": self.artifact_hashes()}
            self.save_build()
        elif result["exit_code"] == 0:
            raise RuntimeError("编译期间源码变化，请重新编译")
        self.last_result = result
        self.emit("build_end", **result)
        return result

    def artifact_hashes(self):
        project = self.files.root
        document = tomllib.loads((project / "wokwi.toml").read_text("utf-8"))
        config = document["wokwi"]
        flasher = json.loads((project / "build/flasher_args.json").read_text("utf-8"))
        names = {"diagram.json", "wokwi.toml", "build/flasher_args.json"}
        names.update(config[k] for k in ("elf", "firmware"))
        names.update("build/" + p for p in flasher["flash_files"].values())
        for chip in document.get("chip", []):
            names.add(chip["binary"])
            names.add(str(Path(chip["binary"]).with_suffix(".json")).replace("\\", "/"))
        hashes = {}
        for name in names:
            path = project / name
            if not path.resolve().is_relative_to(project) or path.resolve() != path:
                raise ValueError("固件路径越界或含链接")
            hashes[path.relative_to(project).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        return hashes

    def prepare_preview(self):
        if not self.built or self.built["sources"] != self.files.fingerprint():
            raise ValueError("当前源码尚未成功编译")
        if self.built["artifacts"] != self.artifact_hashes():
            raise ValueError("编译产物已变化，请重新编译")
        directory = ROOT / ".local/previews" / uuid.uuid4().hex
        directory.mkdir(parents=True)
        request = directory / "request.json"
        job = {"version": 1, "project_dir": str(self.files.root), "hashes": {**self.built["sources"], **self.built["artifacts"]}}
        if (self.files.root / "hardware.json").exists():
            from .design import DesignStore
            design = DesignStore(self.files.root.name)
            state = design.assert_contract()
            blockers = design.preview_blockers()
            if blockers:
                raise ValueError("；".join(blockers))
            job["design"] = {"plan_hash": state["applied"]["plan_hash"]}
        request.write_text(json.dumps(job, indent=2), "utf-8")
        self.emit("preview_ready", request=str(request), project_dir=str(self.files.root),
                  status="prepared", note="等待VS Code桥接；图形和行为须手动验证")
        return str(request)
