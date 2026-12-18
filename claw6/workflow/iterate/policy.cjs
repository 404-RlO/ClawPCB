'use strict';
// Only enumerated strategies and aggregate counters may cross a board boundary.
const assert=require('node:assert/strict');
const actions={
 plane:['地铜分岛','先确认每个接地焊盘到主地岛的实际铜路径。检查狭颈、内切口和过孔连接，在整板重铺后复查岛数。'],
 port:['交接失配','给跨区连接明确两侧负责人、落点层和有效线宽。交稿前逐点检查两侧同网折线顶点和换层孔。'],
 short:['跨网铜','先隔离相邻异网的焊盘出口与跨区通道，检查孔环和铺铜。设计桥接也要核对原网，保留原始跨网计数。'],
 probe:['漏探针','核对双面焊盘、镀孔与实际铜层的对应关系，先查缺失端点，再判断连通。'],
 open:['开路','按网列出每个端点和分支，核对每层换层孔、悬空线尾和未接支路。局部交稿前逐一闭合本区端点，合并后按完整飞线复核。'],
 gap:['净距或重叠','先按原板最小间距、线宽和孔环外径核算最窄出口，再分配通道。逐层检查异网铜、边界和相邻孔。'],
 body:['器件庭院','分区前分别检查正背面庭院、机构切口和锁定件。放置后核对本体外沿，给周围走线留出可达通道。'],
 rules:['原规则复查未通过','分别检查重铺和重开后的原规则报告。区分未连接项、规则错误和排除项，再决定修复范围。'],
 drc:['原生规则违规','先核对板级规则、网络类和独立规则文件。局部检查原生违规明细，逐项复查重铺和重开结果。'],
 silk:['丝印警告','摆位时检查可见文字与焊盘、阻焊窗、相邻文字及板边的距离。只在本题允许的阶段调整丝印。'],
 handoff:['端点协作','规划时先把公共连接和各分支的交接层、有效宽度、双方终点写清楚，再在交稿前分别核对。'],
 check:['局部复核','将公共铜与当前区域一同检查。优先处理本区原生违规，再检查受影响的邻近网络和地铜，合板后复核。']
};
const repairs={
 local:'先将修改范围限制到单一区域，保留其他模块和公共连接。',
 interface:'由主设计师协调跨区接口，同时复核受影响的两侧。',
 replan:'重新评估区域与通道分配，保持本题的固定项不变。',
 silk:'电气稳定后再独立处理允许移动的丝印，并复核铜与阻焊未变。'
};
const key=s=>s.mode+'-'+s.layers+'L';
const positive=k=>k==='handoff'||k==='check';
function issues(q,types=[]){
 const a=new Set();
 if(q.planeIssues.length)a.add('plane');
 if(q.interfaceIssues)a.add('port');
 if(q.cam?.shorts.length)a.add('short');
 if(q.cam?.missing.length)a.add('probe');
 if(q.opens||q.cam?.opens.length||q.reopen.opens||q.refill.opens)a.add('open');
 for(const t of types){
  if(/clearance|shorting|hole_to_hole|tracks_crossing/.test(t))a.add('gap');
  if(/courtyard/.test(t))a.add('body');
 }
 if(!q.rulesOK&&!q.reopen.errors&&!q.refill.errors&&!q.opens)a.add('rules');
 if((q.reopen.errors||q.refill.errors)&&!a.has('gap')&&!a.has('body'))a.add('drc');
 if(q.silk)a.add('silk');
 return [...a];
}
function allowed(s,k){
 return !(s.mode==='A'&&['body','port','handoff','silk'].includes(k));
}
function best(stat){
 return Object.entries(stat.repairs).filter(([,r])=>r.good>r.bad)
  .sort((a,b)=>(b[1].good-b[1].bad)-(a[1].good-a[1].bad)||a[0].localeCompare(b[0]))[0]?.[0];
}
// Distinct subsequent boards only. A delivered check is not proof of adoption.
function select(pool,s){
 const group=pool[key(s)]||{};
 const ranked=[];
 for(const [code,stat] of Object.entries(group)){
  assert(Object.hasOwn(actions,code));
  if(!allowed(s,code))continue;
  const remedy=best(stat);
  const negative=stat.recur>=2&&stat.recur>stat.clean;
  if(negative)continue;
  const grade=stat.clean>=2&&stat.clean>stat.recur?'优先复核':'候选';
  const score=(positive(code)?0:code==='silk'?2:6)+Math.min(3,stat.seen)+(remedy?2:0)+Math.min(3,stat.clean)-stat.recur;
  ranked.push({code,grade,remedy:remedy||null,score});
 }
 return ranked.sort((a,b)=>b.score-a.score||a.code.localeCompare(b.code)).slice(0,3);
}
function advice(pool,s){
 const selected=select(pool,s);
 if(!selected.length)return '';
 const lines=['## 开发集经验提示','先对照当前板的网表与原始约束。以下是待验证的检查建议，禁止据此改变题设或计分。'];
 for(const {code,grade,remedy} of selected){
  const tail=remedy?' 若复核确认同类问题，可优先评估这种返修方式。'+repairs[remedy]:'';
  lines.push('- '+grade+' · '+actions[code][1]+tail);
 }
 return lines.join('\n')+'\n\n';
}
function stat(group,k){
 return group[k]??={seen:0,repairs:{},clean:0,recur:0};
}
function summarize(pool,cases){
 const next=structuredClone(pool),rows=[];
 for(const {spec:s,entry:e,types,delivered} of cases){
  assert(s.split==='dev'&&e.split==='dev'&&s.id===e.id&&e.mode===s.mode);
  const rounds=e.measurements;
  const row={id:s.id,group:key(s),offered:rounds.length||delivered?select(pool,s).map(x=>x.code):[],skipped:e.status!=='CLOSED'||!rounds.length};
  rows.push(row);
  if(row.skipped)continue;
  const group=next[key(s)]??={},flags=rounds.map((q,i)=>issues(q,types[i]));
  row.pass=e.R0; row.final=e.final;row.initial=flags[0]; row.last=flags.at(-1);row.repaired=[];row.strengths=[];
  const first=rounds[0];
  if(first.pass&&first.ports>0&&!first.interfaceIssues)row.strengths.push('handoff');
  if(first.pass&&Object.values(first.local).some(v=>v>1))row.strengths.push('check');
  for(const code of row.offered){
   const ok=positive(code)?first.pass:!row.initial.includes(code);
   if(!ok)stat(group,code).recur++;
   else if(first.pass)stat(group,code).clean++;
  }
  for(const code of new Set([...flags.flat(),...row.strengths])){
   if(!allowed(s,code))continue;
   const item=stat(group,code);item.seen++;
   // Compare to the actual base of each repair. A long retry chain gets one vote per strategy per board.
   const byMode=new Map();
   for(const q of rounds.slice(1)){
    if(!flags[q.base].includes(code)||!Object.hasOwn(repairs,q.mode))continue;
    const fixed=!flags[q.n].includes(code)&&q.pass&&!flags[q.n].some(k=>!flags[q.base].includes(k));
    byMode.set(q.mode,fixed);
   }
   for(const [mode,ok] of byMode){
    const r=item.repairs[mode]??={good:0,bad:0};
    if(ok&&e.final&&!row.last.includes(code)&&!e.regressions.length){
     r.good++;row.repaired.push({code,mode});
    }else r.bad++;
   }
  }
 }
 return {rows,next};
}
module.exports={actions,repairs,issues,select,advice,summarize,key};
