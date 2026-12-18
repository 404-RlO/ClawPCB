const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),path=require('path');
const dest=path.resolve(process.argv[2]);
const html=fs.readFileSync(path.join(dest,'index.html'),'utf8');
const ids=Object.fromEntries([...html.matchAll(/ id="(\w+)"/g)].map(a=>[a[1],{checked:true}]));
const c=vm.createContext({document:{getElementById:k=>ids[k]}});
const run=s=>vm.runInContext(s,c,{timeout:2000});
run(html.split('<script>')[1].split('</script>')[0]);
for(let i=0;i<4;i++){
 run('mode='+i+';draw()');
 assert(ids.pic.innerHTML.includes(['<rect','<image','<path','<path'][i]));
}
for(let i=0;i<run('near.length');i++){
 run('focus='+i+';draw()');assert(ids.pic.innerHTML.includes('#ffe487'));
}
for(const x of [ids.links.innerHTML,run("mode=1;focus=-1;draw();el('pic').innerHTML")])for(const [,file]of x.matchAll(/href="([^"]+)"/g))assert(fs.statSync(path.join(dest,file)).isFile(),file);
console.log(ids.title.textContent,ids.verdict.textContent,run('near.length'),'near entries, all modes and links OK')
