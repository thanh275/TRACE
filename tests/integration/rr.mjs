import ts from 'typescript'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const code=['simulation','rr','comparison'].map(k=>readFileSync('apps/desktop/src/'+k+'.ts','utf8')).join('\n')
const {rr,model}=Function(ts.transpile(code,{target:ts.ScriptTarget.ES2021})+';return {rr:RR,model:ModelReplay}')()
const t=Object.freeze({product:'spot',symbol:'BTCUSDT',key:'spot-BTCUSDT',paper:false,capital:1000000,risk:100,feeBp:10,sellBp:20,slipBp:2})
const d=Object.freeze({side:1,time:60,rr:1,distance:2,origin:'history',mode:'off'})
const rows=[[60,100,103,99,102],[120,102,105,101,104],[180,104,107,103,106]]
const read=async (a,b)=>rows.filter(r=>a<=r[0]&&r[0]<b)
assert.deepEqual(rr.levels('1 1,5 2.75'),[1,1.5,2.75])
for(const bad of ['','0','-1','3.4.1','1 1,0','2;2','1 2 3 4 5 6','Infinity','1e2'])assert.throws(()=>rr.levels(bad))
const [test]=await rr.simulate(t,[d],[2,3],3600,240,read)
assert(test.common)
const [a,b,c]=test.variants
assert.deepEqual([a.exit,b.exit,c.exit],[102,104,106])
assert.equal(a.amount,c.amount)
assert.equal(a.price,100)
assert.equal(c.stop,98)
assert(Math.abs(a.risk-100)<1e-8)
assert(Math.abs(c.net-c.amount*(6-100*.0012-106*.0022))<1e-8)
assert.equal(rr.summarize([test])[0].variants[1].deltaR,b.r-a.r)
const [limited]=await rr.simulate(t,[d],[2,3],3600,180,read)
assert(!limited.common)
assert.equal(limited.variants[2].status,'Chưa chạm mức thoát')
assert.equal(rr.summarize([limited])[0].variants[0].meanR,null)
const groups=rr.summarize([test,limited,{...test,plan:{...d,origin:'current'}},{...test,plan:{...d,mode:'local'}}])
assert.deepEqual(groups.map(g=>[g.count,g.common]),[[2,1],[1,1],[1,1]])
assert.equal(rr.trial(t,d,[],1,60).status,'Chờ nến vào')
assert.equal(rr.trial(t,d,[],1,180).status,'Thiếu nến vào')
assert.equal(rr.trial(t,d,[rows[0],rows[2]],3,240).status,'Thiếu nến')
assert.equal(rr.trial(t,d,[[60,100,103,96,101]],1,120).status,'Chạm cả hai')
assert.equal(rr.trial(t,d,[rows[0],[120,95,96,93,94]],2,180).exit,95)
assert.equal(rr.trial({...t,product:'futures',short:true},d,rows,1,240).status,'Thiếu Mark Price M1')
assert.equal(rr.trial({...t,product:'metal',short:true},{...d,side:-1},[[60,100,101,97,98]],1,120).exit,98)
assert.equal(t.paper,false)
console.log('OK paired RR replay, exact costs, common samples, frozen cut, gaps, fees and provenance')

{
 const e={tab:{...t,paper:true},source:'Binance/spot',frame:900,cutoff:240}
 const f={at:60,side:1,trial:{time:120,received:105,origin:'current',distance:2,rr:1,reason:'ready'}}
 const records=await model.replay(e,[f],3600,read)
 assert.equal(records[0].price,102) // Ignore the high of the minute that began before the answer.
 assert.equal(records[0].exit,104)
 const missing=await model.replay(e,[f],3600,async()=>rows.slice(1))
 assert.equal(missing[0].net,undefined)
 const reject=async()=>{throw Error('must not read market data')}
 const skip=await model.replay(e,[{at:60},...['stale','spot','cost','neutral','off'].map(reason=>({...f,trial:{...f.trial,reason}}))],3600,reject)
 assert.equal(skip.length,6)
 assert(skip.every(row=>row.status&&!row.price))
 const g={...e,rows:records}
 assert.equal(model.stats([g,g])[0].common,1)
 for(const other of [{...g,frame:60},{...g,source:'Binance/futures'},{...g,rows:[{...records[0],trial:{...f.trial,time:180}}]}])
   assert.equal(model.stats([g,other])[0].common,0)
}
