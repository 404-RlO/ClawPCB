const fs=require("fs"),vm=require("vm"),assert=require("assert")
const page=fs.readFileSync("index.html","utf8")
const d=Object.fromEntries([...page.matchAll(/id="([^"]+)"/g)].map(([,id])=>[id,{value:'0',checked:false}]))
d.pick.value='V';d.net.value=''
vm.runInNewContext(page.split('<script>')[1].split('</script>')[0],{document:{getElementById:id=>d[id]}})
for(const k of ['local','whole','nets'])assert(!/undefined|NaN/.test(d[k].innerHTML))
for(const pick of ['X','Z','Y','V'])for(const z of ['0','1','2','3','4','5']){
 d.pick.value=pick;d.zoom.value=z;d.diags.checked=true;d.zoom.onchange();
 assert(!/undefined|NaN/.test(d.panels.innerHTML));assert(d.panels.innerHTML.includes(pick+'245L'))
 assert((d.panels.innerHTML.match(/<svg/g)||[]).length===3)
 assert(d.panels.innerHTML.includes('#62ebce'))
}
for(const n of ['DC','VDD','SPI','CAM','ALL']){d.net.value=n;d.net.onchange();assert(d.zoom.value==='3');assert(d.panels.innerHTML.includes('<path '))}
for(const [,p] of page.matchAll(/href="([^"]+)"/g))assert(fs.existsSync(p),p)
console.log('viewer passes',Object.keys(d))


d.pick.value='V'
d.zoom.value='1';d.zoom.onchange()
assert(d.panels.innerHTML.includes('0.2051'))
for(const [name,z] of [['0','6'],['CN5','7']]){
 d.net.value=name;d.net.onchange();assert(d.zoom.value===z)
 for(const l of ['0','1','2']){
  d.layer.value=l;d.layer.onchange()
  assert(!/undefined|NaN/.test(d.panels.innerHTML))
 }
}
d.reset.onclick();assert(d.pick.value==='V' && d.zoom.value==='0')

