import argparse
import asyncio
import json
from .agent import run_task, run_build_task
from .projects import create_project
from .server import serve
from .design import DesignStore
from .specialists import discuss

parser = argparse.ArgumentParser(description="Hardware-CLAW 2 LangChain Agent")
commands = parser.add_subparsers(dest="command", required=True)
commands.add_parser("serve")
create = commands.add_parser("create")
create.add_argument("project")
run = commands.add_parser("run")
run.add_argument("project")
run.add_argument("--no-build", action="store_true")
run.add_argument("--no-preview", action="store_true")
build = commands.add_parser("build")
build.add_argument("project")
build.add_argument("--no-preview", action="store_true")
for name in ("discuss", "device"):
    command = commands.add_parser(name)
    command.add_argument("project")
    command.add_argument("message")
for name in ("design", "confirm-hardware", "confirm-wiring"):
    command = commands.add_parser(name)
    command.add_argument("project")
    if name != "design":
        command.add_argument("--revision", type=int, required=True)
args = parser.parse_args()
if args.command == "create":
    print(json.dumps(create_project(args.project), ensure_ascii=False))
elif args.command == "serve":
    asyncio.run(serve())
elif args.command in {"design", "confirm-hardware", "confirm-wiring"}:
    store = DesignStore(args.project)
    result = store.load() if args.command == "design" else store.confirm_hardware(args.revision) if args.command == "confirm-hardware" else store.confirm_wiring(args.revision)
    print(json.dumps(result, ensure_ascii=False, indent=2))
else:
    def show(event):
        print(json.dumps(event, ensure_ascii=False), flush=True)
    if args.command in {"discuss", "device"}:
        result = asyncio.run(discuss(args.project, args.message, specialist="device" if args.command == "device" else "hardware", sink=show))
    elif args.command == "build":
        result = asyncio.run(run_build_task(args.project, preview=not args.no_preview, sink=show))
    else:
        result = asyncio.run(run_task(args.project, DesignStore(args.project).require_ready()["requirement"], build=not args.no_build, preview=not args.no_preview, sink=show))
    raise SystemExit(0 if result["status"] == "completed" else 1)
