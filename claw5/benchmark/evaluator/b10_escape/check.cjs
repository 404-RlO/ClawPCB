const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const dir=process.argv[2],html=fs.readFileSync(path.join(dir,'index.html'),'utf8'),m=JSON.parse(fs.readFileSync(path.join(dir,'metrics.json'),'utf8'))
const el={}
for(const [,id] of html.matchAll(/ id="(\w+)"/g))el[id]={value:'',innerHTML:'',checked:false}
for(const [,file] of html.matchAll(/href="([^"]+)"/g))assert(fs.existsSync(path.join(dir,file)),file)
el.pick.value='F';el.zoom.value='0';el.layer.value='0'
const env={document:{getElementById(id){assert(el[id]);return el[id]}}}
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],env)
for(const group of ['whole','nets','local'])assert(el[group].innerHTML.includes('<table>'))
for(const key of ['F','S'])for(const zoom of ['0','1','2','3'])for(const l of ['0','1','2']){
 el.layer.value=l;el.zoom.value=zoom;el.pick.value=key;el.context.checked=zoom==='1'
 el.layer.onchange()
 assert.equal(el.panels.innerHTML.split('<svg').length,4)
 assert(!/undefined|NaN|Infinity/.test(el.panels.innerHTML))
}
el.reset.onclick()
for(const v of ['LCD_CS','LCD_RST','LCD_CD','LCD_BLK','CS','VDD','C_PWDN','C_VSYNC','CAM','SPI','ALL']){
 el.net.value=v;el.net.onchange()
 assert(el.panels.innerHTML.includes('<path'))
 if(!['CAM','SPI','ALL'].includes(v))assert(el.panels.innerHTML.includes('<title>'+v+'</title>'))
}
assert(m.F.hv>85&&m.F.long<m.T.long&&m.F.ctrl_long===0)
assert(m.F.per_net.LCD_CS.length<m.T.per_net.LCD_CS.length)
assert(m.F.control.span5>=m.T.control.span5&&m.F.control.parallel_pct>=m.T.control.parallel_pct)
assert.deepEqual(m.F.camera,m.T.camera)
console.log('24 views, 11 net selections, file links and F245L acceptance checks passed.')
