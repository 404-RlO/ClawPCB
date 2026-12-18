"""Real installed-launcher/MCP/build/preview smoke. Never invent confirmations."""
import argparse
import asyncio
import json
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from scripts.environment import ROOT


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--output', type=Path, help='Separate result path; preserve historical smoke records')
    args = parser.parse_args()
    manifest = json.loads((ROOT / 'integrations/codex-plugin/hardware-claw2/plugin.json').read_text('utf-8'))
    installed = Path.home() / '.codex/plugins/cache/hardware-claw-local/hardware-claw2' / manifest['version']
    configuration = json.loads((installed / 'mcp.json').read_text('utf-8'))['mcpServers']['hardware_claw']
    params = StdioServerParameters(command=shutil.which(configuration['command']),
        args=[arg.replace('${PLUGIN_ROOT}', str(installed)) for arg in configuration['args']],
        cwd=str(installed))
    record = {'installed_path': str(installed), 'version': manifest['version'], 'human_confirmation_tested': False}
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            record['tools'] = [tool.name for tool in tools.tools]
            async def call(name, arguments):
                result = await session.call_tool(name, arguments)
                if result.isError:
                    raise ValueError(str(result.content))
                return json.loads(result.content[0].text)
            record['health'] = await call('claw_environment', {})
            if args.project:
                record['project'] = args.project
                started = time.perf_counter()
                job = await call('claw_start', {'project': args.project, 'task': 'build', 'preview': args.preview})
                while True:
                    status = await call('claw_job', {'job_id': job['job_id'], 'wait_seconds': 20})
                    print(json.dumps({'job_id': job['job_id'], 'status': status['status'], 'last_event': status.get('events', [])[-1:]}, ensure_ascii=False), flush=True)
                    if status['status'] != 'running':
                        break
                record.update(job=status, seconds=round(time.perf_counter() - started, 3))
                record['status'] = status['status']
            else:
                record['status'] = 'health_passed'
    destination = args.output or ROOT / '.local/plugin-smoke.json'
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(record, ensure_ascii=False, indent=2), 'utf-8')
    print(json.dumps({'status': record['status'], 'tools': len(record['tools']), 'record': str(destination)}, ensure_ascii=False))
    return 0 if record['status'] in {'completed', 'health_passed'} else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
