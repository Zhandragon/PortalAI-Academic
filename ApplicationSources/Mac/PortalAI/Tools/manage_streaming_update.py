"""Install, enable, disable or uninstall the optional streaming v2 extension.

No model downloads, model conversion or inference tests are performed.
"""
import argparse
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'Tools')]

def record(root):
    from install_native_streaming import catalog,runtime_key
    row=catalog(root).get('runtimes_v2',{}).get(runtime_key())
    if not row:raise RuntimeError('Streaming v2 is not packaged for this operating system and architecture')
    return row

def status(root=ROOT):
    from streaming_acceleration import load
    row=record(root);target=Path(root)/row['directory']
    installed=all((target/r['path']).is_file() and (target/r['path']).stat().st_size==r['bytes'] for r in row['members'])
    return {'installed':installed,'settings':load(root),'directory':str(target),
            'validation':'Experimental; limited Windows checks, broad hardware and performance acceptance pending'}

def install(root=ROOT):
    # Reuse the hash-pinned archive extractor with an explicit v2 record. The
    # old runtime directory is never overwritten and activation stays separate.
    from install_native_streaming import install_runtime_record, install_runtime
    install_runtime(root)  # Keep the previous engine available for immediate disable/rollback.
    return install_runtime_record(record(root),root)

def enable(value,root=ROOT):
    from streaming_acceleration import save
    if value and not status(root)['installed']:raise RuntimeError('Install streaming v2 before enabling it')
    return save(root,{'enabled':bool(value)})

def active(root):
    wanted=str((Path(root)/'Runtime/NativeStreamingV2').resolve()).casefold()
    if os.name=='nt':
        script="Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress"
        result=subprocess.run(['powershell','-NoProfile','-NonInteractive','-Command',script],
            capture_output=True,text=True,check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
        rows=json.loads(result.stdout or '[]');rows=[rows] if isinstance(rows,dict) else rows
        return any(str(row.get('ExecutablePath') or '').casefold().startswith(wanted+os.sep) for row in rows)
    if platform.system()=='Linux':
        for proc in Path('/proc').glob('[0-9]*/exe'):
            try:
                if str(proc.resolve()).casefold().startswith(wanted+'/'):return True
            except OSError:continue
        return False
    result=subprocess.run(['ps','-axo','command='],capture_output=True,text=True,check=True,timeout=15)
    return wanted+'/' in result.stdout.casefold()

def uninstall(root=ROOT):
    from installer_core import checked_path
    from install_native_streaming import sha
    row=record(root);root=Path(root).resolve();target=checked_path(root,row['directory'])
    if target.parent != checked_path(root,'Runtime/NativeStreamingV2'):raise RuntimeError('Unexpected extension directory')
    if active(root):raise RuntimeError('Stop the running streaming v2 model before uninstalling the extension')
    expected={r['path']:r for r in row['members']}
    if target.exists():
        if any(p.name not in expected or not p.is_file() or p.is_symlink() for p in target.iterdir()):
            raise RuntimeError('Extension contains unrecognized files; nothing was removed')
        for name,item in expected.items():
            path=checked_path(target,name)
            if path.exists() and (path.stat().st_size!=item['bytes'] or sha(path)!=item['sha256']):
                raise RuntimeError('Extension file differs from the installed release: '+name)
    enable(False,root)
    # Delete only exact, verified members. No recursive deletion or model paths.
    if target.exists():
        for name in expected:
            path=checked_path(target,name)
            if path.exists():path.unlink()
        target.rmdir()
    return {'uninstalled':True,'previous_engine_preserved':True,'models_preserved':True,'settings_preserved':True}

def rollback(root=ROOT):
    import portable_update as update
    root=Path(root).resolve();current=update.version(root)
    if current!='2026.12.01-Desktop-r92':raise RuntimeError('Rollback is limited to the installed r92 update')
    candidates=[]
    for path in (root/'Maintenance/Updates').glob('*/journal.json'):
        journal=update.read_json(path)
        if journal.get('state')=='complete' and journal.get('to_version')==current:candidates.append((path.stat().st_mtime_ns,journal))
    if not candidates:raise RuntimeError('No previous application backup exists. Disable/uninstall the extension instead.')
    journal=max(candidates,key=lambda item:item[0])[1]
    with update.closed_guard(root,root):
        # Preflight all source identities before changing any application file.
        recovery=update.path(root,journal['recovery'])
        for row in journal['files']:
            path=update.path(root,row['path']);actual=update.sha(path) if path.exists() else None
            if actual not in (row['before'],row['sha256']):raise RuntimeError('Rollback conflict: '+row['path'])
            if row['before'] and update.sha(update.path(recovery,row['path']))!=row['before']:
                raise RuntimeError('Rollback backup differs: '+row['path'])
        uninstall(root)
        update.write_json(update.path(root,update.PENDING),journal)
        update.restore(root,journal)
    return {'rolled_back_to':journal['from_version'],'models_preserved':True}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    for option in ('status','install','enable','disable','uninstall','rollback','choose'):group.add_argument('--'+option,action='store_true')
    args=parser.parse_args()
    if args.choose:
        import tkinter as tk
        sys.path.insert(0,str(ROOT/'ControlCenter'))
        from streaming_acceleration_ui import open_settings
        app=tk.Tk();app.withdraw();window=open_settings(app,ROOT);app.wait_window(window);app.destroy();return
    if args.rollback:result=rollback()
    elif args.install:result=install()
    elif args.enable:result=enable(True)
    elif args.disable:result=enable(False)
    elif args.uninstall:result=uninstall()
    else:result=status()
    print(json.dumps(result,indent=2))
if __name__=='__main__':main()
