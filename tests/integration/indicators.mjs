import {readFileSync} from 'node:fs'
import {spawnSync} from 'node:child_process'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {mkdtempSync,rmSync} from 'node:fs'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import ts from 'typescript'
const ref=JSON.parse(readFileSync('tests/fixtures/gold.json')).expected.basis
const ctx=vm.createContext({})
vm.runInContext(ts.transpile(readFileSync('apps/desktop/src/indicators.ts','utf8'),{target:ts.ScriptTarget.ES2021}),ctx)
const dir=mkdtempSync(join(tmpdir(),'trace-indicators-'))
const request=(op,other)=>JSON.stringify({op,v:1,gen:1,...other})
const input=[request('open',{gen:0,id:'L'}), ...Object.keys(ref).map(basis=>request('view',{basis,at:300000})),request('quit')].join('\n')+'\n'
try {
 const r=spawnSync(process.env.TRACE_TEST_CORE||'dist/M2-Build3/TRACE.app/Contents/MacOS/trace-core',[dir],{input,encoding:'utf8'})
 assert.equal(r.status,0,r.stderr)
 const frames=r.stdout.trim().split('\n').map(l=>JSON.parse(l)).slice(1,-1)
 assert.equal(frames.length,3)
 for(const {frame:{basis,bars}} of frames){
   const run=(k,n,series=bars)=>ctx.calc({k,n},series)
   const approx=(x,y)=>assert(Math.abs(x-y)<1e-8,String(x)+' / '+String(y))
   const last=k=>run(k,['SMA','EMA','WMA','BB','STD','KC','DC'].includes(k)?20:k==='MACD'?9:14).map(a=>a.at(-1))
   const expected=ref[basis].at_300s
   for(const [k,n] of [['SMA',20],['EMA',20],['RSI',14]]){
     assert.equal(last(k)[0].toFixed(8),expected[k.toLowerCase()+n])
     assert.equal(Number.isNaN(run(k,n,bars.slice(0,n-1))[0].at(-1)),true)
   }
   for(const k of ['SMA','EMA','RSI','WMA','HMA','BB','KC','DC','STD','ATR','MACD','STOCH','W%R','CCI','MOM','ROC']){
     const n=k==='MACD'?9:14
     const full=run(k,n)
     const short=run(k,n,bars.slice(0,150))
     full.forEach((a,i)=>{assert.equal(a.length,300);assert(Number.isFinite(a.at(-1)));assert.deepEqual(a.slice(0,150),short[i])})
   }
   const tail=bars.slice(-20),c=tail.at(-1).c
   approx(last('WMA')[0],tail.reduce((s,b,i)=>s+(i+1)*b.c,0)/210)
   approx(last('DC')[0],Math.max(...tail.map(x=>x.h)))
   approx(last('DC')[1],Math.min(...tail.map(x=>x.l)))
   approx(last('STD')[0],Math.sqrt(tail.reduce((s,b)=>s+(b.c-last('SMA')[0])**2,0)/20))
   approx(last('BB')[1]-last('BB')[2],4*last('STD')[0])
   approx(last('KC')[0],last('EMA')[0])
   approx(last('MACD')[2],last('MACD')[0]-last('MACD')[1])
   approx(last('STOCH')[0]-100,last('W%R')[0])
   approx(last('ROC')[0],100*last('MOM')[0]/bars.at(-15).c)
   console.log(basis,'R18 reference match',JSON.stringify(expected),'| 16 finite + prefix 150/300 OK')
 }
}finally{rmSync(dir,{recursive:true,force:true})}

const ramp=Array.from({length:60},(_,i)=>({c:i+1,h:i+2,l:i,buy:2,sell:1}))
const study=(k,series=ramp,n=4)=>ctx.calc({k,n},series)[0]
const target={DEMA:60,TEMA:60,TRIX:100/54.5,CMO:100,MFI:100,CMF:0,VWMA:58.5,DELTA:4,OBV:177,CVD:60}
for(const [k,last] of Object.entries(target)){
 const values=study(k)
 assert.ok(Math.abs(values.at(-1)-last)<1e-8,k+' ramp result '+values.at(-1))
 assert.deepEqual(values.slice(0,23),study(k,ramp.slice(0,23)),k+' rewind')
}
for(const k of ['MFI','CMF','VWMA','DELTA','CVD','OBV']){
 assert.ok(study(k,ramp.map(({buy,sell,...bar})=>bar)).every(Number.isNaN),k+' missing volume')
}
const change=[{c:10,l:9,h:11,buy:1,sell:2},{c:8,l:7,h:9,buy:0,sell:4},{c:9,l:8,h:10,buy:2,sell:0}]
for(const [k,last] of Object.entries({OBV:-2,CVD:-3,DELTA:-2,VWMA:50/6,MFI:36,CMO:-100/3})){
 assert.ok(Math.abs(study(k,change,2).at(-1)-last)<1e-8,k+' changing sign')
}
console.log('OK 10 new studies, ramp, reversal, rewind and unavailable volume')

const extra='RMA TRIMA ZLEMA ALMA LINREG MIDPOINT MEDIAN HL2 TYP PPO APO DPO NATR BBW BBP AROON SLOPE BOP ER CHOP RANGE HV RVI ADL PVT EFI VR VOSC BUYSELL'.split(' ')
const rising=ramp.map((q,i)=>({...q,o:i+0.25}))
for(const k of extra){
 const full=study(k,rising)
 assert.equal(full.length,rising.length,k)
 assert.ok(Number.isFinite(full.at(-1)),k)
 assert.deepEqual(full.slice(0,33),study(k,rising.slice(0,33)),k+' rewind')
 if(extra.indexOf(k)>=23)assert.ok(study(k,rising.map(({buy,sell,...x})=>x)).every(Number.isNaN),k)
}
for(const [k,expected] of Object.entries({SLOPE:1,LINREG:60,ER:1,TRIMA:58.5,MIDPOINT:58.5,MEDIAN:58.5,AROON:100,RANGE:5,VR:1,VOSC:0,BUYSELL:200/3,ADL:0,BOP:.375,EFI:3,APO:7})){
  assert.ok(Math.abs(study(k,rising).at(-1)-expected)<1e-7,k)
}
console.log('OK',extra.length,'additional indicators, independent values, volume permissions and rewind')
