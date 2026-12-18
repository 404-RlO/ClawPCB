'use strict';
const fs=require('node:fs');
module.exports=function experience(){
 return fs.existsSync('experience.md')?fs.readFileSync('experience.md','utf8'):'';
};
