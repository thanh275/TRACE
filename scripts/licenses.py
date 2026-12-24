import os
import json, subprocess
from pathlib import Path
packages={}
for m in ['Cargo.toml','apps/desktop/src-tauri/Cargo.toml']:
    meta=json.loads(subprocess.check_output(['cargo','metadata','--offline','--locked','--format-version','1','--filter-platform','aarch64-apple-darwin','--manifest-path',m]))
    for p in meta['packages']:
        if p['source']:
            key=p['name']+' '+p['version']
            packages[key]=(p['license'] or 'see package',Path(p['manifest_path']).parent)
for name in ['lightweight-charts','typescript','fancy-canvas']:
    path=Path('node_modules')/name
    p=json.loads((path/'package.json').read_text())
    packages[name+' '+p['version']]=(p['license'],path)
licenses={}
out=Path(os.environ.get('TRACE_BUNDLE','dist/M2-Build3/TRACE.app'))/'Contents/Resources/NOTICE.txt'
with out.open('w') as f:
    print('TRACE · macOS arm64 · Rust / npm build and runtime inventory',file=f)
    print('TradingView Lightweight Charts™ v5.0.9 © 2025 TradingView, Inc. https://www.tradingview.com/ · Apache-2.0',file=f)
    print('Apple frameworks and system SQLite supplied by macOS. DuckDB 1.4.4 (MIT) is a separate test tool.',file=f)
    for name,(lic,d) in sorted(packages.items()):
        print(name,' | ',lic,file=f)
        for file in sorted(d.iterdir()):
            if file.is_file() and file.name.upper().startswith(('LICENSE','LICENCE','COPYING','NOTICE')):
                licenses.setdefault(file.read_text(errors='replace'),[]).append(name)
    for body,names in licenses.items():
        print('\n-----\n'+', '.join(names)+'\n'+body,file=f)
print(len(packages),'Rust/npm package versions,',len(licenses),'unique license or notice texts')
