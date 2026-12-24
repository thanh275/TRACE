const valid=Number.isFinite;
const needsVolume=(k:string)=>['VWMA','CMF','MFI','DELTA','CVD','OBV','ADL','PVT','EFI','VR','VOSC','BUYSELL'].includes(k)
const cumulative=(k:string)=>['CVD','OBV','ADL','PVT'].includes(k)
function calc({k,n},series:Bar[]){
const C=series.map(q=>q.c),windowed=(a,p,fn)=>a.map((v,i)=>{if(i<p-1)return NaN;let w=a.slice(i-p+1,i+1);return w.every(valid)?fn(w):NaN}),mean=w=>w.reduce((s,x)=>s+x,0)/w.length,ma=(a,p=n)=>windowed(a,p,mean),ema=(a,p=n,f=2/(p+1))=>{let e=NaN;return a.map((x,i)=>e=valid(e)?e+f*(x-e):i>=p-1?mean(a.slice(i+1-p,i+1)):NaN)},wma=(a,p)=>windowed(a,p,w=>w.reduce((s,x,j)=>s+(j+1)*x,0)*2/p/(p+1)),sub=(a,b)=>a.map((x,i)=>x-b[i]),range=()=>[windowed(series.map(q=>q.h),n,w=>Math.max(...w)),windowed(series.map(q=>q.l),n,w=>Math.min(...w))],std=()=>windowed(C,n,w=>{let avg=mean(w);return Math.sqrt(mean(w.map(x=>(x-avg)**2)))}),atr=()=>ema(series.map((q,i)=>i?Math.max(q.h-q.l,Math.abs(q.h-C[i-1]),Math.abs(q.l-C[i-1])):NaN),n,1/n);
if(['DEMA','TEMA','TRIX'].includes(k)){
 const a=ema(C),b=ema(a),c=ema(b)
 if(k==='DEMA')return [a.map((v,i)=>2*v-b[i])]
 if(k==='TEMA')return [a.map((v,i)=>3*v-3*b[i]+c[i])]
 return [c.map((v,i)=>c[i-1]?100*(v/c[i-1]-1):NaN)]
}
const sum=w=>w.reduce((a,x)=>a+x,0)
if(k==='RMA')return [ema(C,n,1/n)]
if(k==='TRIMA')return [ma(ma(C,Math.ceil(n/2)),Math.floor(n/2)+1)]
if(k==='ZLEMA')return [ema(C.map((x,i)=>2*x-C[i-Math.floor((n-1)/2)]))]
if(k==='ALMA'){
 const weights=Array.from({length:n},(_,i)=>Math.exp(-.5*((i-.85*(n-1))/(n/6))**2))
 return [windowed(C,n,w=>sum(w.map((x,i)=>x*weights[i]))/sum(weights))]
}
if(k==='LINREG'||k==='SLOPE')return [windowed(C,n,w=>{
 const center=(n-1)/2,slope=sum(w.map((x,i)=>x*(i-center)))*12/(n*(n*n-1))
 return k==='SLOPE'?slope:mean(w)+slope*center
})]
if(k==='MIDPOINT')return [windowed(C,n,w=>(Math.max(...w)+Math.min(...w))/2)]
if(k==='MEDIAN')return [windowed(C,n,w=>{w.sort((a,b)=>a-b);return (w[Math.floor(n/2)]+w[Math.floor((n-1)/2)])/2})]
if(k==='TYP'||k==='HL2')return [ma(series.map(b=>k==='HL2'?(b.h+b.l)/2:(b.h+b.l+b.c)/3))]
if(k==='PPO'||k==='APO'){
 const slow=ema(C,26),line=sub(ema(C,12),slow).map((x,i)=>k==='APO'?x:slow[i]?100*x/slow[i]:NaN)
 return [line,ema(line)]
}
if(k==='DPO')return [ma(C).map((x,i)=>C[i-Math.floor(n/2)-1]-x)]
if(k==='NATR')return [atr().map((x,i)=>C[i]?100*x/C[i]:NaN)]
if(k==='BBW'||k==='BBP'){
 const center=ma(C)
 return [std().map((s,i)=>k==='BBW'?(center[i]?400*s/center[i]:NaN):(s ? 0.5+(C[i]-center[i])/(4*s):NaN))]
}
if(k==='AROON')return ['h','l'].map(key=>windowed(series.map(b=>b[key]),n+1,w=>100*w.lastIndexOf((key==='h'?Math.max:Math.min)(...w))/n))
if(k==='BOP'||k==='RVI'){
 const diff=series.map(b=>b.c-b.o),spread=series.map(b=>b.h-b.l)
 if(k==='BOP')return [ma(diff.map((x,i)=>spread[i]?x/spread[i]:0))]
 const denominator=ma(spread)
 return [ma(diff).map((x,i)=>denominator[i]?x/denominator[i]:NaN)]
}
if(k==='ER')return [windowed(C,n+1,w=>{
 const length=sum(w.slice(1).map((x,i)=>Math.abs(x-w[i])))
 return length?Math.abs(w[n]-w[0])/length:0
})]
if(k==='CHOP'||k==='RANGE'){
 const [hi,lo]=range(),width=sub(hi,lo)
 if(k==='RANGE')return [width]
 const tr=series.map((b,i)=>Math.max(b.h,C[i-1])-Math.min(b.l,C[i-1]))
 return [windowed(tr,n,sum).map((x,i)=>width[i]?100*Math.log(x/width[i])/Math.log(n):NaN)]
}
if(k==='HV')return [windowed(C.map((x,i)=>Math.log(x/C[i-1])),n,w=>{const m=mean(w);return 100*Math.sqrt(sum(w.map(x=>(x-m)**2))/(n-1))})]
if(k==='CMO'){
 return [windowed(C.map((x,i)=>x-C[i-1]),n,w=>{
   const total=sum(w.map(Math.abs))
   return total?100*sum(w)/total:0
 })]
}
if(needsVolume(k)){
 if(series.some(b=>!valid(b.buy)||!valid(b.sell)))return [C.map(()=>NaN)]
 const volume=series.map(b=>b.buy+b.sell)
 if(k==='EFI')return [ema(volume.map((x,i)=>x*(C[i]-C[i-1])))]
 if(k==='VR'||k==='VOSC'){
   const slow=ma(volume,k==='VR'?n:n*2),fast=k==='VR'?volume:ma(volume)
   return [fast.map((x,i)=>slow[i]?(k==='VR'?x/slow[i]:100*(x/slow[i]-1)):NaN)]
 }
 if(k==='BUYSELL'){
   const all=ma(volume)
   return [ma(series.map(b=>b.buy)).map((x,i)=>all[i]?100*x/all[i]:NaN)]
 }
 if(cumulative(k)){
   let running=0
   return [series.map((b,i)=>{
     if(k==='ADL')running+=b.h===b.l?0:volume[i]*(2*b.c-b.h-b.l)/(b.h-b.l)
     else if(k==='PVT')running+=i&&C[i-1]?volume[i]*(C[i]/C[i-1]-1):0
     else running+=k==='CVD'?b.buy-b.sell:i===0?0:Math.sign(b.c-C[i-1])*volume[i]
     return running
   })]
 }
 if(k==='DELTA')return [windowed(series.map(b=>b.buy-b.sell),n,sum)]
 if(k==='MFI'){
   const t=series.map(b=>(b.h+b.l+b.c)/3)
   return [windowed(t.map((v,i)=>v*volume[i]*Math.sign(v-t[i-1])),n,w=>{
     const all=sum(w.map(Math.abs))
     return all?100*sum(w.filter(x=>x>0))/all:50
   })]
 }
 const weighted=series.map((b,i)=>volume[i]*(k==='VWMA'?b.c:b.h===b.l?0:(2*b.c-b.h-b.l)/(b.h-b.l)))
 const total=windowed(volume,n,sum)
 return [windowed(weighted,n,sum).map((x,i)=>total[i]?x/total[i]:NaN)]
}
if(k==='SMA')return [ma(C)];if(k==='EMA')return [ema(C)];if(k==='WMA')return [wma(C,n)];
if(k==='HMA')return [wma(sub(wma(C,Math.floor(n/2)).map(x=>x*2),wma(C,n)),Math.round(Math.sqrt(n)))];
if(k==='BB'||k==='KC'){let v=k==='BB'?ma(C):ema(C),d=k==='BB'?std():atr();return [v,v.map((x,i)=>x+2*d[i]),v.map((x,i)=>x-2*d[i])]}
if(k==='DC')return range();if(k==='ATR')return [atr()];if(k==='STD')return [std()];
if(k==='MACD'){let l=sub(ema(C,12),ema(C,26)),s=ema(l,n);return [l,s,sub(l,s)]}
if(k==='STOCH'||k==='W%R'){let [h,l]=range(),a=C.map((x,i)=>h[i]===l[i]?NaN:100*(x-l[i])/(h[i]-l[i]));return k==='STOCH'?[a,ma(a,3)]:[a.map(x=>x-100)]}
if(k==='RSI'){let d=C.map((x,i)=>x-C[i-1]),u=ema(d.map(x=>Math.max(x,0)),n,1/n),v=ema(d.map(x=>Math.max(-x,0)),n,1/n);return [u.map((x,i)=>x+v[i]===0?50:100*x/(x+v[i]))]}
if(k==='CCI')return [windowed(series.map(q=>(q.h+q.l+q.c)/3),n,w=>{let a=mean(w),d=mean(w.map(x=>Math.abs(x-a)));return d?(w[n-1]-a)/(.015*d):NaN})];
return [C.map((x,i)=>k==='MOM'?x-C[i-n]:100*(x/C[i-n]-1))]}
