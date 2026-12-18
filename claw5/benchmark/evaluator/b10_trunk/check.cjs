const fs=require('fs'), vm=require('vm'),assert=require('assert');
class Node {
 constructor(){this.children=[];this.style={};this.attrs={}}
 setAttribute(k,v){assert(!String(v).includes('NaN'));this.attrs[k]=v}
 add(v){this.children.push(v)}
 appendChild(e){this.add(e)}
 replaceChildren(){this.children=[]}
 insertRow(){let x=new Node;this.add(x);return x}
 getBoundingClientRect(){return {left:0,top:0,width:800,height:480}}
}
let nodes={};const document={getElementById:id=>nodes[id]??=new Node,createElement:()=>new Node,createElementNS:()=>new Node};
const html=fs.readFileSync('index.html','utf8');
for(let id of html.matchAll(/id="(.*?)"/g))document.getElementById(id[1]);
nodes.layer.value='0';
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document,Option:Node});
for(let i=0;i<2;i++)assert(nodes['g'+i].children.length>60);
assert.equal(nodes.runs.children.length,7);nodes.only.onclick();assert(nodes.g0.children.length>500);nodes.only.onclick();nodes.marks.onclick();nodes.vias.onclick();for(let b of nodes.pairs.children)b.onclick();
for(let b of nodes.modes.children)b.onclick();
assert.equal(nodes.v1.children.length,13);assert.equal(nodes.scores.children.length,4);for(let id of ['Reference',...['A','D'].flatMap(k=>[194,211,228,245,262,279].map(n=>k+n))]){nodes.v1.value=id;nodes.v1.onchange()}
nodes.layer.value='2';nodes.layer.onchange();nodes.net.value='C_HSYNC';nodes.net.onchange();nodes.g0.onwheel({preventDefault(){},clientX:400,clientY:300,deltaY:-1});assert.equal(nodes.g0.attrs.viewBox,nodes.g1.attrs.viewBox);nodes.reset.onclick();console.log('OK',nodes.modes.children.length,nodes.net.children.length,nodes.g0.children.length,nodes.g1.children.length);
