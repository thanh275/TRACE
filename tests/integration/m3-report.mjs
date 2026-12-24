// Offline unit test for the report's projection and export, no browser or network.
import {readFileSync} from "node:fs";
import {join} from "node:path";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";

const read=extension=>readFileSync(join(process.argv[2]||"evidence/m3","TRACE_M3."+extension),"utf8");
const html=read("html"),data=JSON.parse(read("json"));
const script=html.split("<script>")[1].split("</script>")[0];
const downloads=[];
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.textContent=''}
  append(x){this.children.push(x)}
  replaceChildren(){this.children=[]}
  click(){downloads.push(this.href)}
  cloneNode(){return this}
  querySelectorAll(s){assert.equal(s,'script,details,header div');return []}
  get outerHTML(){
    return "<"+this.tag+">"+this.textContent+this.children.map(x=>x.outerHTML).join("")+"</"+this.tag+">"
  }
}
const elements=Object.fromEntries(['selector','choices','preview','html','json'].map(k=>[k,new Element(k)]));
const document={createElement:t=>new Element(t),getElementById:k=>elements[k],documentElement:elements.preview};
const context={document,Blob,URL:{createObjectURL:b=>b},setTimeout:()=>{}};
runInNewContext(script,context);
const fields=Object.keys(data.runs[0]);
const boxes=elements.choices.children.map(x=>x.children[0]);
assert.equal(fields.length,boxes.length);
elements.json.onclick();
assert.deepEqual(JSON.parse(await downloads.pop().text()),data);
for(let i=0;i<boxes.length;i++){
  boxes[i].checked=fields[i]==='duration';boxes[i].onchange()
}
elements.json.onclick();elements.html.onclick();
const partial=await downloads.pop().text();
assert.ok(partial.includes("Dự kiến")&&!partial.includes("Bắt đầu")&&!partial.includes("btcusdt@"));
const projected=JSON.parse(await downloads.pop().text());
assert.deepEqual(projected.runs,data.runs.map(r=>({duration:r.duration})));
for(const box of boxes){box.checked=false;box.onchange()}
assert.ok(elements.json.disabled&&elements.html.disabled);
assert.ok(!html.includes('@@')&&!html.includes('http:')&&!html.includes('https:'));
assert.ok(!data.runs.some(r=>["quote","bids","asks","id","buy","sell","extraBuy","extraSell"].some(k=>k in r)));
console.log("PASS M3 report",data.runs.length,"runs,",fields.length,"fields, matching JSON, preview, reduced export and zero fields disabled");
