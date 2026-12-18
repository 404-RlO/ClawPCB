'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const {elements:e,messages,receive}=require('./panel_fixture.cjs').loadPanel();
const {checkedArtifact,checkedDraft}=require('../integrations/agent-panel/pcb-files');
const {registerPCBPreview}=require('../integrations/agent-panel/pcb-preview');
const board={id:'board-esp32-s3-devkitc-1',kind:'board',name:'S3',pins:['4'],target:'esp32s3',build_backend:'platformio',build:{framework:'espidf'}};
const design={revision:9,phase:'ready',hardware:{board:board.id,parts:[]},hardware_confirmed:true,wiring:{connections:[]},wiring_confirmed:true,messages:[]};
const run='a'.repeat(32),spec={mode:'module',reference_id:'',input_voltage_V:5,output_voltage_V:3.3,target_current_A:0.5,board_width_mm:70,board_height_mm:56,interfaces:'fixture',notes:''};
const latest={run_id:run,status:'completed',effective_status:'completed',current:true,checks_passed:true,artifacts:{pcb_png:{},schematic_png:{},circuit:{},gerbers:{}},commands:[{stage:'netlist',effective_exit_code:0}],warnings:[]};
const overview={event:'followup_state',project:'alpha',design_revision:9,product:{revision:2,state:'candidate',spec,issues:[]},can_save_product:true,capabilities:{},references:[],layers:{},issues:[],pcb:{available:true,issues:[],latest}};
receive({event:'ready',projects:['alpha','beta'],catalog:{items:[board]}});receive({event:'design_state',project:'alpha',design});receive(overview);
const n=messages.length;e.phasePCB.onclick();assert.equal(messages.length,n);assert.equal(e.panelPCB.hidden,false);
assert.equal(e.pcbGenerate.disabled,false);assert.equal(e.pcbDownload.disabled,false);e.pcbGenerate.onclick();assert.equal(messages.at(-1).command,'pcb_generate');assert.equal(messages.at(-1).design_revision,9);assert.equal(messages.at(-1).product_revision,2);
receive({event:'finished',project:'alpha',status:'completed',seconds:1,model_calls:0});
e.pcbShowPCB.onclick();assert.equal(messages.at(-1).key,'pcb_png');assert.equal(messages.at(-1).purpose,'preview');assert.equal(messages.at(-1).run_id,run);
receive({event:'pcb_preview_opened',project:'alpha',run_id:run,current:true,detached:true});assert.match(e.pcbPreviewNote.textContent,/独立电路窗口/);
const note=e.pcbPreviewNote.textContent;
receive({event:'pcb_preview_opened',project:'beta',run_id:run,detached:false});assert.equal(e.pcbPreviewNote.textContent,note);
receive({event:'pcb_preview_opened',project:'alpha',run_id:'b'.repeat(32),detached:false});assert.equal(e.pcbPreviewNote.textContent,note);
receive({event:'pcb_preview_opened',project:'alpha',run_id:run,current:true,detached:false});assert.match(e.pcbPreviewNote.textContent,/标签页/);
receive({event:'pcb_state',project:'alpha',pcb:{available:true,issues:[],latest:{...latest,current:false,effective_status:'stale'}}});assert.equal(e.pcbDownload.disabled,true);assert.equal(e.pcbRecheck.disabled,true);assert.match(e.pcbPreviewNote.textContent,/历史/);
receive({...overview,pcb:{available:false,issues:['Unsupported Nano'],latest:null}});assert.equal(e.pcbGenerate.disabled,true);assert.match(e.pcbEligibility.textContent,/Unsupported/);
const temporary=fs.realpathSync(require('node:os').tmpdir()),root=fs.mkdtempSync(path.join(temporary,'claw2-pcb-'));
try{
  const filename=path.join(root,'.local/pcb-runs/alpha',run,'work/dist/circuits/05-claw2-button-led-module/pcb.png');fs.mkdirSync(path.dirname(filename),{recursive:true});
  const bytes=Buffer.from([137,80,78,71,13,10,26,10,0]);fs.writeFileSync(filename,bytes);
  const artifact={project:'alpha',run_id:run,key:'pcb_png',purpose:'preview',path:filename,bytes:bytes.length,sha256:crypto.createHash('sha256').update(bytes).digest('hex'),current:true};
  assert.equal(checkedArtifact(root,artifact),filename);assert.throws(()=>checkedArtifact(root,{...artifact,path:path.join(root,'secret')}));assert.throws(()=>checkedArtifact(root,{...artifact,project:'../outside'}));assert.throws(()=>checkedArtifact(root,{...artifact,purpose:'download',current:false}));
  fs.writeFileSync(filename,'tampered');assert.throws(()=>checkedArtifact(root,artifact));
  const draft=path.join(root,'.local/pcb-designs/alpha/circuits/05-claw2-button-led-module.circuit.tsx');fs.mkdirSync(path.dirname(draft),{recursive:true});fs.writeFileSync(draft,'fixture');assert.equal(checkedDraft(root,{project:'alpha',path:draft}),draft);assert.throws(()=>checkedDraft(root,{project:'alpha',path:filename}));
}finally{
  if(path.dirname(root)!==temporary||!path.basename(root).startsWith('claw2-pcb-')||fs.realpathSync(root)!==root)throw Error('Unsafe temporary cleanup');
  fs.rmSync(root,{recursive:true,force:true});
}
async function previewDispatch(){
  const calls=[],uri={scheme:'file',fsPath:'verified-batch/pcb.png',toString:()=> 'verified-batch/pcb.png'};
  let supported=true,fail=false;
  const vscode={Uri:{file:()=>uri},window:{registerCustomEditorProvider(id,provider){assert.equal(id,'hardwareClaw2.circuitPreview');assert.equal(typeof provider.openCustomDocument,'function');assert.equal(typeof provider.resolveCustomEditor,'function');return {dispose(){}};}},commands:{
    getCommands:async()=>supported?['workbench.action.moveEditorToNewWindow']:[],
    executeCommand:async(...args)=>{calls.push(args);if(fail&&args[0]==='vscode.openWith')throw Error('Image viewer unavailable');}
  }};
  const viewer=registerPCBPreview(vscode,{subscriptions:[]});
  assert.equal(await viewer.open(uri.fsPath,{}),true);
  assert.equal(calls[0][0],'vscode.openWith');assert.equal(calls[0][1],uri);assert.equal(calls[0][2],'hardwareClaw2.circuitPreview');assert.equal(calls[0][3].preview,false);
  assert.deepEqual(calls[1],['workbench.action.moveEditorToNewWindow',uri],'must target the validated image, not an unrelated active editor');
  calls.length=0;supported=false;assert.equal(await viewer.open(uri.fsPath,{}),false);assert.equal(calls.length,1);
  calls.length=0;supported=true;fail=true;await assert.rejects(()=>viewer.open(uri.fsPath,{}),/unavailable/);assert.equal(calls.length,1,'do not detach an unrelated editor after image opening fails');
  assert.doesNotMatch(fs.readFileSync(path.join(__dirname,'../integrations/agent-panel/media/panel.html'),'utf8'),/<img[^>]+id="pcbPreview"/);
  console.log('PASS: PCB gates, project/batch isolation, artifact integrity, dedicated circuit window dispatch and fallback; fixtures only.');
}
previewDispatch().catch(error=>{console.error(error);process.exitCode=1;});
