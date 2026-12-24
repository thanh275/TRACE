import ts from 'typescript'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const code=readFileSync('apps/desktop/src/simulation.ts','utf8')
const sim=Function(ts.transpile(code,{target:ts.ScriptTarget.ES2021})+';return Sim')()
let tab={capital:1000000,paper:true,frame:60,key:'a',risk:100,short:false,notify:true,rrMode:'fixed',rr:200}
assert(!sim.canNotify(tab,300)&&sim.canNotify(tab,60)&&sim.canNotify(tab,900))
const rows=Array.from({length:22},(_,i)=>[60*i,100,101,99,i===20?102:100])
rows[20][2]=103
assert.equal(sim.aggregate(rows,300).length,4)
assert.equal(sim.aggregate(rows.filter(x=>x[0]!==60),300).length,3)
const [sig]=sim.ideas(tab,rows)
assert.equal(sig.time,1260);assert.equal(sig.rr,2)
assert.equal(sim.ideas({...tab,rrMode:'minimum',rr:300},rows)[0].rr,3)
assert.equal(sim.ideas({...tab,rrMode:'auto',rr:null},rows)[0].rr,1)
function play(extra,signals=[sig]){
 return sim.replay(10000,new Map([['a',[...rows,...extra]],['b',rows]]),signals)
}
assert.equal(play([[1320,100,106,100,101]])[0].pnl,200)
assert.equal(play([[1320,97,106,96,103]])[0].pnl,-150)
assert.equal(play([[1320,100,106,96,103]])[0].status,'Chạm cả hai')
assert.equal(play([[1380,100,106,100,101]])[0].status,'Thiếu nến')
assert.equal(play([], [{...sig,side:-1}]).length,0)
assert.equal(play([[1320,100,101,95,100]], [{...sig,side:-1,tab:{...tab,short:true}}])[0].pnl,200)
assert.equal(play([], [sig,sig]).length,1)
assert.equal(play([], [sig,{...sig,tab:{...tab,key:'b',risk:1000}}]).reduce((n,t)=>n+t.entry*t.qty,0),10000)
console.log('simulation OK')
const synthetic=Array.from({length:500},(_,i)=>[i*60,100+i,102+i,99+i,101+i,5,3])
assert.equal(sim.infer(tab,synthetic.slice(-30)).status,'short')
assert.equal(sim.infer(tab,synthetic.filter((_,i)=>i!==475)).status,'short')
const rising=sim.infer(tab,synthetic)
assert.equal(rising.side,1)
assert.equal(rising.rr,2)
assert(rising.stop<rising.entry&&rising.entry<rising.target)
assert(rising.qty*rising.entry<=tab.capital/100||tab.capital===undefined)
const falling=synthetic.map(([s,o,h,l,c,v,b])=>[s,1000-o,1000-l,1000-h,1000-c,v,v-b])
assert.equal(sim.infer(tab,falling).side,0)
assert.equal(sim.infer({...tab,short:true},falling).side,-1)
assert.equal(sim.infer(tab,synthetic.map(([t])=>[t,100,100,100,100])).side,0)
console.log('similarity OK')
const charged=play([[1320,100,109,99,108]], [{...sig,tab:{...tab,feeBp:10,slipBp:10}}])[0]
assert.ok(charged.qty<50)
assert.ok(Math.abs(charged.pnl-((charged.exit-charged.entry)-(charged.exit+charged.entry)*.002)*charged.qty)<1e-8)
console.log('fee and slippage in reference replay OK')

const futures={...tab,symbol:'BTCUSDT',product:'futures',feeBp:5,sellBp:5,leverage:5,short:true,risk:500}
const shortIdea={...sig,tab:futures,side:-1,distance:0.5}
const fill=play([[1320,100,100,98,99,1,1,[100,100,98,99,0,0]]],[{...shortIdea,time:1320}])[0]
assert(Math.abs(fill.qty-10000/20.05)<1e-8)
assert(Math.abs(fill.pnl-fill.qty*(1-0.05-0.0495))<1e-8)
assert(sim.margin(futures,100,fill.qty)<10000)
assert.equal(sim.leverage({...futures,product:'spot'}),1)
const riskOnly=play([],[{...shortIdea,tab:{...futures,risk:100}}])[0]
assert(Math.abs(riskOnly.qty*(0.5+0.05+0.05025)-100)<1e-8)
const pulse=Function(ts.transpile(readFileSync('apps/desktop/src/pulse.ts','utf8'),{target:ts.ScriptTarget.ES2021})+';return Pulse')()
assert.deepEqual(pulse.flow([[60,1,1,1,1,10,6],[120,1,1,1,1,10,8]]),{n:2,buy:14,sell:6,delta:8,ratio:70})
assert.equal(pulse.flow([[60,1,1,1,1]]),null)
assert.equal(pulse.book({bids:[[100,1]],asks:[[99,1]]}),null)
assert.equal(pulse.book({bids:[[99,3]],asks:[[100,1]]}).ratio,75)
const buy={price:'2',qty:'3',time:200000,isBuyerMaker:false}
assert.deepEqual(pulse.tape([buy,{...buy,time:0},{...buy,isBuyerMaker:true}],200010).map(x=>x.buy),[false,true])
console.log('Futures margin, fees, risk and market pulse OK')
assert.equal(sim.maintenance(futures,400000),1700)
const testIdea={...sig,time:1320,tab:{...futures,leverage:10},distance:25}
const first=[1320,100,101,99,100,1,1,[100,101,99,100,0.001,100]]
const second=[1380,100,101,99,100,1,1,[100,101,86,100,0.001,100]]
const forced=play([first,second],[testIdea])[0]
assert.equal(forced.status,'Thanh lý ước tính')
assert(Math.abs(forced.exit-90.1/.996)<1e-8)
assert(Math.abs(forced.carry+.1*forced.qty)<1e-8)
assert.equal(play([first.slice(0,7)],[testIdea])[0].pnl,undefined)
assert.equal(play([first,[...second.slice(0,7),[100,101,86,100]]],[testIdea])[0].status,'Chưa xác minh funding')
assert.equal(play([first,[1380,100,101,97,...second.slice(4)]],[{...testIdea,distance:2}])[0].pnl,undefined)
const wed=Date.parse('2026-12-16T22:00:00Z')/1000
assert.equal(sim.nights(wed,'XAUUSD'),3)
const gold={...sig,time:wed-60,tab:{...tab,symbol:'XAUUSD',product:'metal',swapLong:-5}}
const overnight=play([[wed-60,100,101,99,100],[wed,100,106,99,104]],[gold])[0]
assert.equal(overnight.carry,-7.5)
assert.equal(overnight.pnl,192.5)
