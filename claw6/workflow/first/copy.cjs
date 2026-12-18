'use strict';
// Node 18 fs.cpSync stats ancestors outside the workspace on Windows.
// Inputs are known snapshot paths. Never follow links or replace files.
const fs=require('node:fs'), {join}=require('node:path');
function copySnapshot(src,dst){
 const stat=fs.lstatSync(src);
 if(stat.isFile())return fs.copyFileSync(src,dst,fs.constants.COPYFILE_EXCL);
 if(!stat.isDirectory())throw Error('unsupported snapshot entry: '+src);
 fs.mkdirSync(dst);
 for(const name of fs.readdirSync(src))copySnapshot(join(src,name),join(dst,name));
}
module.exports=copySnapshot;
