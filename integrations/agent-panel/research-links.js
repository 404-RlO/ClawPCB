'use strict';
// Only a user-clicked, previously returned public source may open externally.
function researchUrl(value){
  if(typeof value!=='string'||!value||value.length>8192)throw Error('来源地址无效');
  let decoded;try{decoded=decodeURIComponent(value);}catch{throw Error('来源地址无效');}
  if(/[\s\u0000-\u001f\u007f]/.test(value)||/[\u0000-\u001f\u007f]/.test(decoded)||/sk-[A-Za-z0-9_-]+/.test(decoded))throw Error('来源地址含控制字符或凭据');
  const url=new URL(value),host=url.hostname.replace(/\.$/,'').toLowerCase(),labels=host.split('.');
  if(!['http:','https:'].includes(url.protocol)||url.username||url.password||url.port||labels.length<2||
    labels.some(s=>!(/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/).test(s))||!/[a-z]/.test(labels.at(-1))||
    labels.every(s=>/^(?:0x[0-9a-f]+|[0-9]+)$/.test(s))||['local','localhost','internal','lan','test','invalid','example'].includes(labels.at(-1)))throw Error('仅可打开公开HTTP(S)文档来源');
  for(const key of url.searchParams.keys())if(['key','api_key','token','access_token','secret','password','authorization','auth'].includes(key.toLowerCase()))throw Error('来源地址含凭据参数');
  url.hostname=host;return url.href;
}
function registeredResearchUrl(history,project,value){
  const normalized=researchUrl(value);
  const found=history.some(event=>event.project===project&&(event.event==='research_sources'||event.event==='finished')&&
    (event.sources||event.research?.sources||[]).some(source=>{try{return researchUrl(source.url)===normalized;}catch{return false;}}));
  if(!found)throw Error('该来源不在当前工程的查询记录中，请重新查询');
  return normalized;
}
module.exports={researchUrl,registeredResearchUrl};
