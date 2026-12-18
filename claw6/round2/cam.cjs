const fs=require('fs'),path=require('path'),crypto=require('crypto'),cp=require('child_process');
const exe=process.env.LCEDA_EXE||path.resolve('../../claw5/.local/lceda-pro/lceda-pro.exe');
let dir=process.argv[2]||'cam';
if(!/^[a-zA-Z0-9_-]+$/.test(dir)||fs.existsSync(dir))throw Error('New output directory required');
const board=path.resolve(dir,'project'),file=path.join(board,'pcb','PCB.epcb2'),sha=()=>crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
fs.cpSync('review/board',board,{recursive:true});
const save=(name,v)=>fs.writeFileSync(path.join(dir,name+'.json'),JSON.stringify(v,null,2));
function call(...args){const s=cp.spawnSync(exe,args,{windowsHide:true,encoding:'utf8',timeout:180000,maxBuffer:33554432});if(s.error)throw s.error;let r=JSON.parse(s.stdout||s.stderr);if(!r.ok)throw Error(JSON.stringify(r.error).slice(0,300));return r.value}

const initial=sha();if(initial!==require('./review/reopen.json').after)throw Error('wrong version');
let sid=call('open','--path',path.join(board,'LQ14F-B10.eprj3'),'--headless','true').sessionId;
let r;try{Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,10000);
r=call('invoke','--session',sid,'--timeout','145000','--code-file',path.resolve('copper.js'))}
finally{call('session','close','--session',sid)}
if(initial!==sha()||r.drc.state!=='passed'||r.ratlines.total!==0||r.second.total!==0||!r.data)throw Error('failed export');
let payload=Buffer.from(r.data,'base64');delete r.data;
fs.writeFileSync(path.join(dir,'gerber.zip'),payload);save('native',{gerber:crypto.createHash('sha256').update(payload).digest('hex'),reopen:{sha:initial},...r});
console.log('export',initial,payload.length);

