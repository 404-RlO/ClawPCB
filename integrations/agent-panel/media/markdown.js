'use strict';
// Deliberately small Markdown subset. All source text remains inert DOM text.
function renderMarkdown(target, value){
  const make=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;};
  function inline(parent,text,depth=0){
    if(depth>4){parent.append(make('span',text));return;}
    const pattern=/(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\n]+\*)/g;
    let offset=0;
    for(const match of text.matchAll(pattern)){
      if(match.index>offset)parent.append(make('span',text.slice(offset,match.index)));
      const token=match[0],code=token.startsWith('`'),bold=token.startsWith('**')||token.startsWith('__');
      const node=make(code?'code':bold?'strong':'em'),width=bold?2:1;
      if(code)node.textContent=token.slice(1,-1);else inline(node,token.slice(width,-width),depth+1);
      parent.append(node);offset=match.index+token.length;
    }
    if(offset<text.length)parent.append(make('span',text.slice(offset)));
  }
  const cells=line=>line.trim().replace(/^\|/,'').replace(/\|$/,'').split(/(?<!\\)\|/).map(s=>s.trim().replace(/\\\|/g,'|'));
  const divider=line=>{const row=cells(line);return row.length>0&&row.every(c=>/^:?-{3,}:?$/.test(c));};
  const lines=String(value??'').replace(/\r\n?/g,'\n').split('\n');
  target.replaceChildren();target.classList.add('markdown');
  for(let i=0;i<lines.length;){
    const line=lines[i];
    if(!line.trim()){i++;continue;}
    if(/^\s*```/.test(line)){
      const content=[];i++;while(i<lines.length&&!/^\s*```/.test(lines[i]))content.push(lines[i++]);if(i<lines.length)i++;
      const pre=make('pre');pre.append(make('code',content.join('\n')));target.append(pre);continue;
    }
    if(line.includes('|')&&i+1<lines.length&&divider(lines[i+1])){
      const table=make('table'),head=make('tr'),columns=cells(line);
      for(const cell of columns){const th=make('th');inline(th,cell);head.append(th);}table.append(head);i+=2;
      while(i<lines.length&&lines[i].includes('|')&&lines[i].trim()){
        const row=make('tr'),values=cells(lines[i++]);
        for(let col=0;col<columns.length;col++){const td=make('td');inline(td,values[col]||'');row.append(td);}table.append(row);
      }
      target.append(table);continue;
    }
    // Models sometimes emit consecutive label/value rows without a header rule.
    if(/^\s*\|.+\|\s*$/.test(line)&&i+1<lines.length&&/^\s*\|.+\|\s*$/.test(lines[i+1])){
      const table=make('table');
      while(i<lines.length&&/^\s*\|.+\|\s*$/.test(lines[i])){
        const row=make('tr');for(const value of cells(lines[i++])){const td=make('td');inline(td,value);row.append(td);}table.append(row);
      }
      target.append(table);continue;
    }
    const heading=/^\s{0,3}#{1,6}\s+(.+)$/.exec(line);
    if(heading){const node=make('h3');inline(node,heading[1]);target.append(node);i++;continue;}
    const list=/^\s*(?:([-+*])|\d+[.)])\s+(.+)$/.exec(line);
    if(list){
      const ordered=!list[1],node=make(ordered?'ol':'ul');
      if(ordered)node.start=Number(line.trim().match(/^\d+/)[0]);
      while(i<lines.length){const item=/^\s*(?:([-+*])|\d+[.)])\s+(.+)$/.exec(lines[i]);if(!item||!item[1]!==ordered)break;const li=make('li');inline(li,item[2]);node.append(li);i++;}
      target.append(node);continue;
    }
    if(/^\s*>\s?/.test(line)){const quote=make('blockquote');inline(quote,line.replace(/^\s*>\s?/,''));target.append(quote);i++;continue;}
    const paragraph=make('p');inline(paragraph,line);target.append(paragraph);i++;
  }
}
