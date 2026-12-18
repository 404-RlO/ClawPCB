async (...commands)=>{
 const wd=load("wd"), actor=load("actor")
 if(!wd||!actor)throw Error("set wd and actor")
 const cmd=async a=>{
  if(!a.every(x=>/^[a-zA-Z0-9_.,\/-]+$/.test(x)))throw Error("use simple arguments")
  const r=await tools.exec_command({workdir:wd,cmd:"node vision.cjs "+[actor,...a].join(" "),max_output_tokens:45000,yield_time_ms:30000})
  let res=r.output,done=r
  while(done.session_id){done=await tools.write_stdin({session_id:done.session_id,chars:"",yield_time_ms:10000,max_output_tokens:45000});res+=done.output}
  if(done.exit_code!==0)throw Error(res.slice(-400))
  return res
 }
 for(const item of commands){
  const v=JSON.parse(await cmd(item.trim().split(/\s+/)))
  text([v.tag,v.mode,v.base||"-",v.show.length,"reuse",v.reused,...(v.outside.length?["changes beyond region",v.outside]:[])])
  for(const p of v.show){
   const data=await tools.view_image({path:p.path})
   text([p.face,p.box]);image(data.image_url)
  }
  if(v.show.length)await cmd(["ack",...v.show.map(p=>p.id)])
 }
}
