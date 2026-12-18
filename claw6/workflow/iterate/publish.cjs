'use strict';
// Link a completely written file once. Two simultaneous last-board callbacks may publish identical results.
const {fs,j,home,assert}=require('./lib.cjs');
function publish(dest,value){
 const body=typeof value==='string'?value:JSON.stringify(value,null,2)+'\n';
 fs.mkdirSync(j(home,'runs'),{recursive:true});
 const tmp=j(home,'runs','.pending-'+require('node:crypto').randomUUID());
 fs.writeFileSync(tmp,body,{flag:'wx'});
 try{
  try{fs.linkSync(tmp,dest)}
  catch(e){
   if(e.code!=='EEXIST')throw e;
   assert.equal(fs.readFileSync(dest,'utf8'),body,'conflicting publication: '+dest);
  }
 }finally{fs.unlinkSync(tmp)}
}
module.exports={publish};
