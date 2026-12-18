'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {spawn} = require('node:child_process');
const {checkedArtifact} = require('./pcb-files');
const VIEW = 'hardwareClaw2.circuitPreview';

function renderVector(bun, helper, source, kind, renderer) {
  return new Promise((resolve, reject) => {
    const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/KEY|TOKEN|SECRET|PASSWORD|LANGSMITH|LANGCHAIN/i.test(k)));
    const child = spawn(bun, [helper, source.path, source.sha256, kind, renderer],
      {cwd: path.dirname(renderer), env, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore']});
    let size = 0, chunks = [], settled = false;
    const finish = (error, result) => {
      if (settled) return; settled = true; clearTimeout(timer);
      error ? reject(error) : resolve(result);
    };
    const timer = setTimeout(() => {child.kill(); finish(Error('矢量渲染超时'));}, 15000);
    child.stdout.on('data', data => {
      size += data.length;
      if (size > 8 * 1024 * 1024) {child.kill(); finish(Error('矢量预览过大'));}
      else chunks.push(data);
    });
    child.on('error', () => finish(Error('矢量渲染器不可用')));
    child.on('close', code => finish(code === 0 ? null : Error('矢量渲染未完成'), Buffer.concat(chunks).toString('utf8')));
  });
}

async function previewPayload(root, extensionPath, event) {
  const filename = checkedArtifact(root, event), kind = event.key === 'pcb_png' ? 'pcb' : 'schematic';
  if (!['pcb_png', 'schematic_png'].includes(event.key) || event.purpose !== 'preview') throw Error('无效的预览请求');
  let svg, fallback = '';
  const source = event.vector_source;
  try {
    if (!source || source.project !== event.project || source.run_id !== event.run_id || source.key !== 'circuit' || source.purpose !== 'open') throw Error('旧批次缺少已核对的电路数据');
    checkedArtifact(root, source);
    const p3 = path.resolve(root, '../project_claw3');
    svg = await renderVector(path.join(p3, '.tools/bun/bun-windows-x64-baseline/bun.exe'),
      path.join(extensionPath, 'render-preview.js'), source, kind, path.join(p3, 'node_modules/circuit-to-svg/dist/index.js'));
    checkedArtifact(root, source);
    if (!/^\s*<svg[\s>]/.test(svg)) throw Error('矢量渲染结果无效');
  } catch (error) {svg = undefined;fallback = error.message;}
  checkedArtifact(root, event);
  return {kind, svg, png: svg ? undefined : fs.readFileSync(filename).toString('base64'),
    title: `${event.project} · ${kind === 'pcb' ? 'PCB' : '原理图'} · ${event.run_id.slice(0, 8)}`,
    current: event.current, fallback};
}

function registerPCBPreview(vscode, context) {
  const entries = new Map(), views = new Map();
  const provider = {
    async openCustomDocument(uri) {
      return {uri, dispose() {entries.delete(uri.toString());}};
    },
    async resolveCustomEditor(document, panel) {
      const media = vscode.Uri.joinPath(context.extensionUri, 'media');
      panel.webview.options = {enableScripts: true, localResourceRoots: [media]};
      const nonce = crypto.randomBytes(18).toString('base64');
      const resource = name => panel.webview.asWebviewUri(vscode.Uri.joinPath(media, name)).toString();
      panel.webview.html = fs.readFileSync(path.join(context.extensionPath, 'media/circuit-preview.html'), 'utf8')
        .replaceAll('{{csp}}', panel.webview.cspSource).replaceAll('{{nonce}}', nonce)
        .replace('{{css}}', resource('circuit-preview.css')).replace('{{math}}', resource('preview-math.js'))
        .replace('{{svg}}', resource('preview-svg.js')).replace('{{script}}', resource('circuit-preview.js'));
      const key=document.uri.toString();views.set(key,panel);
      panel.title = entries.get(key)?.title || '电路预览';
      const listener = panel.webview.onDidReceiveMessage(message => {
        const entry=entries.get(key);
        if (message.command === 'ready') panel.webview.postMessage(entry ? {event: 'preview', ...entry}
          : {event: 'error', error: '请从PCB阶段重新点击预览，读取当前已核对的批次。'});
      });
      panel.onDidDispose(() => {if(views.get(key)===panel)views.delete(key);listener.dispose();});
    }
  };
  context.subscriptions.push(vscode.window.registerCustomEditorProvider(VIEW, provider, {webviewOptions: {retainContextWhenHidden: true}}));
  return {
    async open(filename, payload) {
      const uri = vscode.Uri.file(filename);
      const existing=views.get(uri.toString());
      entries.set(uri.toString(), payload);
      const commands = await vscode.commands.getCommands(true);
      await vscode.commands.executeCommand('vscode.openWith', uri, VIEW, {preview: false, preserveFocus: false});
      if(existing)existing.webview.postMessage({event:'preview',...payload});
      if (!commands.includes('workbench.action.moveEditorToNewWindow')) return false;
      await vscode.commands.executeCommand('workbench.action.moveEditorToNewWindow', uri);
      return true;
    }
  };
}
module.exports = {previewPayload, registerPCBPreview, renderVector};
