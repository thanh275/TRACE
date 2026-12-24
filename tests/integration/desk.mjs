// Execute the same pure cursor helpers as the native UI. Never access the OS.
import assert from 'node:assert/strict'
import vm from 'node:vm'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const messages=[]
let hour=0
const ctx=vm.createContext({bind:()=>{},toast:s=>messages.push(s),Date:class{getHours(){return hour}getMinutes(){return 0}}})
vm.runInContext(ts.transpile(readFileSync('apps/desktop/src/desk.ts','utf8'),{target:ts.ScriptTarget.ES2021}),ctx)
assert.equal(ctx.filteredFlow(' Mua hay bán nhiều hơn? ').formula,'buy-sell')
assert.equal(ctx.filteredFlow('TỔNG khối lượng khớp?').formula,'buy+sell')
for(const q of ['','delta 100','mua bán tôi@abc.com','delta ABC','mua bán\\nkhớp','delta tài khoản','tổng delta','mua bán <script>','mua bán của Thanh','mua bán '+ 'tôi '.repeat(25)]) assert.equal(ctx.filteredFlow(q),null,q)
const candles=Array.from({length:90},(_,i)=>({time:i,c:10+Math.sin(i*.7)}))
assert.equal(ctx.similarPeriods(candles,16000,1).length,0)
const top=ctx.similarPeriods(candles,60000,1)
assert.equal(top.length,3)
assert.deepEqual(top,ctx.similarPeriods(candles.slice(0,60),60000,1))
for (const a of top){
 assert.ok(a.j+10<54)
 assert.equal(a.next,100*(candles[a.j+10].c/candles[a.j+5].c-1))
 for (const b of top)if(a!==b)assert.ok(Math.abs(a.j-b.j)>=11)
}
assert.equal(ctx.similarPeriods(candles.filter(c=>c.time!==58),60000,1).length,0)
for(hour=0;hour<24;hour++){
 ctx.deskNotices({symbol:'BTCUSDT',cfg:{quiet:true,from:1320,until:420},items:[{message:String(hour)}]})
}
assert.equal(messages.length,15)
assert.ok(messages[0].endsWith('7')&&messages.at(-1).endsWith('21'))
console.log('OK completed candles, gaps, disjoint matches, quiet hours across midnight')
