'use strict';
const api=acquireVsCodeApi();
const $=id=>document.getElementById(id);
const stageElements={hardware:['phaseHardware','panelHardware'],wiring:['phaseWiring','panelWiring'],firmware:['phaseCode','panelCode'],validation:['phaseValidation','panelValidation'],product:['phaseProduct','panelProduct'],pcb:['phasePCB','panelPCB']};
const stagePreferences=Object.create(null);
for(const [project,stage] of Object.entries(api.getState?.()?.stagePreferences||{})){
  if(/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/.test(project)&&Object.hasOwn(stageElements,stage))stagePreferences[project]=stage;
}
let activeStage='hardware';
let liveAnswerText='';
let outputProject=null;
const taskOutputEvents=new Set(['started','model_start','model_progress','text_delta','model_end','tool_start','file_changed','environment_start','environment_end','build_start','build_output','build_end','build_reused','preview_ready','preview_status','research_progress','research_sources','finished']);
function selectStage(stage,manual=false,focus=false){
  if(!Object.hasOwn(stageElements,stage))return;
  activeStage=stage;
  for(const [key,[tab,panel]] of Object.entries(stageElements)){
    const selected=key===stage;$(tab).className=selected?'active':'';$(tab).setAttribute('aria-selected',String(selected));$(tab).tabIndex=selected?0:-1;$(panel).hidden=!selected;
  }
  if(manual&&$('project').value){stagePreferences[$('project').value]=stage;api.setState?.({stagePreferences:Object.fromEntries(Object.entries(stagePreferences).slice(-50))});}
  if(focus)$(stageElements[stage][0]).focus();
}
function updateStages(){
  const preferred=stagePreferences[$('project').value],current=({hardware:'hardware',wiring:'wiring',ready:'firmware'})[design?.phase]||'hardware';
  selectStage(preferred||current);
  $('badgeHardware').textContent=hardwareDirty?'未保存':design?.hardware_confirmed?'已确认':design?.hardware?'待确认':'待选择';
  $('badgeWiring').textContent=wiringDirty?'未保存':design?.wiring_confirmed?'已确认':design?.wiring?'待确认':'未生成';
  $('badgeCode').textContent=followup?.layers.firmware_build?.state==='passed'?'构建匹配':followup?.layers.firmware_build?.state==='stale'?'需复核':'待构建';
  const layers=Object.values(followup?.layers||{});$('badgeValidation').textContent=layers.length?layers.filter(l=>l.state==='passed').length+'/'+layers.length+' 层有通过证据':'未读取';
  $('badgeProduct').textContent=productDirty?'未保存':({candidate:'候选',stale:'需复核'})[followup?.product.state]||'未创建';
  $('badgePCB').textContent=({completed:'所选检查通过',failed:'检查失败',cancelled:'已取消',stale:'需重跑',running:'生成中'})[pcbState?.latest?.effective_status]||'未生成';
}
function chatAtBottom(){const node=$('chatScroll');return node.scrollHeight-node.scrollTop-node.clientHeight<90;}
function scrollChat(pinned){if(pinned)$('chatScroll').scrollTop=$('chatScroll').scrollHeight;}
let busy=false,ready=false,clock,startTime,design=null,hardwareDraft=null,hardwareDirty=false,wiringDirty=false;
let publicCatalog=[],customCatalog=[];
let followup=null,followupPending=false,productDirty=false,draftProductRevision=0,draftDesignRevision=null;
let pcbState=null;
const productFields=['productMode','productReference','productInput','productOutput','productCurrent','productWidth','productHeight','productInterfaces','productNotes'];
const productNumbers={input_voltage_V:'productInput',output_voltage_V:'productOutput',target_current_A:'productCurrent',board_width_mm:'productWidth',board_height_mm:'productHeight'};
const stageNames={firmware_build:'固件构建',firmware_behavior:'固件行为',reference_review:'参考电路审查',local_analog:'局部模拟',pcb_checks:'PCB检查',native_drc:'原生DRC',factory_dfm:'工厂DFM',physical_board:'实物验收',whole_board_analog:'整板模拟'};
const stateNames={passed:'已有范围内通过',stale:'已失效，需复核',not_executed:'尚无绑定验收记录',not_verified:'未验证',not_modelled:'缺少完整模型'};
const labels={list_files:'列出工程文件',read_file:'读取文件',write_file:'写入文件',build_firmware:'编译固件',search_catalog:'查询器件目录',get_device:'核对器件和引脚',propose_hardware:'提出硬件方案',propose_wiring:'提出接线方案',save_device_json:'保存自定义器件JSON',web_search:'联网搜索资料',web_read_url:'读取公开网页'};
const clone=value=>JSON.parse(JSON.stringify(value));
function send(command,data={}){api.postMessage({command,project:$('project').value,...data});}
function notice(text,error=false){$('notice').textContent=text;$('notice').className=error?'error':'';}
function clearResearch(){$('researchSources').replaceChildren();$('researchPanel').hidden=true;$('researchPanel').open=false;$('researchCount').textContent='0';$('researchStatus').textContent='';}
function renderResearchSources(sources){
  const project=$('project').value;$('researchSources').replaceChildren();
  for(const source of (sources||[]).slice(0,30)){
    if(typeof source.url!=='string')continue;
    const row=document.createElement('div'),button=document.createElement('button'),url=document.createElement('small');row.className='research-source';
    button.textContent=(source.title||source.url)+' ↗';url.textContent=source.url;button.onclick=()=>send('openResearchSource',{project,url:source.url});row.append(button,url);$('researchSources').append(row);
  }
  const count=$('researchSources').children.length;$('researchCount').textContent=String(count);$('researchPanel').hidden=!count;
}
function updateGates(){
  const available=ready&&!busy&&!followupPending&&!!$('project').value;
  for(const id of ['create','project','projectName'])$(id).disabled=busy||followupPending;
  const approved=available&&design?.phase==='ready'&&!hardwareDirty&&!wiringDirty;
  $('probeBox').hidden=design?.hardware?.board!=='board-stm32-bluepill';
  $('probeSnapshot').disabled=!approved||$('probeBox').hidden;
  if(!design||hardwareDirty||wiringDirty)$('probeOutput').textContent='';
  for(const id of ['run','buildOnly','retryPreview']) $(id).disabled=!approved;
  $('confirmHardware').disabled=!available||!design?.hardware||design.hardware_confirmed||hardwareDirty;
  $('confirmWiring').disabled=!available||!design?.hardware_confirmed||!design?.wiring||design.wiring_confirmed||hardwareDirty||wiringDirty;
  $('proposeWiring').disabled=!available||!design?.hardware_confirmed||hardwareDirty;
  $('saveHardware').disabled=!available||!hardwareDirty;
  $('saveWiring').disabled=!available||!wiringDirty||!design?.hardware_confirmed;
  $('discuss').disabled=!available;
  for(const id of ['deviceAgent','importDevice','importDeviceWasm']) $(id).disabled=!available;
  $('confirmHardware').textContent=design?.hardware_confirmed&&!hardwareDirty?'硬件已确认':'确认这些硬件';
  $('confirmWiring').textContent=design?.wiring_confirmed&&!wiringDirty?'接线已确认':'确认接线，进入代码';
  $('gateHint').textContent=approved?'已完成两次确认。代码将严格使用上面的板型与接线。':'请先讨论并确认硬件、接线。更改方案会使旧确认失效。';
  const phase=design?.phase||'hardware';
  $('phaseStatus').textContent=phase==='ready'?'硬件与接线已确认，可进入代码':phase==='wiring'?'硬件已确认，请核对逐条接线':'先描述需求，与Agent选择器件';
  $('hardwareNote').textContent=hardwareDirty?'清单已编辑，请先保存修改，再确认。':design?.hardware_confirmed?'硬件已确认；修改会清除接线确认。':'这是候选方案，确认按钮只能由你操作。';
  const followupAvailable=available&&!followupPending;
  $('refreshValidation').disabled=!followupAvailable;
  $('importS3Evidence').hidden=!followup?.can_import_existing_s3;
  $('importS3Evidence').disabled=!followupAvailable||!followup?.can_import_existing_s3||hardwareDirty||wiringDirty;
  $('saveProduct').disabled=!followupAvailable||!followup?.can_save_product||!productDirty||hardwareDirty||wiringDirty||draftDesignRevision!==design?.revision;
  $('reloadProduct').disabled=!followupAvailable||!followup;
  $('useS3Reference').disabled=!followupAvailable||!followup?.can_save_product||design?.hardware?.board!=='board-esp32-s3-devkitc-1'||!followup?.references.some(r=>r.id==='s3-module-button-led-v1');
  for(const id of productFields)$(id).disabled=!followupAvailable||!followup?.can_save_product||hardwareDirty||wiringDirty;
  if(hardwareDirty||wiringDirty)$('validationSummary').textContent='硬件或接线有未保存修改；下方证据只对应已保存方案。';
  const pcbAvailable=available&&pcbState?.available&&design?.phase==='ready'&&!hardwareDirty&&!wiringDirty&&!productDirty;
  for(const id of ['pcbEdit','pcbReset','pcbGenerate'])$(id).disabled=!pcbAvailable;
  $('pcbRefresh').disabled=!available;
  $('pcbHistory').disabled=!available||!(pcbState?.history?.length);
  const latest=pcbState?.latest;
  $('pcbRecheck').disabled=!pcbAvailable||!latest?.current||!latest?.artifacts?.circuit;
  $('pcbReport').disabled=!available||!latest;
  $('pcbShowPCB').disabled=!available||!latest?.artifacts?.pcb_png;
  $('pcbShowSchematic').disabled=!available||!latest?.artifacts?.schematic_png;
  $('pcbDownload').disabled=!pcbAvailable||latest?.effective_status!=='completed'||!latest?.checks_passed;
  $('pcbExportType').disabled=$('pcbDownload').disabled;
  updateStages();
}
function setBusy(value){
  busy=value;
  for(const id of ['create','project','projectName','prompt','boardSelect','deviceSpec','build','preview']) $(id).disabled=value;
  $('cancel').disabled=!value;
  if(!value){clearInterval(clock);$('timer').textContent='等待需求';$('preview').disabled=!$('build').checked;}
  updateGates();
}
function reset(){
  clearResearch();
  $('steps').replaceChildren();liveAnswerText='';$('answer').textContent='';$('answer').className='answer';$('liveAnswer').hidden=true;$('logs').textContent='';notice('');$('empty').hidden=true;
  $('calls').textContent='—';$('tokens').textContent='—';startTime=Date.now();clearInterval(clock);
  clock=setInterval(()=>{$('duration').textContent=((Date.now()-startTime)/1000).toFixed(0)+' s';},1000);
}
function step(text,elapsed){
  $('empty').hidden=true;const li=document.createElement('li'),time=document.createElement('time');li.textContent=text;
  time.textContent=elapsed?elapsed.toFixed(1)+'s':'';li.append(time);$('steps').append(li);
  if($('steps').children.length>100)$('steps').firstChild.remove();$('steps').scrollTop=$('steps').scrollHeight;
  $('taskLatest').textContent=text;
}
function updateProjects(values,selected){
  const chosen=selected||$('project').value;$('project').replaceChildren();
  for(const name of values||[]){const option=document.createElement('option');option.value=name;option.textContent=name;$('project').append(option);}
  if(values?.includes(chosen))$('project').value=chosen;
}
function entry(id){return [...publicCatalog,...customCatalog].find(item=>item.id===id);}
function renderParts(){
  $('partsList').replaceChildren();
  for(const [index,part] of (hardwareDraft?.parts||[]).entries()){
    const row=document.createElement('div');row.className='part-row';
    const text=document.createElement('div'),small=document.createElement('small');const definition=entry(part.type);
    text.textContent=(definition?.name||part.type)+' · '+part.id;
    small.textContent=part.type+' · '+(definition?.simulator==='json_only'?'仅JSON草稿，尚不能仿真':'有仿真模型');text.append(small);
    const remove=document.createElement('button');remove.textContent='移除';remove.disabled=busy;
    remove.onclick=()=>{hardwareDraft.parts.splice(index,1);hardwareDirty=true;renderParts();updateGates();};row.append(text,remove);$('partsList').append(row);
  }
}
function addPart(item){
  if(busy)return;
  if(!hardwareDraft)hardwareDraft={board:publicCatalog.find(i=>i.target==='esp32s3')?.id,parts:[],explanation:'用户选择'};
  if(item.kind==='board'){hardwareDraft.board=item.id;$('boardSelect').value=item.id;}
  else{
    let number=1;while(hardwareDraft.parts.some(p=>p.id==='part_'+number))number++;
    hardwareDraft.parts.push({id:'part_'+number,type:item.id,attrs:{}});
  }
  hardwareDirty=true;renderParts();updateGates();notice('已加入清单草稿，请保存后确认。');
}
function renderCatalog(){
  const needle=$('catalogSearch').value.toLowerCase();$('catalogResults').replaceChildren();
  const items=[...publicCatalog,...customCatalog].filter(i=>(i.id+' '+i.name+' '+i.category).toLowerCase().includes(needle));
  $('catalogInfo').textContent='官方目录 '+publicCatalog.length+' 项 · 自定义 '+customCatalog.length+' 项；目录支持与本机编译适配状态分开显示。';
  for(const item of items.slice(0,70)){
    const container=document.createElement('div');container.className='catalog-item';const title=document.createElement('strong');title.textContent=item.name;
    const meta=document.createElement('small');meta.textContent=item.id+' · '+(item.kind==='board'?(item.build_backend?'PlatformIO · '+item.build?.framework+' · '+item.target:'暂未接入本机编译适配器'):(item.simulator==='json_only'?'仅JSON定义，无行为模型':'已有仿真模型'));
    const pins=document.createElement('small');pins.textContent='引脚：'+(item.pins?.join(', ')||'尚未核对，不能自动接线');
    const add=document.createElement('button');add.textContent=item.kind==='board'?'选择这块板':'添加到清单';add.disabled=busy||!item.pins?.length;add.onclick=()=>addPart(item);
    const docs=document.createElement('button');docs.textContent='官方资料 ↗';docs.onclick=()=>send('openDocs',{url:item.docs});
    container.append(title,meta,pins,add,docs);$('catalogResults').append(container);
  }
}
function renderCustom(){
  $('customList').replaceChildren();
  for(const item of customCatalog){const details=document.createElement('details'),summary=document.createElement('summary'),pre=document.createElement('pre');
    summary.textContent=item.name+' · '+(item.simulator==='json_only'?'JSON-only草稿':'已导入WASM；行为待验证');pre.textContent=JSON.stringify(item.definition,null,2);details.append(summary,pre);$('customList').append(details);}
}
function renderDesign(value,custom){
  if(design?.revision!==value?.revision)$('probeOutput').textContent='';
  const pinned=chatAtBottom(),previousConfirmed=design?.hardware_confirmed;
  if(followup&&followup.design_revision!==value.revision){followup=null;renderPCB(null);$('validationLayers').replaceChildren();$('validationCapabilities').replaceChildren();$('validationSummary').textContent='方案版本已变化，等待刷新验证状态。';}
  design=value;if(custom)customCatalog=custom;
  const boards=publicCatalog.filter(i=>i.kind==='board');$('boardSelect').replaceChildren();
  for(const board of boards){const option=document.createElement('option');option.value=board.id;option.textContent=board.name+(board.build_backend?' · PlatformIO':' · 尚无本机构建适配');$('boardSelect').append(option);}
  hardwareDraft=clone(value.hardware||{board:boards.find(i=>i.target==='esp32s3')?.id,parts:[],explanation:''});
  if(hardwareDraft.board)$('boardSelect').value=hardwareDraft.board;hardwareDirty=false;wiringDirty=false;
  renderMarkdown($('hardwareReason'),value.hardware?.explanation||'先讨论需求，或从官方目录选择板型和器件后保存清单。');renderParts();
  $('hardwareSummary').textContent=(entry(value.hardware?.board)?.name||'开发板待选择')+' · '+(value.hardware?.parts.length||0)+' 个外设';
  if(previousConfirmed!==value.hardware_confirmed)$('hardwareDetails').open=!value.hardware_confirmed;
  renderMarkdown($('wiringReason'),value.wiring?.explanation||'确认硬件后，让Agent设计接线，或提交你自己的接线方案。');
  const wiring=value.wiring||{connections:[],explanation:'用户接线方案'};$('wiringEditor').value=JSON.stringify(wiring,null,2);$('wiringTable').replaceChildren();
  if(wiring.connections.length){const table=document.createElement('table');const head=document.createElement('tr');
    for(const name of ['起点','终点','用途']){const th=document.createElement('th');th.textContent=name;head.append(th);}table.append(head);
    for(const wire of wiring.connections){const tr=document.createElement('tr');for(const key of ['from','to','purpose']){const td=document.createElement('td');td.textContent=wire[key]||'';tr.append(td);}table.append(tr);}$('wiringTable').append(table);}
  $('conversation').replaceChildren();
  for(const message of value.messages||[]){const div=document.createElement('div'),label=document.createElement('small'),body=document.createElement('div');
    div.className='chat-entry'+(message.role.endsWith('user')?' user':'');label.textContent=message.role==='user'?'你':message.role==='assistant'?'硬件方案Agent':message.role==='device_user'?'你 · 自定义器件':'器件JSON Agent';renderMarkdown(body,message.content);div.append(label,body);$('conversation').append(div);}
  $('onboarding').hidden=!!value.messages?.length||!!value.hardware;$('chatProject').textContent=$('project').value;
  const last=value.messages?.at(-1);if(last&&!last.role.endsWith('user')&&last.content.trim()===liveAnswerText.trim())$('liveAnswer').hidden=true;
  scrollChat(pinned);renderCustom();renderCatalog();updateGates();
}
function resetFollowup(){
  renderPCB(null);
  followup=null;followupPending=false;productDirty=false;draftProductRevision=0;draftDesignRevision=null;
  $('validationCapabilities').replaceChildren();$('validationLayers').replaceChildren();$('validationIssues').textContent='';
  $('validationSummary').textContent='正在读取当前工程的验证状态。';$('productStatus').textContent='正在读取产品方案。';$('productIssues').textContent='';
  for(const id of productFields)$(id).value=id==='productMode'?'carrier':'';
  $('productReference').replaceChildren();const option=document.createElement('option');option.value='';option.textContent='手动设计 · 尚未选择参考电路';$('productReference').append(option);
}
function fillProduct(spec){
  $('productMode').value=spec?.mode||'carrier';$('productReference').value=spec?.reference_id||'';
  for(const [key,id] of Object.entries(productNumbers))$(id).value=spec?.[key]??'';
  $('productInterfaces').value=spec?.interfaces||'';$('productNotes').value=spec?.notes||'';
  draftProductRevision=followup?.product.revision||0;draftDesignRevision=followup?.design_revision??null;productDirty=false;
}
function renderFollowup(value){
  followup=value;followupPending=false;
  const selected=$('productReference').value;$('productReference').replaceChildren();
  for(const ref of [{id:'',label:'手动设计 · 尚未选择参考电路'},...value.references.map(r=>({id:r.id,label:r.id+' · '+(r.source_bindings_valid?'候选，需核对':'资料缺失或已变化')}))]){
    const option=document.createElement('option');option.value=ref.id;option.textContent=ref.label;$('productReference').append(option);
  }
  if(!productDirty)fillProduct(value.product.spec);else $('productReference').value=selected;
  const evidenceSummary=value.evidence_adapter?'已导入历史证据，按范围显示':value.layers.firmware_build?.state==='passed'?'已有匹配的固件构建证据，其他层按记录显示':'尚无本工程的绑定执行证据';
  $('validationSummary').textContent='工程 '+value.project+' · 方案版本 '+value.design_revision+' · '+evidenceSummary+'；整板与实物均未验收。';
  $('validationCapabilities').replaceChildren();
  for(const [domain,report] of Object.entries(value.capabilities)){
    const row=document.createElement('p');row.className='hint';row.textContent=({firmware:'固件',analog:'模拟',physical:'封装'}[domain])+' · 当前固件器件清单：'+(report.eligible_to_attempt?'资料前提齐备，可尝试':'资料前提不完整')+(report.issues.length?'；'+report.issues.join('；'):'');$('validationCapabilities').append(row);
  }
  $('validationLayers').replaceChildren();const table=document.createElement('table'),head=document.createElement('tr');
  for(const name of ['验证层','状态与适用范围']){const th=document.createElement('th');th.textContent=name;head.append(th);}table.append(head);
  for(const [key,layer] of Object.entries(value.layers)){
    const row=document.createElement('tr'),title=document.createElement('td'),detail=document.createElement('td'),status=document.createElement('span'),conditions=document.createElement('small');
    const dirty=productDirty&&!['firmware_build','firmware_behavior'].includes(key);
    title.textContent=stageNames[key]||key;status.className='verification-state';status.dataset.state=dirty?'stale':layer.state;status.textContent=dirty?'产品草稿未保存，需重新核对':stateNames[layer.state]||layer.state;
    conditions.textContent=(layer.conditions||[]).join('；');detail.append(status,conditions);row.append(title,detail);table.append(row);
  }
  $('validationLayers').append(table);$('validationIssues').textContent=value.issues.join('；');
  $('productStatus').textContent='产品方案 '+({not_created:'尚未创建',candidate:'候选，未验收',stale:'已失效，需复核'}[value.product.state]||value.product.state)+' · 版本 '+value.product.revision+(productDirty?' · 有未保存修改':'');
  $('productIssues').textContent=[...(value.product.issues||[]),...(productDirty&&draftDesignRevision!==value.design_revision?['固件方案版本已变化，请先恢复已保存方案再编辑']:[])].join('；');updateGates();
  renderPCB(value.pcb||null);
}
function renderPCB(value){
  pcbState=value;const latest=value?.latest;
  $('pcbHistory').replaceChildren();for(const record of value?.history||[]){const option=document.createElement('option');option.value=record.run_id;option.textContent=record.run_id.slice(0,8)+' · '+({completed:'记录已完成',failed:'记录失败',cancelled:'已取消',stale:'已失效',running:'运行中'})[record.status]+' · '+(record.kind==='recheck'?'重检':'生成');$('pcbHistory').append(option);}if(latest)$('pcbHistory').value=latest.run_id;
  $('pcbEligibility').textContent=value?(value.available?'适配条件满足，可生成候选PCB。':(value.issues||[]).join('；')):'等待当前工程及产品方案状态。';
  $('pcbRunStatus').textContent=latest?'批次 '+latest.run_id.slice(0,8)+' · '+({completed:'所选检查通过',failed:'失败',cancelled:'已取消',stale:'已失效，需重新生成',running:'运行中'})[latest.effective_status]+(latest.error?' · '+latest.error:''):'尚无运行批次。';
  $('pcbWarnings').textContent=[...(latest?.warnings||[]).map(w=>w.message),...(value?.notes_require_manual_review?['产品备注需人工审查，本适配器不自动解释备注约束']:[]),'原生DRC、DFM、电源/整板模拟及实物均未验收。'].join('\n');
  $('pcbChecks').replaceChildren();
  if(latest?.commands?.length){const table=document.createElement('table');for(const command of latest.commands){const tr=document.createElement('tr'),name=document.createElement('td'),status=document.createElement('td');name.textContent=command.stage;status.textContent=command.effective_exit_code===0?'通过':command.effective_exit_code==null?'中断':'失败';tr.append(name,status);table.append(tr);}$('pcbChecks').append(table);}
  $('pcbPreviewNote').textContent=latest&&!latest.current?'历史批次图片可在独立窗口查看；请重新生成后再导出。':'PCB与原理图在独立窗口打开，可缩放、拖动查看。';
  updateGates();
}
function pcbAction(command,data={}){send(command,{design_revision:design?.revision,product_revision:followup?.product.revision,...data});}
function pcbArtifact(key,purpose){if(pcbState?.latest)pcbAction('pcb_artifact',{run_id:pcbState.latest.run_id,key,purpose});}
function requestFollowup(command,data={}){followupPending=true;updateGates();send(command,data);}
function editProduct(){productDirty=true;if(followup)renderFollowup(followup);else updateGates();}
function receive(e,restoring=false){
  if(e.event==='restore'){updateProjects(e.projects);for(const item of e.history)receive(item,true);setBusy(e.active);if($('project').value)send('design');return;}
  if(e.projects)updateProjects(e.projects,e.event==='created'?e.project:undefined);
  if(e.event==='started')outputProject=e.project||$('project').value;
  if(taskOutputEvents.has(e.event)&&(e.project||outputProject)&&(e.project||outputProject)!==$('project').value)return;
  if(e.event==='ready'){ready=true;if(e.catalog)publicCatalog=e.catalog.items;$('connection').textContent='本地后端已连接';$('connection').classList.add('connected');setBusy(false);renderCatalog();if(!restoring&&$('project').value)send('design');}
  else if(e.event==='design_state'){if(e.project===$('project').value)renderDesign(e.design,e.custom_devices);}
  else if(e.event==='followup_state'){
    if(!restoring&&e.project===$('project').value&&e.design_revision===design?.revision){if(e.operation==='save_product')productDirty=false;renderFollowup(e);}
    else if(!restoring&&e.project===$('project').value&&e.design_revision>(design?.revision??-1)){
      followupPending=false;followup=null;$('validationLayers').replaceChildren();$('validationSummary').textContent='工程版本已更新，正在重新读取硬件与接线。';updateGates();send('design');
    }
  }
  else if(e.event==='followup_error'){
    if(!restoring&&e.project===$('project').value){followupPending=false;followup=null;$('validationIssues').textContent=e.error;$('validationLayers').replaceChildren();$('productStatus').textContent='后续设计状态读取失败，请刷新。';updateGates();}
  }
  else if(e.event==='pcb_state'){if(e.project===$('project').value)renderPCB(e.pcb);}
  else if(e.event==='pcb_stage'){if(e.project===$('project').value){$('status').textContent='PCB检查中';step('PCB · '+e.stage,e.elapsed);}}
  else if(e.event==='pcb_output'){if(e.project===$('project').value)$('logs').textContent=($('logs').textContent+e.text+'\n').slice(-30000);}
  else if(e.event==='pcb_preview_opened'){
    if(!restoring&&e.project===$('project').value&&e.run_id===pcbState?.latest?.run_id){
      $('pcbPreviewNote').textContent=(e.detached?'已请求在独立电路窗口打开，支持缩放、拖动和适配内容。':'当前VS Code未提供独立窗口命令，已在电路预览标签页打开。')+(e.current?' 官方生成预览；不代表硬件或制造验收。':' 历史批次预览，当前方案已变化。');
    }
  }
  else if(e.event==='pcb_edit_ready'||e.event==='pcb_saved'||e.event==='pcb_action_error'){
    if(e.project===$('project').value)notice(e.event==='pcb_edit_ready'?'布局源码已打开。修改后点击重新生成，当前已保存内容会进入新批次。':e.event==='pcb_saved'?'PCB文件已保存。':e.error,e.event==='pcb_action_error');
  }
  else if(e.event==='created'){design=null;resetFollowup();step('已创建空白工程 '+e.project);updateGates();}
  else if(e.event==='started'){reset();setBusy(true);$('status').textContent='运行中';step('开始 · '+e.project,e.elapsed);}
  else if(e.event==='model_start'){$('status').textContent='请求模型';$('calls').textContent=e.call;step('DeepSeek 第 '+e.call+' 次调用',e.elapsed);}
  else if(e.event==='model_progress')$('status').textContent='思考中';
  else if(e.event==='text_delta'){const pinned=chatAtBottom();$('status').textContent='生成中';$('liveAnswer').hidden=false;liveAnswerText+=e.text;$('answer').textContent=liveAnswerText;scrollChat(pinned);}
  else if(e.event==='model_end'){if(e.usage)$('tokens').textContent=e.usage.total_tokens.toLocaleString();}
  else if(e.event==='tool_start')step(labels[e.tool]||e.tool,e.elapsed);
  else if(e.event==='research_sources'){renderResearchSources(e.sources);}
  else if(e.event==='research_progress'){
    const name=e.operation==='search'?'搜索':'网页读取';
    $('researchStatus').textContent=e.status==='running'?name+'中…':e.status==='failed'?name+'失败':e.status==='cancelled'?'查询已取消':name+'完成';
    if(e.status==='failed')step(name+'失败 · '+(e.message||e.error_code||''),e.elapsed);
  }
  else if(e.event==='file_changed')step('已修改 '+e.path,e.elapsed);
  else if(e.event==='environment_start'){$('status').textContent='准备环境';$('timer').textContent='环境准备 ≤30s';step(e.text,e.elapsed);}
  else if(e.event==='environment_end')step('PlatformIO 环境就绪 · '+e.seconds+'s',e.elapsed);
  else if(e.event==='build_start'){$('status').textContent='编译中';$('timer').textContent='编译中';step('编译目标 '+(e.target||''),e.elapsed);}
  else if(e.event==='build_output'){const log=$('logs');log.textContent=(log.textContent+e.text+'\n').slice(-30000);log.scrollTop=log.scrollHeight;}
  else if(e.event==='build_end'){step(e.exit_code===0?'编译成功 · '+e.seconds+'s':'编译失败，查看输出',e.elapsed);if(e.exit_code!==0){$('taskDrawer').open=true;$('logSection').open=true;}}
  else if(e.event==='probe_result'){
    if(restoring||e.project!==$('project').value)return;
    setBusy(false);
    if(e.revision!==design?.revision)return;
    $('probeOutput').textContent='上次快照 · '+e.text+' 记录文件 '+e.path;
    notice(e.text,e.status!=='matched');
  }
  else if(e.event==='build_reused'){step('复用已验证固件，跳过编译');notice(e.text);}
  else if(e.event==='preview_ready')step('交给官方Wokwi插件',e.elapsed);
  else if(e.event==='preview_status'){notice(e.text||e.status,e.status==='failed'||e.status==='blocked');step('Wokwi · '+e.status);}
  else if(e.event==='finished'){
    if(e.research)renderResearchSources(e.research.sources);
    setBusy(false);$('status').textContent={completed:'已完成',failed:'失败',cancelled:'已取消',stale:'已失效'}[e.status]||e.status;
    $('tokens').textContent=(e.usage?.total_tokens||0).toLocaleString()+(e.usage_complete?'':'（不完整）');$('duration').textContent=e.seconds+' s';$('calls').textContent=e.model_calls;
    liveAnswerText=e.answer||liveAnswerText;$('liveAnswer').hidden=!liveAnswerText;renderMarkdown($('answer'),liveAnswerText);if(e.error){notice(e.error,true);$('taskDrawer').open=true;}step('任务'+$('status').textContent,e.elapsed);
  }else if(e.event==='error'||e.event==='offline'){followupPending=false;setBusy(false);notice(e.error,true);if(e.event==='offline'){ready=false;$('connection').textContent='后端未连接';updateGates();}}
}
window.addEventListener('message',message=>receive(message.data));
$('project').onchange=()=>{design=null;hardwareDirty=false;wiringDirty=false;resetFollowup();clearResearch();$('conversation').replaceChildren();liveAnswerText='';outputProject=null;$('liveAnswer').hidden=true;$('answer').textContent='';$('prompt').value='';$('steps').replaceChildren();$('logs').textContent='';$('status').textContent='就绪';$('taskLatest').textContent='本工程的执行记录与编译输出';for(const id of ['calls','tokens','duration'])$(id).textContent='—';$('chatProject').textContent=$('project').value;updateGates();send('design');};
$('create').onclick=()=>send('create',{project:$('projectName').value.trim()});
$('discuss').onclick=()=>{const message=$('prompt').value.trim();if(!message)return;setBusy(true);send('discuss',{message});$('prompt').value='';};
$('proposeWiring').onclick=()=>{setBusy(true);send('discuss',{message:'请按我已确认的硬件设计精确引脚接线，逐条说明供电、电平和用途，使用propose_wiring保存，先不要写固件。'});};
$('boardSelect').onchange=()=>{hardwareDraft.board=$('boardSelect').value;hardwareDirty=true;updateGates();};
$('saveHardware').onclick=()=>send('edit_hardware',{revision:design.revision,hardware:hardwareDraft});
$('confirmHardware').onclick=()=>send('confirm_hardware',{revision:design.revision});
$('wiringEditor').oninput=()=>{wiringDirty=true;updateGates();};
$('saveWiring').onclick=()=>{try{send('edit_wiring',{revision:design.revision,wiring:JSON.parse($('wiringEditor').value)});}catch(_){notice('接线JSON格式有误',true);}};
$('confirmWiring').onclick=()=>send('confirm_wiring',{revision:design.revision});
$('deviceAgent').onclick=()=>{const message=$('deviceSpec').value.trim();if(!message)return;setBusy(true);send('device_agent',{message});};
$('importDevice').onclick=()=>send('importDevice',{withBinary:false});$('importDeviceWasm').onclick=()=>send('importDevice',{withBinary:true});
$('catalogSearch').oninput=renderCatalog;
$('run').onclick=()=>{setBusy(true);send('run',{build:$('build').checked,preview:$('build').checked&&$('preview').checked});};
$('probeSnapshot').onclick=()=>{
  $('probeOutput').textContent='';
  setBusy(true);notice('正在核对当前编译产物和板上 Flash…');
  send('probeSnapshot',{revision:design.revision});
};
$('buildOnly').onclick=()=>{setBusy(true);send('build',{preview:$('preview').checked});};
$('cancel').onclick=()=>{$('cancel').disabled=true;$('status').textContent='取消中';send('cancel');};
$('report').onclick=()=>send('openReport');$('retryPreview').onclick=()=>send('retryPreview');
$('build').onchange=()=>{$('preview').disabled=!$('build').checked;};
$('refreshValidation').onclick=()=>requestFollowup('followup');
$('importS3Evidence').onclick=()=>requestFollowup('import_s3_evidence',{design_revision:design.revision});
for(const id of productFields)$(id).addEventListener('input',()=>{if(id==='productMode'&&$('productMode').value==='carrier')$('productReference').value='';editProduct();});
$('reloadProduct').onclick=()=>{fillProduct(followup.product.spec);renderFollowup(followup);};
$('useS3Reference').onclick=()=>{
  const reference=followup.references.find(r=>r.id==='s3-module-button-led-v1');if(!reference)return;
  $('productMode').value='module';$('productReference').value=reference.id;
  for(const [key,id] of Object.entries(productNumbers))$(id).value=reference.constraints[key];
  $('productInterfaces').value='GPIO4 按钮；GPIO5 LED；3.3V UART 烧录';$('productNotes').value='';editProduct();
};
$('saveProduct').onclick=()=>{
  const spec={mode:$('productMode').value,reference_id:$('productReference').value,interfaces:$('productInterfaces').value.trim(),notes:$('productNotes').value.trim()};
  for(const [key,id] of Object.entries(productNumbers))spec[key]=$(id).value.trim()===''?null:Number($(id).value);
  requestFollowup('save_product',{revision:draftProductRevision,design_revision:draftDesignRevision,spec});
};
for(const button of document.querySelectorAll('[data-prompt]'))button.onclick=()=>{if(!busy)$('prompt').value=button.dataset.prompt;};
$('pcbRefresh').onclick=()=>pcbAction('pcb_state',{run_id:pcbState?.latest?.run_id});
$('pcbHistory').onchange=()=>pcbAction('pcb_state',{run_id:$('pcbHistory').value});
$('pcbEdit').onclick=()=>pcbAction('pcb_prepare');
$('pcbReset').onclick=()=>pcbAction('pcb_prepare',{reset:true});
$('pcbGenerate').onclick=()=>{setBusy(true);pcbAction('pcb_generate');};
$('pcbRecheck').onclick=()=>{const run=pcbState?.latest?.run_id;if(run){setBusy(true);pcbAction('pcb_recheck',{run_id:run});}};
$('pcbReport').onclick=()=>pcbArtifact('report','open');
$('pcbShowPCB').onclick=()=>pcbArtifact('pcb_png','preview');
$('pcbShowSchematic').onclick=()=>pcbArtifact('schematic_png','preview');
$('pcbDownload').onclick=()=>pcbArtifact($('pcbExportType').value,'download');
for(const [stage,[tab]] of Object.entries(stageElements)){
  $(tab).onclick=()=>selectStage(stage,true);
  $(tab).addEventListener('keydown',event=>{
    const keys=Object.keys(stageElements),index=keys.indexOf(stage);let next;
    if(event.key==='ArrowRight')next=keys[(index+1)%keys.length];if(event.key==='ArrowLeft')next=keys[(index+keys.length-1)%keys.length];if(event.key==='Home')next=keys[0];if(event.key==='End')next=keys.at(-1);
    if(next){event.preventDefault();selectStage(next,true,true);}
  });
}
api.postMessage({command:'ready'});
