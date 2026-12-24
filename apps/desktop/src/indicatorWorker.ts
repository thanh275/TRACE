// The worker receives a private copy of confirmed bars once per chart.
// Only the last point is provisional. It is never appended to the source.
let historyBars:Bar[]=[],layers:{k:string,n:number}[]=[]
self.onmessage=({data})=>{
 if(data.history){historyBars=data.history;layers=data.layers;return}
 const bars=historyBars.concat(data)
 const values=layers.flatMap(layer=>calc(layer,bars).map(line=>line.at(-1)))
 self.postMessage({time:data.time,values})
}
