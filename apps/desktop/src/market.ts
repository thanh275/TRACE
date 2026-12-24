// Prices in cents (USDT), displayed sizes in thousandths of BTC.
function updateBook(){
 const m=state.frame.market
 const n=+el('levels').value
 const depth=el('depthRows')
 depth.innerHTML=''
 if(!(state.meta.mask&6))return
 const bid=m?.bid??m?.bids?.[0]?.[0],ask=m?.ask??m?.asks?.[0]?.[0]
 set('spread',bid!=null?'Chênh '+fmt((ask-bid)/100,2)+' USDT':'Đang chờ')
 set('topBid',bid!=null?fmt(bid/100,2):'—')
 set('topAsk',ask!=null?fmt(ask/100,2):'—')
 if(!(state.meta.mask&4))return
 if(!m?.ready){
    depth.innerHTML='<p class="warn">'+(m?'Đứt chuỗi độ sâu · Đã ẩn sổ cũ. Chờ ảnh mới.':'Chưa có sổ lệnh')+'</p>'
    return
 }
 const cap=Math.max(...m.bids.slice(0,n).concat(m.asks.slice(0,n)).map(r=>r[1]),1)
 const side=(r,buy)=>{
    const size='<span>'+fmt(r[1]/1000)+'</span>',price='<b>'+fmt(r[0]/100,2)+'</b>'
    return '<div class="'+(buy?'buy':'sell')+'" style="--depth:'+100*r[1]/cap+'%">'+(buy?size+price:price+size)+'</div>'
 }
 depth.innerHTML=m.bids.slice(0,n).map((r,i)=>'<div class="pair">'+side(r,true)+side(m.asks[i],false)+'</div>').join('')
}
function renderMarket(f:any){
 const v=f.volume, book=f.market
 const pct=v?100*v.buy/(v.buy+v.sell):0
 el('channelStatus').innerHTML=channelSummary(book)
 showIssue(f.incident)
 if(depthMode){
    plotDepth()
    set('ohlc','Khối lượng lũy kế theo giá · '+clock(f.at))
    if(state.meta.mask===4)set('price','Độ sâu')
 }
 set('flowDelta',v?'Δ '+(v.delta>0?'+':'')+fmt(v.delta)+' BTC':'—')
 el('flowDelta').className=v?.delta<0?'sell':'buy'
 set('flowBuy',v?'Mua '+fmt(v.buy):'Mua —')
 set('flowSell',v?'Bán '+fmt(v.sell):'Bán —')
 el('flowShare').style.width=pct+'%'
 el('flowBar').hidden=!v
 set('flowPct',v?fmt(pct,1)+'% mua · '+f.count+' giao dịch':'Chờ giao dịch đầu tiên')
 updateBook()
}
function flowLabel(b:any){
 return b?.buy==null?'':'   ·   Mua '+fmt(b.buy)+'   Bán '+fmt(b.sell)+' BTC'
}
function volumePane(data:Bar[],start:number,stop:number,X:(i:number)=>number,W:number,base:number,h:number){
 const max=data.slice(start,stop).reduce((n,b)=>Math.max(n,b.buy,b.sell),.001)
 const zero=base+h*.54,unit=(h*.42)/max, width=Math.max(1,Math.min(36,step*.72))
 ctx.save();ctx.beginPath();ctx.rect(0,base,W,h);ctx.clip()
 segment(0,base,W,base,grid);segment(0,zero,W,zero,'#34485a')
 for(let i=start;i<stop;i++){
    const x=X(i)-width/2
    ctx.fillStyle=mint;ctx.fillRect(x,zero,width,-data[i].buy*unit)
    ctx.fillStyle=red;ctx.fillRect(x,zero,width,data[i].sell*unit)
 }
 ctx.restore()
 word('Mua',W+9,base+14,mint);word('0 BTC',W+9,zero+4);word('Bán',W+9,base+h-4,red)
}
function volumeTV(lib:any,pane:number){
 for(const [key,sign,color] of [['buy',1,mint],['sell',-1,red]] as const){
    const series=chart.addSeries(lib.HistogramSeries,{color,priceLineVisible:false,lastValueVisible:false,priceFormat:{type:'price',precision:3,minMove:.001}},pane)
    series.setData(bars().map(b=>({time:b.time,value:b[key]*sign})))
    lines.push(series)
 }
}
