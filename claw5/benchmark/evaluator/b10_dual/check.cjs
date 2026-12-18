// Local HTML smoke test, no browser required.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const dir=process.argv[2], html=fs.readFileSync(path.join(dir,'index.html'),'utf8')
const elements={}
for(const [,id]of html.matchAll(/ id="(\w+)"/g))elements[id]={innerHTML:'',value:'',checked:false}
for(const [,file] of html.matchAll(/href="([^"]+)"/g))assert(fs.existsSync(path.join(dir,file)),file)
const env={document:{getElementById(id){assert(elements[id]);return elements[id]}}}
elements.pick.value='balanced';elements.part.value='5';elements.layer.value='0'
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],env)
function verify(){
 const content=elements.panels.innerHTML
 assert.equal(content.split('<svg').length,4)
 assert(!/undefined|NaN|Infinity/.test(content))
 assert(content.includes('<path'))
}
verify()
for(let mode of ['5','8','camera','all']){
 elements.part.value=mode;elements.part.onchange()
 for(let k of ['balanced','compact','joint'])for(let layer of ['0','1','2']){
  elements.layer.value=layer;elements.pick.value=k;elements.context.checked=layer!=='0'
  elements.layer.onchange();verify()
 }
}
elements.reset.onclick()
for(let name of ['LCD_CS','CS','LCD_RST','LCD_CD','LCD_BLK']){
 elements.net.value=name;elements.net.onchange();verify()
 const listed=new Set([...elements.panels.innerHTML.matchAll(/<title>([^<]+)<\/title>/g)].map(x=>x[1]))
 assert.deepEqual([...listed],[name])
}
for(let k of ['ctrl','module','whole','camera','outside','lengths'])assert(elements[k].innerHTML.includes('<table>'))
console.log('Three panels, 36 layer/group combinations, individual controls and local links OK')
