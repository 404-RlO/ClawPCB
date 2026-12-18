const fs=require('fs'),path=require('path'),crypto=require('crypto'),cp=require('child_process');
const exe=process.env.LCEDA_EXE||path.resolve('../../claw5/.local/lceda-pro/lceda-pro.exe');
let dir=process.argv[2]||'native';
if(!/^[a-zA-Z0-9_-]+$/.test(dir)||fs.existsSync(dir))throw Error('New output directory required');
const board=path.resolve(dir,'board'),file=path.join(board,'pcb','PCB.epcb2'),sha=()=>crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
fs.cpSync('draft',board,{recursive:true});
const save=(name,v)=>fs.writeFileSync(path.join(dir,name+'.json'),JSON.stringify(v,null,2));
function call(...args){const s=cp.spawnSync(exe,args,{windowsHide:true,encoding:'utf8',timeout:180000,maxBuffer:33554432});if(s.error)throw s.error;let r=JSON.parse(s.stdout||s.stderr);if(!r.ok)throw Error(JSON.stringify(r.error).slice(0,300));return r.value}
let initial=sha();if(initial!=require('./preflight.json').sha256)throw Error('preflight mismatch');
const format=call('format','validate','--file',file,'--lenient','true','--max-problems','150');save('format',format);console.log(format.summary);
for(let phase of ['save','reopen']){
 let before=sha(),code=path.resolve(dir,phase+'.js');fs.writeFileSync(code,fs.readFileSync('inspect.js','utf8').replace('REBUILD',String(phase=='save')));
 let sid=call('open','--path',path.join(board,'LQ14F-B10.eprj3'),'--headless','true').sessionId;
 let r;try{Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,10000);
 r=call('invoke','--session',sid,'--timeout','145000','--code-file',code)}
 finally{call('session','close','--session',sid)}
 save(phase,{initial,before,after:sha(),...r});
 console.log(phase,r.count,r.saved,r.rebuilt,JSON.stringify(r.drc)?.slice(0,270),r.ratlines?.total,r.second?.total,sha());
 if(phase=='reopen'&&before!==sha())throw Error('changed on reopen')
}

