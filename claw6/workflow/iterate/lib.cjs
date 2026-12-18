'use strict';
const fs=require('node:fs'),p=require('node:path'),cp=require('node:child_process'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {join:j}=p, home=p.resolve(__dirname,'../..'), base=p.resolve(process.env.CLAW5_HOME||j(home,'../claw5'));
const bench=j(base,'benchmark'),ev=j(bench,'evaluator'),ki=j(base,'.local/kicad/bin');
const py=j(base,'.venv/Scripts/python.exe'),kpy=process.env.KICAD_PYTHON||j(ki,'python.exe'),cli=process.env.KICAD_CLI||j(ki,'kicad-cli.exe');
const env={...process.env,CLAW5_HOME:base,KICAD_CLI:cli,KICAD_PYTHON:kpy,PYTHONUTF8:'1',PYTHONDONTWRITEBYTECODE:'1',PYTHONOPTIMIZE:''};
const {read,hash,write,manifest}=require('../first/first.cjs');
const digest=s=>crypto.createHash('sha256').update(s).digest('hex');
const now=()=>new Date().toISOString(),dir=f=>fs.mkdirSync(f),exists=fs.existsSync;
const config='claw6-iterate-v2',limit=5;
function exec(cwd,bin,args,ok=[0],quiet=false){
 const v=cp.spawnSync(bin,args,{cwd,env,windowsHide:true,encoding:'utf8',maxBuffer:32*1024*1024});
 if(v.error)throw v.error;
 if(!ok.includes(v.status))throw Error(p.basename(bin)+' failed '+v.status+'\n'+(quiet?'':v.stdout.slice(-1200))+v.stderr.slice(-2000));
 return v.stdout;
}
function tree(root,exclude=()=>false){
 const out={};
 function visit(folder){
  for(const file of fs.readdirSync(j(root,folder)).sort()){
   const name=folder?folder+'/'+file:file;
   if(exclude(name))continue;
   const path=j(root,name),st=fs.lstatSync(path);
   assert(!st.isSymbolicLink(),'linked evidence '+path);
   if(st.isDirectory())visit(name);else{assert(st.isFile());out[name]=hash(path)}
  }
 }
 visit('');return out;
}
function evidence(root){
 return tree(root,n=>n.endsWith('.kicad_prl')||/(^|\/)(__pycache__|~[^/]*\.lck)$/.test(n));
}
const catalogs=['constraints/J.lock.json','constraints/K.lock.json','sources/learning-v1/L.lock.json','sources/expansion-v2/X.lock.json','sources/labels-v1/labels.json'];
function catalog(){
 const locks=Object.assign({},...catalogs.slice(0,4).map(f=>read(j(bench,f))));
 const cases=read(j(bench,catalogs.at(-1))).map(row=>{
  const {id,level,quality}=row,s=locks[id];
  assert(/^(?:[JKLD]\d{2}|P\d{3})$/.test(id)&&s);
  assert.equal(s.inputs['board.kicad_pcb'],row.metrics.sha,id);
  assert.equal(s.layers,row.metrics.layers);
  assert.equal(s.split,{'开发':'dev','练习':'practice','保留':'heldout'}[row.split]);
  assert.equal(s.mode,id.startsWith('J')?'B':'A');
  return {id,level,quality,split:s.split,mode:s.mode,layers:s.layers,inputs:s.inputs,tier:s.tier||null};
 });
 assert.equal(new Set(cases.map(x=>x.id)).size,cases.length);
 assert.equal(cases.length,Object.keys(locks).length);
 return cases;
}
function roster(mode){
 const all=catalog();
 if(mode==='full')return all;
 if(mode==='standard')return all.filter(x=>/^[JK]/.test(x.id));
 if(mode==='derived')return all.filter(x=>x.id[0]==='K'&&x.layers===2&&x.split==='dev').map(x=>({...x,mode:'R'}));
 assert.fail('select full | standard | derived');
}
function release(){
 const files={};
 for(const d of ['iterate','first','preflight','intake']){
  const part=tree(j(home,'workflow',d),n=>n==='__pycache__'||n.endsWith('/__pycache__')||(d==='iterate'&&n==='release.json'));
  for(const [n,h]of Object.entries(part))files['workflow/'+d+'/'+n]=h;
 }
 for(const f of ['AGENTS.md','workflow/README.md'])files[f]=hash(j(home,f));
 for(const f of [...catalogs,...['bench','native','score','trial'].map(k=>'evaluator/'+k+'.py')])files['benchmark/'+f]=hash(j(bench,f));
 const tools={node:process.version,runtime:exec(home,py,['-B','-c',"from importlib.metadata import version;print(*(version(n) for n in ('gerbonara','shapely','Pillow')))" ]).trim(),kicad:exec(home,cli,['version']).trim(),cli:hash(cli),kpy:hash(kpy),python:hash(py)};
 return {config,limit,files,tools,inventory:digest(JSON.stringify(catalog()))};
}
const lock=j(__dirname,'release.json');
function verify(){
 const expected=read(lock),actual=release();
 for(const [k,h] of Object.entries(expected.files))assert.equal(actual.files[k],h,'frozen dependency changed: '+k);
 assert.deepEqual(actual,expected,'frozen version or toolchain changed');
 return hash(lock);
}
function member(role){return typeof role==='string'&&!/^(aux|nul|prn|con|com\d|lpt\d)$/.test(role)&&/^[a-z][a-z0-9_]{0,39}$/.test(role)&&!Object.hasOwn(Object.prototype,role)}
function text(s){return typeof s==='string'&&s.trim().length>0}
function filesEqual(a,b){assert.equal(hash(a),hash(b),a)}
function copy(a,b){fs.copyFileSync(a,b,fs.constants.COPYFILE_EXCL)}
module.exports={j,p,fs,cp,assert,home,base,bench,ev,ki,py,kpy,cli,env,read,write,manifest,hash,digest,dir,exists,now,config,limit,exec,tree,evidence,catalog,roster,release,verify,lock,member,text,filesEqual,copy};
if(require.main===module){
 if(process.argv[2]==='freeze')write(lock,release());
 console.log(config,verify());
}
