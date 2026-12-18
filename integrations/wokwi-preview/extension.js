'use strict';
const vscode = require('vscode');
const fs = require('node:fs/promises');
const path = require('node:path');
const crypto = require('node:crypto');

const same = (a, b) => path.relative(a, b) === '';
const inside = (root, candidate) => {
  const rel = path.relative(root, candidate);
  return rel !== '' && rel !== '..' && !rel.startsWith('..' + path.sep) && !path.isAbsolute(rel);
};
async function handleUri(uri) {
  let statusPath;
  let stage = 'request_location';
  const record = async (status, error = null) => {
    if (!statusPath) return;
    try { if ((await fs.lstat(statusPath)).isSymbolicLink()) throw Error('Unsafe status file'); }
    catch (e) { if (e.code !== 'ENOENT') throw e; }
    const temporary = statusPath + '.' + crypto.randomUUID() + '.tmp';
    await fs.writeFile(temporary, JSON.stringify({status, stage, error, time: new Date().toISOString()}, null, 2), {flag: 'wx'});
    await fs.rename(temporary, statusPath);
  };
  try {
    if (uri.path !== '/start') throw Error('Unsupported preview action');
    const value = new URLSearchParams(uri.query).get('request');
    if (!value || !path.isAbsolute(value)) throw Error('Expected absolute preview request path');
    const request = path.resolve(value), directory = path.dirname(request);
    if (path.basename(request) !== 'request.json' || path.basename(path.dirname(directory)) !== 'previews' ||
        !/^[a-f0-9]{32}$/.test(path.basename(directory)) || !same(await fs.realpath(directory), directory) ||
        (await fs.lstat(request)).isSymbolicLink()) throw Error('Invalid preview request location');
    if ((await fs.stat(request)).size > 1024 * 1024) throw Error('Preview request too large');
    statusPath = path.join(directory, 'status.json');
    stage = 'validate_request';
    const job = JSON.parse(await fs.readFile(request, 'utf8'));
    if (![1, 2].includes(job.version) || !path.isAbsolute(job.project_dir || '')) throw Error('Invalid preview request');
    const project = await fs.realpath(job.project_dir);
    stage = 'workspace';
    if (!(vscode.workspace.workspaceFolders || []).some(f => same(f.uri.fsPath, project))) {
      await record('blocked', {kind: 'wrong_workspace', message: 'Open the selected firmware folder and retry preview.'});
      return;
    }
    if (!vscode.workspace.isTrusted) {
      await record('blocked', {kind: 'workspace_not_trusted', message: 'Confirm workspace trust in VS Code and retry.'});
      return;
    }
    if (job.design) {
      const designFile = path.join(path.dirname(path.dirname(project)), '.local/designs', path.basename(project), 'state.json');
      const design = JSON.parse(await fs.readFile(designFile, 'utf8'));
      if (design.phase !== 'ready' || !design.hardware_confirmed || !design.wiring_confirmed ||
          design.applied?.plan_hash !== job.design.plan_hash) {
        await record('blocked', {kind: 'design_not_confirmed', message: '硬件或接线方案已变化，请重新确认并编译。'});
        return;
      }
    }
    stage = 'verify_hashes';
    if (!job.hashes || !job.hashes['diagram.json'] || !job.hashes['wokwi.toml'] ||
        Object.keys(job.hashes).length > 1000) throw Error('Missing verified inputs');
    if (job.version === 1) {
      if (!job.hashes['build/flasher_args.json']) throw Error('Missing historical firmware input');
    } else {
      const config = await fs.readFile(path.join(project, 'wokwi.toml'), 'utf8');
      for (const key of ['firmware', 'elf']) {
        const name = job.outputs?.[key];
        if (typeof name !== 'string' || !/^\.pio\/build\/claw\/firmware(?:\.merged)?\.(?:bin|hex|uf2|elf)$/.test(name) ||
            !job.hashes[name]) throw Error('Missing verified PlatformIO output');
        const match = config.match(new RegExp('^' + key + '\\s*=\\s*["\x27]([^"\x27]+)["\x27]\\s*$', 'm'));
        if (!match || match[1] !== name) throw Error('Wokwi output does not match verified firmware');
      }
    }
    for (const [relative, expected] of Object.entries(job.hashes)) {
      if (path.isAbsolute(relative) || !/^[a-f0-9]{64}$/.test(expected)) throw Error('Invalid input hash');
      const candidate = path.resolve(project, relative);
      if (!inside(project, candidate) || !inside(project, await fs.realpath(candidate))) throw Error('Input outside firmware folder');
      const actual = crypto.createHash('sha256').update(await fs.readFile(candidate)).digest('hex');
      if (actual !== expected) throw Error('Firmware or source changed; rebuild and retry preview');
    }
    stage = 'activate_wokwi';
    await record('preparing');
    const extension = vscode.extensions.getExtension('Wokwi.wokwi-vscode');
    if (!extension) throw Error('Official Wokwi extension is missing');
    await extension.activate();
    stage = 'select_config';
    const selection = await vscode.commands.executeCommand('wokwi-vscode.selectConfigFile', vscode.Uri.file(path.join(project, 'wokwi.toml')));
    if (!selection || !selection.result) throw Error('Could not select verified Wokwi configuration');
    // Wokwi 4.1.0 dispatches asynchronously; this acknowledgement is not proof of simulation.
    stage = 'dispatch_start';
    await vscode.commands.executeCommand('wokwi-vscode.start');
    await record('command_dispatched');
    vscode.window.showInformationMessage('Hardware-CLAW 2: Wokwi start requested. Complete any license prompt and observe the simulator.');
  } catch (error) {
    const messages = {
      request_location: '预览请求路径无效', validate_request: '预览请求格式无效', workspace: '固件工作区检查失败',
      verify_hashes: '源码或固件校验失败，请重新编译', activate_wokwi: '官方Wokwi插件激活被中断或失败，请重试',
      select_config: 'Wokwi配置选择失败，请检查wokwi.toml', dispatch_start: 'Wokwi启动命令执行失败'
    };
    await record('failed', {kind: 'preview_failed', stage, error_type: error?.name || 'Error', message: messages[stage]});
    vscode.window.showErrorMessage('Hardware-CLAW 2: preview could not start. Check the selected project and preview status.');
  }
}
exports.activate = context => context.subscriptions.push(
  vscode.window.registerUriHandler({handleUri}),
  vscode.commands.registerCommand('hardwareClaw2.previewRequest', request => handleUri(
    vscode.Uri.parse('vscode://hardware-claw2.wokwi-preview/start?request=' + encodeURIComponent(request))
  ))
);
