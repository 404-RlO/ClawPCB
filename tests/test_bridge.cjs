'use strict';
// Protocol test only: VS Code/Wokwi APIs are explicit test doubles.
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs/promises');
const path = require('node:path');
const vm = require('node:vm');

async function main() {
  const temporary = await fs.realpath(require('node:os').tmpdir());
  const root = await fs.mkdtemp(path.join(temporary, 'claw2-bridge-'));
  try {
    await runChecks(root);
  } finally {
    if (path.dirname(root) !== temporary || !/^claw2-bridge-[a-zA-Z0-9]+$/.test(path.basename(root)) ||
        await fs.realpath(root) !== root) throw Error('Unsafe temporary cleanup path');
    await fs.rm(root, {recursive: true, force: true});
  }
}

async function runChecks(root) {
  const project = path.join(root, 'workspace', 'firmware');
  const preview = path.join(root, 'previews', crypto.randomBytes(16).toString('hex'));
  await fs.mkdir(path.join(project, 'build'), {recursive: true});
  await fs.mkdir(preview, {recursive: true});
  const files = {'diagram.json':'{}', 'wokwi.toml':'[wokwi]', 'build/flasher_args.json':'{}', 'build/app.bin':'firmware'};
  const hashes = {};
  for (const [name, value] of Object.entries(files)) {
    await fs.writeFile(path.join(project, name), value);
    hashes[name] = crypto.createHash('sha256').update(value).digest('hex');
  }
  const request = path.join(preview, 'request.json');
  await fs.writeFile(request, JSON.stringify({version:1,project_dir:project,hashes}));
  let handler;
  const calls = [];
  const vscode = {
    workspace:{isTrusted:true,workspaceFolders:[{uri:{fsPath:project}}]},
    Uri:{file:fsPath=>({fsPath})},
    window:{registerUriHandler:value=>{handler=value;return {dispose(){}};},showInformationMessage(){},showErrorMessage(){}},
    commands:{registerCommand:()=>({dispose(){}}),executeCommand:async(name)=>{calls.push(name);return {result:true};}},
    extensions:{getExtension:()=>({activate:async()=>{}})}
  };
  const exports = {};
  const source = await fs.readFile(path.resolve(__dirname, '../integrations/wokwi-preview/extension.js'), 'utf8');
  vm.runInNewContext(source, {exports,require:name=>name==='vscode'?vscode:require(name),URLSearchParams});
  exports.activate({subscriptions:[]});
  const uri = {path:'/start',query:'request='+encodeURIComponent(request)};
  await handler.handleUri(uri);
  let status = JSON.parse(await fs.readFile(path.join(preview, 'status.json'), 'utf8'));
  assert.equal(status.status,'command_dispatched');
  assert.deepEqual(calls,['wokwi-vscode.selectConfigFile','wokwi-vscode.start']);
  calls.length=0;
  const designFile=path.join(root,'.local/designs/firmware/state.json');
  await fs.mkdir(path.dirname(designFile),{recursive:true});
  const job={version:1,project_dir:project,hashes,design:{plan_hash:'test-plan'}};
  await fs.writeFile(request,JSON.stringify(job));
  await fs.writeFile(designFile,JSON.stringify({phase:'hardware',hardware_confirmed:false,wiring_confirmed:false}));
  await handler.handleUri(uri);
  status=JSON.parse(await fs.readFile(path.join(preview,'status.json'),'utf8'));
  assert.equal(status.status,'blocked');assert.equal(status.error.kind,'design_not_confirmed');assert.equal(calls.length,0);
  await fs.writeFile(designFile,JSON.stringify({phase:'ready',hardware_confirmed:true,wiring_confirmed:true,applied:{plan_hash:'test-plan'}}));
  await handler.handleUri(uri);
  status=JSON.parse(await fs.readFile(path.join(preview,'status.json'),'utf8'));
  assert.equal(status.status,'command_dispatched');assert.equal(calls.length,2);
  calls.length=0;
  // New requests must verify both generic PlatformIO artifacts and their Wokwi paths.
  await fs.mkdir(path.join(project,'.pio/build/claw'),{recursive:true});
  const modernHashes={'diagram.json':hashes['diagram.json']};
  const elf='.pio/build/claw/firmware.elf';
  await fs.writeFile(path.join(project,elf),'elf');
  modernHashes[elf]=crypto.createHash('sha256').update('elf').digest('hex');
  for(const extension of ['hex','bin','uf2','merged.bin']) {
    const firmware='.pio/build/claw/firmware.'+extension;
    const config='[wokwi]\nversion=1\nfirmware="'+firmware+'"\nelf="'+elf+'"\n';
    await fs.writeFile(path.join(project,firmware),'binary');
    await fs.writeFile(path.join(project,'wokwi.toml'),config);
    const checked={...modernHashes,[firmware]:crypto.createHash('sha256').update('binary').digest('hex'),
      'wokwi.toml':crypto.createHash('sha256').update(config).digest('hex')};
    const modern={version:2,project_dir:project,hashes:checked,outputs:{firmware,elf}};
    await fs.writeFile(request,JSON.stringify(modern));
    await handler.handleUri(uri);
    status=JSON.parse(await fs.readFile(path.join(preview,'status.json'),'utf8'));
    assert.equal(status.status,'command_dispatched');
    calls.length=0;
    delete checked[firmware];
    await fs.writeFile(request,JSON.stringify(modern));
    await handler.handleUri(uri);
    status=JSON.parse(await fs.readFile(path.join(preview,'status.json'),'utf8'));
    assert.equal(status.status,'failed');assert.equal(calls.length,0);
  }
  await fs.writeFile(path.join(project,'wokwi.toml'),files['wokwi.toml']);
  await fs.writeFile(request,JSON.stringify(job));
  await fs.writeFile(path.join(project,'build/app.bin'),'tampered');
  await handler.handleUri(uri);
  status=JSON.parse(await fs.readFile(path.join(preview,'status.json'),'utf8'));
  assert.equal(status.status,'failed');assert.equal(calls.length,0);
  vscode.workspace.workspaceFolders=[];
  await handler.handleUri(uri);
  status=JSON.parse(await fs.readFile(path.join(preview,'status.json'),'utf8'));
  assert.equal(status.status,'blocked');assert.equal(status.error.kind,'wrong_workspace');
  console.log('13 bridge protocol checks passed (test doubles; no real simulation).');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
