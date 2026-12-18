'use strict';
function envelope(d){
 let w=0,h=0;
 for(let [k,n,x,y,t,z,[kind,a,b]] of d.pads){
   if(kind==='POLY'){w=Math.max(w,...a.filter(Number.isFinite).map(Math.abs));h=Math.max(h,w);continue}
   if(t%180)[a,b]=[b,a];
   w=Math.max(w,Math.abs(x)+a/2);h=Math.max(h,Math.abs(y)+b/2);
 }
 const c=d.footprint;
 if(c.startsWith('cap-smd_bd12'))h=Math.max(h,275);
 if(c.startsWith('cap-smd_bd6'))h=Math.max(h,135);
 if(c.startsWith('conn-th')){w+=50;h=Math.max(h,165)}
 if(c.startsWith('ind-'))h=Math.max(h,c.includes('11.5')?210:135);
 return [w+10,h+10];
}
module.exports=envelope;
