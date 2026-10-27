"""Validate, package and install this local plugin through the supported CLI."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.environment import ROOT

PLUGIN = ROOT / 'integrations/codex-plugin/hardware-claw2'


def prepare():
    manifest = json.loads((PLUGIN / 'plugin.json').read_text('utf-8'))
    interface = manifest['extensions']['com.openai']['interface']
    assert len(interface['shortDescription']) <= 30
    assert interface['category'] == 'Developer Tools'
    assert manifest['name'] == PLUGIN.name
    mcp = json.loads((PLUGIN / 'mcp.json').read_text('utf-8'))
    # Compatibility client wiring uses the same actual launcher and identity.
    compatibility = {k: manifest[k] for k in ('name', 'version', 'description', 'author', 'keywords')}
    compatibility.update(interface=interface, skills='./skills/', mcpServers='./.mcp.json', requires_local_executor=True)
    (PLUGIN / '.codex-plugin').mkdir(exist_ok=True)
    (PLUGIN / '.codex-plugin/plugin.json').write_text(json.dumps(compatibility, ensure_ascii=False, indent=2), 'utf-8')
    legacy_mcp = {'mcpServers': mcp['mcpServers']}
    (PLUGIN / '.mcp.json').write_text(json.dumps(legacy_mcp, indent=2), 'utf-8')
    for name in ('logo', 'composerIcon'):
        assert (PLUGIN / interface[name]).is_file()
    import yaml
    skill = PLUGIN / 'skills/hardware-workflow/SKILL.md'
    front = yaml.safe_load(skill.read_text('utf-8').split('---', 2)[1])
    assert front['name'] == skill.parent.name and front['description']
    yaml.safe_load((skill.parent / 'agents/openai.yaml').read_text('utf-8'))
    for file in PLUGIN.rglob('*'):
        assert not file.is_symlink()
        if file.suffix == '.json':
            json.loads(file.read_text('utf-8'))
    archive = ROOT / '.local/hardware-claw2-codex-plugin.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
        for file in PLUGIN.rglob('*'):
            if file.is_file() and '__pycache__' not in file.parts:
                assert file.suffix not in {'.dpapi', '.log', '.pyc'}
                bundle.write(file, file.relative_to(PLUGIN).as_posix())
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.testzip() is None and 'plugin.json' in bundle.namelist()
        assert 'server/launch.py' in bundle.namelist() and 'mcp.json' in bundle.namelist()
        assert not any(name.startswith('/') or '..' in Path(name).parts for name in bundle.namelist())
    # This locator is machine-local and intentionally excluded from the archive.
    locator = Path.home() / '.codex/hardware-claw2-location.json'
    locator.parent.mkdir(exist_ok=True)
    locator.write_text(json.dumps({'root': str(ROOT)}, indent=2), 'utf-8')
    marketplace = ROOT / '.agents/plugins/marketplace.json'
    marketplace.parent.mkdir(parents=True, exist_ok=True)
    if marketplace.exists():
        document = json.loads(marketplace.read_text('utf-8'))
    else:
        document = {'name': 'hardware-claw-local', 'interface': {'displayName': 'Hardware-CLAW Local'}, 'plugins': []}
    entry = {'name': manifest['name'], 'source': {'source': 'local', 'path': './integrations/codex-plugin/hardware-claw2'},
             'policy': {'installation': 'AVAILABLE', 'authentication': 'ON_USE'}, 'category': 'Developer Tools'}
    document['plugins'] = [item for item in document['plugins'] if item['name'] != manifest['name']] + [entry]
    marketplace.write_text(json.dumps(document, ensure_ascii=False, indent=2), 'utf-8')
    return archive, document['name']


def main():
    archive, marketplace = prepare()
    if '--package-only' not in sys.argv:
        codex = shutil.which('codex')
        if not codex:
            raise RuntimeError('找不到Codex CLI，已保留插件源和包')
        options = {'cwd': ROOT, 'capture_output': True, 'text': True, 'encoding': 'utf-8', 'timeout': 60}
        for args in (['plugin', 'marketplace', 'add', str(ROOT), '--json'], ['plugin', 'add', 'hardware-claw2@' + marketplace, '--json']):
            result = subprocess.run([codex, *args], **options)
            print(result.stdout or result.stderr)
            if result.returncode:
                raise SystemExit(result.returncode)
    print(json.dumps({'archive': str(archive), 'plugin': 'hardware-claw2@' + marketplace}, ensure_ascii=False))


if __name__ == '__main__':
    main()
