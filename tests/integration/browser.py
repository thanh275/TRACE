"""Build a browser-only UI fixture populated with snapshots emitted by the selected core."""
import json, tempfile, subprocess
from pathlib import Path
from test_core_path import core_path
base=Path('apps/desktop/dist')
with tempfile.TemporaryDirectory() as d:
    proc=subprocess.Popen([core_path(),d],stdin=-1,stdout=-1,text=True)
    def call(op,**kw):
        print(json.dumps({'v':1,'op':op,**kw}),file=proc.stdin,flush=True)
        return json.loads(proc.stdout.readline())
    snapshots={'home':call('init')}
    gen=0
    for i in 'LQT':
        snapshots[i]=call('open',id=i,gen=gen)
        gen+=1
        for at in {'L':[180000,300000],'Q':[1000,1200],'T':[1000]}[i]:
            for basis in ['mid','ask','bid'] if i!='T' else ['mid']:
                snapshots[i+str(at)+basis]=call('view',at=at,basis=basis,gen=gen)
                snapshots[i+str(at)+'raw']=call('inspect',time=(at//1000-1 if i=='L' else 0),gen=gen)
    call('quit')
    proc.wait()
js='''let snaps=%s,model=snaps.home
window.__TAURI_INTERNALS__={invoke:async(_, {payload:p})=>{
let m=model.meta?.id
switch(p.op){
case 'open':return model=snaps[p.id]
case 'view':return snaps[m+p.at+p.basis]
case 'inspect':return snaps[m+state.frame.at+'raw']
case 'home':return model=snaps.home
case 'init':return model
case 'metrics':return {market:0,ai:0,updates:0,windows:1}
default:return {}
}
}}'''%json.dumps(snapshots,ensure_ascii=False,separators=(',',':'))
html=(base/'index.html').read_text().replace('<link rel="stylesheet" href="lab.css">','<style>'+(base/'lab.css').read_text()+'</style>')
for f in ['chart','lab']:
    html=html.replace('<script src="'+f+'.js"></script>','<script>'+((js+'\n') if f=='lab' else '')+(base/(f+'.js')).read_text()+'</script>')
Path('.work/ui.html').write_text(html)
