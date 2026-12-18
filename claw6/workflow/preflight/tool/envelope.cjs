'use strict';
function envelope(d){
 let w=0,h=0;
 for(let [k,n,x,y,t,z,[kind,a,b]] of d.pads){
   if(kind==='POLY'){w=Math.max(w,...a.filter(Number.isFinite).map(Math.abs));h=Math.max(h,w);continue}
   if(t%180)[a,b]=[b,a];
   w=Math.max(w,Math.abs(x)+a/2);h=Math.max(h,Math.abs(y)+b/2);
 }
 return [w,h];
}
module.exports=envelope;
