"""Unified PlatformIO builds and hash-verified official Wokwi handoff."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import tomllib
import uuid

from scripts.environment import ROOT
from .processes import child_environment, run_process
from .platformio import CORE_VERSION, ENVIRONMENT, profile, runtime_settings, project_configuration, validate_libraries
from .build_profile import bootstrap_requirements


class Firmware:
    def __init__(self, files, emit):
        self.files, self.emit = files, emit
        self.built = None
        self.last_result = None
        self.environment = None
        self.settings = runtime_settings()
        self.jobs = self.settings["build_jobs"]
        manifest = self.files.root / "hardware.json"
        hardware = json.loads(manifest.read_text("utf-8")) if manifest.exists() else {}
        self.board = hardware.get("board", "board-esp32-s3-devkitc-1")
        self.profile = profile(self.board)
        self.target = self.profile["target"]
        if hardware.get("build") is not None and hardware["build"] != self.profile:
            raise ValueError("工程构建配置与当前板型不符，请重新应用确认方案")

    @property
    def cache_path(self):
        return ROOT / ".local/build-cache" / self.files.root.name / "success.json"

    def compile_fingerprint(self):
        # Circuit layout and chip behavior are simulator inputs, independent of
        # the MCU executable. Snapshot them separately when handing off Wokwi.
        hashes = {p: sha for p, sha in self.files.fingerprint().items()
                  if p not in {"diagram.json", "wokwi.toml", "hardware.json"} and not p.startswith("chips/")}
        for name in ("sdkconfig", "sdkconfig.claw", "dependencies.lock", "claw_platformio.py"):
            path = self.files.root / name
            if path.exists():
                if path.resolve() != path:
                    raise ValueError("编译配置不允许链接")
                hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        # Component-manager dependencies are excluded from model file tools,
        # but their edits must still invalidate reuse.
        for managed in (self.files.root / "managed_components", self.files.root / ".pio/libdeps"):
            if not managed.exists():
                continue
            for path in managed.rglob("*"):
                if path.is_file() and ".git" not in path.parts:
                    if path.resolve() != path:
                        raise ValueError("依赖文件不允许链接")
                    hashes[path.relative_to(self.files.root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        return hashes

    def toolchain_signature(self):
        settings = self.settings
        python = Path(settings["python"])
        core = Path(settings["core_dir"])
        identity = {"backend": "platformio", "core_version": CORE_VERSION, "profile": self.profile,
                    "python": str(python), "core_dir": str(core), "packages": {}}
        identity["python_hash"] = hashlib.sha256(python.read_bytes()).hexdigest() if python.is_file() else None
        metadata = list((python.parent.parent / "Lib/site-packages").glob("platformio-*.dist-info/METADATA"))
        identity["core_metadata"] = [hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(metadata)]
        platform_name = ("raspberrypi" if "platform-raspberrypi.git" in self.profile["platform"] else
                         self.profile["platform"].split("/")[-1].split("@")[0])
        platform_dir = core / "platforms" / platform_name
        manifest = platform_dir / "platform.json"
        packages = {"tool-scons"}
        if manifest.exists():
            packages.update(json.loads(manifest.read_text("utf-8")).get("packages", {}))
        for directory, names in ((platform_dir, ("platform.json", ".piopm")),
                                 *((core / "packages" / package, ("package.json", ".piopm")) for package in sorted(packages))):
            for name in names:
                path = directory / name
                if path.is_file():
                    identity["packages"][path.relative_to(core).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        return identity

    @staticmethod
    def build_artifacts(artifacts):
        return {p: sha for p, sha in artifacts.items() if p.startswith((".pio/build/", "build/"))}

    def restore_build(self):
        """Reuse a successful executable only when all compilation inputs match."""
        self.built = None
        try:
            saved = json.loads(self.cache_path.read_text("utf-8"))
            if (saved["version"] != 2 or saved["target"] != self.target or
                    saved["toolchain"] != self.toolchain_signature() or saved["inputs"] != self.compile_fingerprint()):
                raise ValueError("源码、板型或编译配置已变化")
            artifacts = self.artifact_hashes()
            if saved["artifacts"] != self.build_artifacts(artifacts):
                raise ValueError("编译产物已变化")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ValueError("没有匹配的成功固件，请先点击仅编译：" + str(exc)[:160]) from exc
        self.built = {"sources": self.files.fingerprint(), "artifacts": artifacts,
                      "inputs": self.compile_fingerprint()}
        self.emit("build_reused", text="已核对源码、配置和固件哈希，复用已有固件；未调用模型或编译器")

    def save_build(self):
        destination = self.cache_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        document = {"version": 2, "target": self.target, "toolchain": self.toolchain_signature(),
                    "inputs": self.compile_fingerprint(),
                    "artifacts": self.build_artifacts(self.built["artifacts"])}
        self.built["inputs"] = document["inputs"]
        temporary = destination.with_suffix(".tmp")
        temporary.write_text(json.dumps(document, indent=2), "utf-8")
        os.replace(temporary, destination)

    async def prepare_environment(self):
        if self.environment is not None:
            return self.environment
        started = time.perf_counter()
        self.emit("environment_start", text="正在检查独立PlatformIO环境，首次构建会下载对应工具链")
        settings = self.settings
        if not Path(settings["python"]).is_file():
            raise RuntimeError("PlatformIO尚未安装，请运行scripts/setup_platformio.py")
        env = child_environment()
        for key in list(env):
            if key.startswith(("IDF_", "ESP_IDF", "VSCODE_", "PLATFORMIO_")) or key in {
                "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "MSYSTEM", "ELECTRON_RUN_AS_NODE",
                "CMAKE_GENERATOR", "CMAKE_TOOLCHAIN_FILE", "CC", "CXX", "CFLAGS", "CXXFLAGS", "LDFLAGS"}:
                env.pop(key, None)
        env.update(PLATFORMIO_CORE_DIR=settings["core_dir"], PLATFORMIO_SETTING_ENABLE_TELEMETRY="No",
                   PLATFORMIO_SETTING_CHECK_PLATFORMIO_INTERVAL="0", PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                   CMAKE_BUILD_PARALLEL_LEVEL=str(self.jobs))
        for key in list(env):
            if key.startswith("GIT_CONFIG_"):
                env.pop(key)
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.longpaths", GIT_CONFIG_VALUE_0="true",
                   GIT_TERMINAL_PROMPT="0")
        if os.name == "nt":
            windows = Path(env.get("SYSTEMROOT", "C:/Windows"))
            git = shutil.which("git.exe")
            paths = [str(Path(settings["python"]).parent), str(windows / "System32"), str(windows)]
            if git:
                paths.append(str(Path(git).parent))
            env["PATH"] = os.pathsep.join(paths)
        self.files.run_dir.mkdir(parents=True, exist_ok=True)
        (self.files.run_dir / "build-environment.json").write_text(json.dumps(
            {k: env[k] for k in ("PATH", "PLATFORMIO_CORE_DIR", "PYTHONUTF8")}, indent=2), "utf-8")
        result = await run_process([settings["python"], "-m", "platformio", "--version"],
                                   cwd=self.files.root, env=env, emit=self.emit, timeout=30)
        if result["exit_code"] or not any("version " + CORE_VERSION in line for line in result["tail"]):
            raise RuntimeError("PlatformIO Core版本不匹配，请运行scripts/setup_platformio.py安装" + CORE_VERSION)
        self.environment = env
        self.emit("environment_end", seconds=round(time.perf_counter() - started, 3))
        return env

    def archive_previous_build(self):
        project = self.files.root
        for name in (".pio", ".pio/build", ".pio/libdeps", "build", "sdkconfig", "sdkconfig.claw"):
            path = project / name
            if path.resolve() != path:
                raise ValueError("编译路径不允许链接")
        marker = project / ".pio/claw-profile.json"
        changed = marker.exists() and json.loads(marker.read_text("utf-8")) != self.profile
        legacy = (project / "build").exists()
        if changed or legacy:
            archive = ROOT / ".local/build-archives" / project.name / uuid.uuid4().hex
            archive.mkdir(parents=True)
            for name in ((".pio", "build", "sdkconfig", "sdkconfig.old", "sdkconfig.claw") if changed else ("build", "sdkconfig", "sdkconfig.old")):
                original = project / name
                if original.exists():
                    if original.resolve() != original or not original.is_relative_to((ROOT / "workspace").resolve()):
                        raise ValueError("旧构建目录路径不安全")
                    # Preserve same-target legacy sdkconfig as PlatformIO's env-specific config.
                    if name == "sdkconfig" and not changed and self.profile["framework"] == "espidf":
                        import re
                        match = re.search(r'^CONFIG_IDF_TARGET="([^"]+)"', original.read_text("utf-8"), re.M)
                        if match and match.group(1) == self.target and not (project / "sdkconfig.claw").exists():
                            shutil.copyfile(original, project / "sdkconfig.claw")
                    original.rename(archive / name)
            self.emit("build_output", text="编译后端或板型变化；旧构建已保存在" + str(archive))
        marker.parent.mkdir(parents=True, exist_ok=True)
        if marker.resolve() != marker:
            raise ValueError("PlatformIO构建目录不允许链接")
        marker.write_text(json.dumps(self.profile, sort_keys=True), "utf-8")

    async def build(self):
        started = time.perf_counter()
        self.built = None
        self.last_result = None
        self.cache_path.unlink(missing_ok=True)
        project = self.files.root
        config = project / "platformio.ini"
        if not config.is_file() or config.read_text("utf-8") != project_configuration(self.profile):
            raise ValueError("PlatformIO配置与确认板型不符，请重新应用确认方案")
        validate_libraries((project / "claw-libraries.ini").read_text("utf-8"))
        self.archive_previous_build()
        if self.profile["framework"] == "espidf":
            requirements = bootstrap_requirements(project, Path(self.settings["core_dir"]) / "packages/framework-espidf")
            if requirements:
                current = self.files.read("main/CMakeLists.txt")
                self.files.write("main/CMakeLists.txt", requirements, current["sha256"])
                self.emit("file_changed", path="main/CMakeLists.txt")
        before = self.files.fingerprint()
        env = await self.prepare_environment()
        self.emit("build_start", project=project.name, target=self.target, backend="platformio", board=self.board,
                  framework=self.profile["framework"])
        try:
            result = await run_process([self.settings["python"], "-m", "platformio", "run", "--environment", ENVIRONMENT,
                                       "--jobs", str(self.jobs)], cwd=project, env=env, emit=self.emit,
                                       timeout=self.settings["build_timeout"])
        except TimeoutError as exc:
            self.last_result = {"exit_code": None, "timed_out": True, "backend": "platformio", "board": self.board,
                                "seconds": round(time.perf_counter() - started, 3)}
            self.emit("build_end", **self.last_result)
            raise TimeoutError("PlatformIO编译或依赖下载超过" + str(self.settings["build_timeout"]) +
                               "秒，子进程已终止；已下载的工具链缓存保留") from exc
        result.update(seconds=round(time.perf_counter() - started, 3), backend="platformio", board=self.board,
                      target=self.target, framework=self.profile["framework"])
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
        names = {"diagram.json", "wokwi.toml"}
        names.update(config[k] for k in ("elf", "firmware"))
        # Read historical ESP-IDF artifacts for old requests/tests; new builds always use PlatformIO.
        if config["firmware"].endswith("flasher_args.json"):
            flasher = json.loads((project / config["firmware"]).read_text("utf-8"))
            names.update((Path(config["firmware"]).parent / p).as_posix() for p in flasher["flash_files"].values())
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
        if "inputs" in self.built and self.built["inputs"] != self.compile_fingerprint():
            raise ValueError("编译依赖或配置已变化，请重新编译")
        if self.built["artifacts"] != self.artifact_hashes():
            raise ValueError("编译产物已变化，请重新编译")
        directory = ROOT / ".local/previews" / uuid.uuid4().hex
        directory.mkdir(parents=True)
        request = directory / "request.json"
        outputs = tomllib.loads((self.files.root / "wokwi.toml").read_text("utf-8"))["wokwi"]
        job = {"version": 2 if outputs["firmware"].startswith(".pio/build/") else 1,
               "outputs": outputs, "project_dir": str(self.files.root),
               "hashes": {**self.built.get("inputs", {}), **self.built["sources"], **self.built["artifacts"]}}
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
