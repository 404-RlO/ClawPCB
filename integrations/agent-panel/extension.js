'use strict';
const vscode = require('vscode');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const {PreviewQueue} = require('./preview-queue');
const {registeredResearchUrl} = require('./research-links');
const {checkedArtifact,checkedDraft} = require('./pcb-files');
const {previewPayload,registerPCBPreview} = require('./pcb-preview');
let backend, panel, output, root, active = false, activeId, generation = 0;
let projects = [], history = [];
let previewQueue;
let pcbPreviewQueue = Promise.resolve();
let circuitViewer;
let contextPath;

function locate(context) {
  const configured = vscode.workspace.getConfiguration('hardwareClaw2').get('projectRoot');
  const candidates = [configured, ...(vscode.workspace.workspaceFolders || []).map(f => f.uri.fsPath)];
  const marker = path.join(context.extensionPath, 'local-root.json');
  if (fs.existsSync(marker)) candidates.push(JSON.parse(fs.readFileSync(marker, 'utf8')).root);
  candidates.push(path.resolve(context.extensionPath, '../..'));
  const found = candidates.find(p => p && fs.existsSync(path.join(p, 'claw2/server.py')));
  if (!found) throw Error('找不到project_claw2，请设置hardwareClaw2.projectRoot');
  return found;
}
function post(event) {
  if (event.projects) projects = event.projects;
  history.push(event);
  if (history.length > 1200) history.shift();
  panel?.webview.postMessage(event);
}
function start(context) {
  if (backend) return;
  root = locate(context);
  const settings = JSON.parse(fs.readFileSync(path.join(root, 'configs/environment.local.json'), 'utf8'));
  const python = path.join(root, '.venv', 'Scripts', 'python.exe');
  if (!fs.existsSync(python)) throw Error('请先运行 scripts/setup.ps1 安装Python依赖');
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/API_KEY|API_TOKEN|ACCESS_TOKEN|CLI_TOKEN|LANGSMITH|LANGCHAIN_TRACING/i.test(k)));
  Object.assign(env, {PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8', LANGSMITH_TRACING: 'false', LANGCHAIN_TRACING_V2: 'false'});
  const currentGeneration = ++generation;
  backend = spawn(python, ['-u', '-m', 'claw2.server'], {cwd: root, env, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe']});
  backend.stdin.on('error', () => output.appendLine('后端输入通道已关闭'));
  readline.createInterface({input: backend.stdout}).on('line', line => {
    if (currentGeneration !== generation) return;
    try {
      const event = JSON.parse(line);
      if (event.event === 'pcb_artifact' || event.event === 'pcb_editable_source') {
        pcbFile(event).catch(error=>post({event:'pcb_action_error',project:event.project,error:error.message}));
        return;
      }
      if (['finished', 'error', 'probe_result'].includes(event.event) && (!event.id || event.id === activeId)) active = false;
      post(event);
      if (event.event === 'preview_ready') preview(event).catch(() => post({event: 'preview_status', status: 'failed', text: 'Wokwi交接失败，请检查工作区与插件'}));
    } catch (_) { output.appendLine('后端返回了无效消息'); }
  });
  backend.stderr.on('data', () => output.appendLine('后端诊断信息已隐藏；如任务失败请查看运行报告。'));
  backend.on('error', () => { if (currentGeneration === generation) {active = false; post({event: 'error', error: 'Python后端无法启动，请运行环境检查'});} });
  backend.on('exit', () => {
    if (currentGeneration === generation) { backend = null; active = false; post({event: 'offline', error: '后端已退出；重新打开Agent页面可启动'}); }
  });
}
function send(command) {
  if (!backend) throw Error('后端未连接，请重新打开Agent页面');
  backend.stdin.write(JSON.stringify({...command, id: command.id || crypto.randomUUID()}) + '\n');
}
async function pcbFile(event){
  if(event.event==='pcb_editable_source'){
    await vscode.window.showTextDocument(vscode.Uri.file(checkedDraft(root,event)));
    post({event:'pcb_edit_ready',project:event.project});return;
  }
  const filename=checkedArtifact(root,event);
  if(event.purpose==='preview'){
    const opening=pcbPreviewQueue.then(async()=>{
      checkedArtifact(root,event);
      const payload=await previewPayload(root,contextPath,event);
      const detached=await circuitViewer.open(filename,payload);
      post({event:'pcb_preview_opened',project:event.project,run_id:event.run_id,key:event.key,current:event.current,detached});
    });
    pcbPreviewQueue=opening.catch(()=>{});
    await opening;
  }else if(event.purpose==='download'){
    const destination=await vscode.window.showSaveDialog({defaultUri:vscode.Uri.file(path.join(root,event.suggested_name))});
    if(destination){checkedArtifact(root,event);await fs.promises.copyFile(filename,destination.fsPath);post({event:'pcb_saved',project:event.project});}
  }else await vscode.window.showTextDocument(vscode.Uri.file(filename));
}
function validatePreview(event) {
  // Backend constructs the request; never accept paths from Webview messages.
  const request = path.resolve(event.request);
  const rel = path.relative(path.join(root, '.local/previews'), request);
  if (!/^[a-f0-9]{32}[\\/]request\.json$/.test(rel)) throw Error('Invalid request path');
  const project = path.resolve(event.project_dir);
  const relative = path.relative(path.join(root, 'workspace'), project);
  if (!/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/.test(relative)) throw Error('Invalid project');
  return {request, project, relative};
}
async function preview(event) {
  const {project, relative} = validatePreview(event);
  // Persist before calling updateWorkspaceFolders: that call can terminate us.
  await previewQueue.save({...event, root});
  if (!(vscode.workspace.workspaceFolders || []).some(f => path.relative(f.uri.fsPath, project) === '')) {
    post({event: 'preview_status', status: 'pending_workspace', text: '正在加入固件工程；VS Code重载后会自动继续打开Wokwi'});
    const folders = vscode.workspace.workspaceFolders || [];
    if (!folders.length || !vscode.workspace.updateWorkspaceFolders(folders.length, 0, {uri: vscode.Uri.file(project), name: relative})) {
      post({event: 'preview_status', status: 'blocked', text: '请把固件工程添加到受信任VS Code工作区再启动Wokwi'});
      return;
    }
    // The folder-change listener or next extension host will resume the queue.
    return;
  }
  await previewQueue.resume();
}
async function dispatchPreview(event) {
  const {request} = validatePreview(event);
  const bridge = vscode.extensions.getExtension('hardware-claw2.wokwi-preview');
  if (!bridge) throw Error('Wokwi bridge missing');
  await bridge.activate();
  await vscode.commands.executeCommand('hardwareClaw2.previewRequest', request);
  const statusFile = path.join(path.dirname(request), 'status.json');
  for (let i = 0; i < 60; i++) {
    if (fs.existsSync(statusFile)) {
      const state = JSON.parse(fs.readFileSync(statusFile, 'utf8'));
      if (!['command_dispatched', 'failed', 'blocked'].includes(state.status)) {
        await new Promise(resolve => setTimeout(resolve, 500));
        continue;
      }
      post({event: 'preview_status', ...state, text: state.status === 'command_dispatched' ? 'Wokwi启动命令已发送；请观察图形并按按钮验收' : state.error?.message});
      return;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  post({event: 'preview_status', status: 'timeout', text: '尚未收到桥接回执，请检查Wokwi许可证提示'});
}
function stop() {
  const process = backend;
  backend = null;
  generation++;
  if (!process) return Promise.resolve();
  process.stdin.end();
  return new Promise(resolve => {
    const timer = setTimeout(() => {
      // Close the entire tree if Python cannot finish cooperative cancellation.
      const killer = spawn('taskkill.exe', ['/PID', String(process.pid), '/T', '/F'], {windowsHide: true, stdio: 'ignore'});
      killer.on('exit', resolve); killer.on('error', resolve);
    }, 3000);
    process.once('exit', () => {clearTimeout(timer);resolve();});
  });
}
exports.activate = context => {
  output = vscode.window.createOutputChannel('Hardware-CLAW 2');
  root = locate(context);
  contextPath = context.extensionPath;
  circuitViewer = registerPCBPreview(vscode,context);
  previewQueue = new PreviewQueue(context.globalState,
    entry => path.relative(root, entry.root || '') === '' && (vscode.workspace.workspaceFolders || [])
      .some(folder => path.relative(folder.uri.fsPath, entry.project_dir) === ''),
    dispatchPreview);
  const resume = () => previewQueue.resume().catch(() => post({event: 'preview_status', status: 'failed', text: 'Wokwi自动续接失败；可点击重新打开Wokwi重试'}));
  context.subscriptions.push(vscode.workspace.onDidChangeWorkspaceFolders(resume));
  resume();
  context.subscriptions.push(output, {dispose: stop}, vscode.commands.registerCommand('hardwareClaw2.open', () => {
    try {
      if (!vscode.workspace.isTrusted) throw Error('请先确认本机工程的工作区信任');
      if (panel) {panel.reveal(); if (!backend) start(context); return;}
      panel = vscode.window.createWebviewPanel('hardwareClaw2', 'Hardware-CLAW 2', vscode.ViewColumn.One, {
        enableScripts: true, retainContextWhenHidden: true, localResourceRoots: [vscode.Uri.joinPath(context.extensionUri, 'media')]
      });
      const script = panel.webview.asWebviewUri(vscode.Uri.joinPath(context.extensionUri, 'media', 'panel.js'));
      const markdown = panel.webview.asWebviewUri(vscode.Uri.joinPath(context.extensionUri, 'media', 'markdown.js'));
      const css = panel.webview.asWebviewUri(vscode.Uri.joinPath(context.extensionUri, 'media', 'panel.css'));
      const nonce = crypto.randomBytes(18).toString('base64');
      panel.webview.html = fs.readFileSync(path.join(context.extensionPath, 'media/panel.html'), 'utf8')
        .replaceAll('{{csp}}', panel.webview.cspSource).replaceAll('{{nonce}}', nonce)
        .replace('{{script}}', script.toString()).replace('{{markdown}}', markdown.toString()).replace('{{css}}', css.toString());
      panel.onDidDispose(() => {panel = undefined;});
      panel.webview.onDidReceiveMessage(async message => {
        try {
          if (message.command === 'ready') {
            panel.webview.postMessage({event: 'restore', history, active, projects});
            return;
          }
          if (message.command === 'openReport') {
            const last = history.findLast(e => e.event === 'finished' && e.report_path);
            if (last) await vscode.window.showTextDocument(vscode.Uri.file(last.report_path));
            return;
          }
          if (message.command === 'probeSnapshot') {
            if (active || !projects.includes(message.project)) throw Error('请先选择工程并等待当前任务结束');
            activeId = crypto.randomUUID(); active = true;
            send({id:activeId,command:'probe_snapshot',project:message.project,revision:message.revision});
            return;
          }
          if (message.command === 'retryPreview') {
            if (active) throw Error('请等待当前任务结束再打开Wokwi');
            send({command: 'retry_preview', project: message.project});
            return;
          }
          if (message.command === 'cancel') {send({command: 'cancel'}); return;}
          if (message.command === 'openResearchSource') {
            if (!projects.includes(message.project)) throw Error('请选择工程');
            const url = registeredResearchUrl(history, message.project, message.url);
            await vscode.env.openExternal(vscode.Uri.parse(url));
            return;
          }
          if (active) throw Error('任务运行中，请先等待或取消');
          if(['pcb_state','pcb_prepare','pcb_artifact','pcb_generate','pcb_recheck'].includes(message.command)){
            if(!projects.includes(message.project))throw Error('请选择工程');
            const draft=path.join(root,'.local/pcb-designs',message.project,'circuits');
            for(const document of vscode.workspace.textDocuments||[]){
              const relative=path.relative(draft,document.uri.fsPath);
              if(document.isDirty&&!relative.startsWith('..')&&!path.isAbsolute(relative)){
                if(message.reset)throw Error('请先保存或撤销未保存的布局源码，再恢复参考');
                if(['pcb_generate','pcb_recheck'].includes(message.command)&&!await document.save())throw Error('布局源码保存失败');
              }
            }
            const payload={command:message.command,project:message.project,design_revision:message.design_revision,product_revision:message.product_revision,
              run_id:message.run_id,key:message.key,purpose:message.purpose,reset:message.reset===true};
            if(['pcb_generate','pcb_recheck'].includes(message.command)){activeId=crypto.randomUUID();active=true;payload.id=activeId;}
            send(payload);return;
          }
          if (message.command === 'importDevice') {
            if (!projects.includes(message.project)) throw Error('请选择工程');
            const chosen = await vscode.window.showOpenDialog({canSelectMany: false, filters: {'器件JSON': ['json']}, title: '选择 .chip.json 器件定义'});
            if (!chosen?.length) return;
            const filename = chosen[0].fsPath;
            if (fs.statSync(filename).size > 65536) throw Error('器件JSON超过64KiB');
            const definition = JSON.parse(fs.readFileSync(filename, 'utf8'));
            const chip_id = path.basename(filename).replace(/\.chip\.json$/i, '').replace(/\.json$/i, '');
            let binary;
            if (message.withBinary) {
              const wasm = await vscode.window.showOpenDialog({canSelectMany: false, filters: {'WASM行为模型': ['wasm']}, title: '选择配套WASM行为模型'});
              if (!wasm?.length) return;
              if (fs.statSync(wasm[0].fsPath).size > 4 * 1024 * 1024) throw Error('WASM超过4MiB');
              binary = fs.readFileSync(wasm[0].fsPath).toString('base64');
            }
            send({command: 'import_device', project: message.project, chip_id, definition, binary});
            return;
          }
          if (message.command === 'openDocs') {
            const url = String(message.url || '');
            if (!/^https:\/\/docs\.wokwi\.com\//.test(url)) throw Error('只允许打开官方Wokwi文档');
            await vscode.env.openExternal(vscode.Uri.parse(url));
            return;
          }
          if (['followup', 'save_product', 'import_s3_evidence'].includes(message.command)) {
            if (!projects.includes(message.project)) throw Error('请选择工程');
            send({command: message.command, project: message.project, spec: message.spec,
              revision: message.revision, design_revision: message.design_revision});
            return;
          }
          if (['design', 'confirm_hardware', 'confirm_wiring', 'edit_hardware', 'edit_wiring'].includes(message.command)) {
            if (!projects.includes(message.project)) throw Error('请选择工程');
            send({command: message.command, project: message.project, revision: message.revision,
              hardware: message.hardware, wiring: message.wiring});
            return;
          }
          if (message.command === 'create') {
            send({command: 'create', project: message.project});
          } else if (['run', 'build', 'discuss', 'device_agent'].includes(message.command)) {
            if (!projects.includes(message.project)) throw Error('请选择已有工程或新建工程');
            if (['discuss', 'device_agent'].includes(message.command) && (typeof message.message !== 'string' || !message.message.trim() || message.message.length > 16000)) throw Error('请填写消息，最多16000字符');
            activeId = crypto.randomUUID(); active = true;
            send({id: activeId, command: message.command, project: message.project, message: message.message,
              build: !!message.build, preview: !!message.preview});
          }
        } catch (error) {post({event: 'error', error: error.message});}
      });
      start(context);
    } catch (error) {vscode.window.showErrorMessage('Hardware-CLAW 2: ' + error.message);}
  }));
};
exports.deactivate = stop;
