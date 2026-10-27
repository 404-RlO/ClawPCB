'use strict';
const api=acquireVsCodeApi();
const $=id=>document.getElementById(id);
let busy=false,ready=false,clock,startTime,design=null,hardwareDraft=null,hardwareDirty=false,wiringDirty=false;
let publicCatalog=[],customCatalog=[];
const labels={list_files:'列出工程文件',read_file:'读取文件',write_file:'写入文件',build_firmware:'编译固件',search_catalog:'查询器件目录',get_device:'核对器件和引脚',propose_hardware:'提出硬件方案',propose_wiring:'提出接线方案',save_device_json:'保存自定义器件JSON'};
const clone=value=>JSON.parse(JSON.stringify(value));
function send(command,data={}){api.postMessage({command,project:$('project').value,...data});}
function notice(text,error=false){$('notice').textContent=text;$('notice').className=error?'error':'';}
function updateGates(){
  const available=ready&&!busy&&!!$('project').value;
  const approved=available&&design?.phase==='ready'&&!hardwareDirty&&!wiringDirty;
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
  $('phaseHardware').className=phase==='hardware'?'active':'';$('phaseWiring').className=phase==='wiring'?'active':'';$('phaseCode').className=phase==='ready'?'active':'';
  $('phaseStatus').textContent=phase==='ready'?'硬件与接线已确认，可进入代码':phase==='wiring'?'硬件已确认，请核对逐条接线':'先描述需求，与Agent选择器件';
  $('hardwareNote').textContent=hardwareDirty?'清单已编辑，请先保存修改，再确认。':design?.hardware_confirmed?'硬件已确认；修改会清除接线确认。':'这是候选方案，确认按钮只能由你操作。';
}
function setBusy(value){
  busy=value;
  for(const id of ['create','project','projectName','prompt','boardSelect','deviceSpec','build','preview']) $(id).disabled=value;
  $('cancel').disabled=!value;
  if(!value){clearInterval(clock);$('timer').textContent='等待需求';$('preview').disabled=!$('build').checked;}
  updateGates();
}
function reset(){
  $('steps').replaceChildren();$('answer').textContent='';$('logs').textContent='';notice('');$('empty').hidden=true;
  $('calls').textContent='—';$('tokens').textContent='—';startTime=Date.now();clearInterval(clock);
  clock=setInterval(()=>{$('duration').textContent=((Date.now()-startTime)/1000).toFixed(0)+' s';},1000);
}
function step(text,elapsed){
  $('empty').hidden=true;const li=document.createElement('li'),time=document.createElement('time');li.textContent=text;
  time.textContent=elapsed?elapsed.toFixed(1)+'s':'';li.append(time);$('steps').append(li);
  if($('steps').children.length>100)$('steps').firstChild.remove();$('steps').scrollTop=$('steps').scrollHeight;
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
    const meta=document.createElement('small');meta.textContent=item.id+' · '+(item.kind==='board'?(item.build_backend?'本机ESP-IDF适配 · '+item.target:'暂未接入本机编译适配器'):(item.simulator==='json_only'?'仅JSON定义，无行为模型':'已有仿真模型'));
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
  design=value;if(custom)customCatalog=custom;
  const boards=publicCatalog.filter(i=>i.kind==='board');$('boardSelect').replaceChildren();
  for(const board of boards){const option=document.createElement('option');option.value=board.id;option.textContent=board.name+(board.build_backend?' · ESP-IDF':' · 尚无本机构建适配');$('boardSelect').append(option);}
  hardwareDraft=clone(value.hardware||{board:boards.find(i=>i.target==='esp32s3')?.id,parts:[],explanation:''});
  if(hardwareDraft.board)$('boardSelect').value=hardwareDraft.board;hardwareDirty=false;wiringDirty=false;
  $('hardwareReason').textContent=value.hardware?.explanation||'先讨论需求，或从官方目录选择板型和器件后保存清单。';renderParts();
  $('wiringReason').textContent=value.wiring?.explanation||'确认硬件后，让Agent设计接线，或提交你自己的接线方案。';
  const wiring=value.wiring||{connections:[],explanation:'用户接线方案'};$('wiringEditor').value=JSON.stringify(wiring,null,2);$('wiringTable').replaceChildren();
  if(wiring.connections.length){const table=document.createElement('table');const head=document.createElement('tr');
    for(const name of ['起点','终点','用途']){const th=document.createElement('th');th.textContent=name;head.append(th);}table.append(head);
    for(const wire of wiring.connections){const tr=document.createElement('tr');for(const key of ['from','to','purpose']){const td=document.createElement('td');td.textContent=wire[key]||'';tr.append(td);}table.append(tr);}$('wiringTable').append(table);}
  $('conversation').replaceChildren();
  for(const message of value.messages||[]){const div=document.createElement('div'),label=document.createElement('small'),body=document.createElement('span');
    div.className='chat-entry'+(message.role.endsWith('user')?' user':'');label.textContent=message.role==='user'?'你':message.role==='assistant'?'硬件方案Agent':message.role==='device_user'?'你 · 自定义器件':'器件JSON Agent';body.textContent=message.content;div.append(label,body);$('conversation').append(div);}
  $('conversation').scrollTop=$('conversation').scrollHeight;renderCustom();renderCatalog();updateGates();
}
function receive(e,restoring=false){
  if(e.event==='restore'){updateProjects(e.projects);for(const item of e.history)receive(item,true);setBusy(e.active);if($('project').value)send('design');return;}
  if(e.projects)updateProjects(e.projects,e.event==='created'?e.project:undefined);
  if(e.event==='ready'){ready=true;if(e.catalog)publicCatalog=e.catalog.items;$('connection').textContent='本地后端已连接';$('connection').classList.add('connected');setBusy(false);renderCatalog();if(!restoring&&$('project').value)send('design');}
  else if(e.event==='design_state'){if(e.project===$('project').value)renderDesign(e.design,e.custom_devices);}
  else if(e.event==='created'){design=null;step('已创建空白工程 '+e.project);updateGates();}
  else if(e.event==='started'){reset();setBusy(true);$('status').textContent='运行中';step('开始 · '+e.project,e.elapsed);}
  else if(e.event==='model_start'){$('status').textContent='请求模型';$('calls').textContent=e.call;step('DeepSeek 第 '+e.call+' 次调用',e.elapsed);}
  else if(e.event==='model_progress')$('status').textContent='思考中';
  else if(e.event==='text_delta'){$('status').textContent='生成中';$('answer').textContent+=e.text;}
  else if(e.event==='model_end'){if(e.usage)$('tokens').textContent=e.usage.total_tokens.toLocaleString();}
  else if(e.event==='tool_start')step(labels[e.tool]||e.tool,e.elapsed);
  else if(e.event==='file_changed')step('已修改 '+e.path,e.elapsed);
  else if(e.event==='environment_start'){$('status').textContent='准备环境';$('timer').textContent='环境准备 ≤30s';step(e.text,e.elapsed);}
  else if(e.event==='environment_end')step('ESP-IDF 环境就绪 · '+e.seconds+'s',e.elapsed);
  else if(e.event==='build_start'){$('status').textContent='编译中';$('timer').textContent='编译中';step('编译目标 '+(e.target||''),e.elapsed);}
  else if(e.event==='build_output'){const log=$('logs');log.textContent=(log.textContent+e.text+'\n').slice(-30000);log.scrollTop=log.scrollHeight;}
  else if(e.event==='build_end')step(e.exit_code===0?'编译成功 · '+e.seconds+'s':'编译失败，查看输出',e.elapsed);
  else if(e.event==='build_reused'){step('复用已验证固件，跳过编译');notice(e.text);}
  else if(e.event==='preview_ready')step('交给官方Wokwi插件',e.elapsed);
  else if(e.event==='preview_status'){notice(e.text||e.status,e.status==='failed'||e.status==='blocked');step('Wokwi · '+e.status);}
  else if(e.event==='finished'){
    setBusy(false);$('status').textContent={completed:'已完成',failed:'失败',cancelled:'已取消'}[e.status]||e.status;
    $('tokens').textContent=(e.usage?.total_tokens||0).toLocaleString()+(e.usage_complete?'':'（不完整）');$('duration').textContent=e.seconds+' s';$('calls').textContent=e.model_calls;
    $('answer').textContent=e.answer||$('answer').textContent;if(e.error)notice(e.error,true);step('任务'+$('status').textContent,e.elapsed);
  }else if(e.event==='error'||e.event==='offline'){setBusy(false);notice(e.error,true);if(e.event==='offline'){ready=false;$('connection').textContent='后端未连接';updateGates();}}
}
window.addEventListener('message',message=>receive(message.data));
$('project').onchange=()=>{design=null;hardwareDirty=false;wiringDirty=false;updateGates();send('design');};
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
$('buildOnly').onclick=()=>{setBusy(true);send('build',{preview:$('preview').checked});};
$('cancel').onclick=()=>{$('cancel').disabled=true;$('status').textContent='取消中';send('cancel');};
$('report').onclick=()=>send('openReport');$('retryPreview').onclick=()=>send('retryPreview');
$('build').onchange=()=>{$('preview').disabled=!$('build').checked;};
for(const button of document.querySelectorAll('[data-prompt]'))button.onclick=()=>{if(!busy)$('prompt').value=button.dataset.prompt;};
api.postMessage({command:'ready'});
