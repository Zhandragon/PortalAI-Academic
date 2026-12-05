"""Install optional pinned native streaming assets onto this portable drive.

One final copy of each model: verified downloads are renamed on the same volume.
No host Python packages, model conversion or administrator changes are required.
"""
import argparse,hashlib,json,os,platform,shutil,sys,threading,time,uuid,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'Tools')]

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def catalog(root=ROOT):
    return json.loads((Path(root)/'Agent/streaming_downloads.json').read_text(encoding='utf-8'))

def runtime_key():
    return platform.system().lower()+'-'+platform.machine().lower()

def progress():
    last=[0.0]
    def update(label,done,total):
        now=time.monotonic()
        if now-last[0]>=5 or done==total:
            print(f'{label}: {done/1024**3:.2f}/{total/1024**3:.2f} GiB',flush=True);last[0]=now
    return update

def install_runtime(root=ROOT,*,family='streaming'):
    if family not in ('streaming','qwen4'):raise ValueError('Unknown native runtime family')
    record=catalog(root).get('runtimes_qwen4' if family=='qwen4' else 'runtimes',{}).get(runtime_key())
    if not record:raise RuntimeError('No portable streaming runtime is packaged for this OS and architecture')
    return install_runtime_record(record,root)

def install_runtime_record(record,root=ROOT):
    from installer_core import checked_path,fetch
    from runtime_policy import require_space
    root=Path(root)
    target=checked_path(root,record['directory'])
    expected={r['path']:r for r in record['members']}
    if target.exists():
        if all((target/name).is_file() and (target/name).stat().st_size==row['bytes'] and sha(target/name)==row['sha256'] for name,row in expected.items()):
            return {'installed':str(target),'reused':True}
        raise RuntimeError('An existing native runtime differs; update it with the reviewed application installer')
    require_space(root,record['bytes']+sum(r['bytes'] for r in expected.values())+1024**3)
    runtime_home=Path(record['directory']).parent.as_posix()
    if runtime_home not in ('Runtime/NativeStreaming','Runtime/NativeStreamingV2','Runtime/NativeQwen4'):
        raise ValueError('Unexpected native runtime namespace')
    cache=checked_path(root,runtime_home+'/.downloads')
    file=fetch(record,cache,threading.Event(),progress())
    stage=checked_path(root,runtime_home+'/.stage-'+uuid.uuid4().hex)
    stage.mkdir(parents=True)
    try:
        with zipfile.ZipFile(file) as archive:
            if set(archive.namelist())!=set(expected) or len(archive.namelist())!=len(expected):
                raise ValueError('Native runtime archive does not match the reviewed member list')
            for name,row in expected.items():
                if Path(name).name!=name or archive.getinfo(name).file_size!=row['bytes']:
                    raise ValueError('Invalid native runtime member')
                destination=checked_path(stage,name)
                with archive.open(name) as source,destination.open('xb') as output:shutil.copyfileobj(source,output,1024**2)
                if sha(destination)!=row['sha256']:raise ValueError('Native runtime checksum mismatch: '+name)
                if os.name!='nt':destination.chmod(0o755 if name=='llama-server' or '.so' in name or name.endswith('.dylib') else 0o644)
        target.parent.mkdir(parents=True,exist_ok=True);stage.rename(target)
        # Only this verified, hash-named installer cache entry is disposable.
        file.unlink()
        return {'installed':str(target),'reused':False}
    except BaseException:
        # Keep failed staging for inspection; no active runtime was overwritten.
        raise

def install_model(identifier,*,accepted=False,root=ROOT):
    from installer_core import checked_path,fetch
    from runtime_policy import require_space,atomic_json
    root=Path(root);models={m['id']:m for m in catalog(root)['models']}
    if identifier not in models:raise ValueError('Unknown optional streaming model')
    model=models[identifier]
    if accepted is not True:raise ValueError('Review the model license before downloading: '+model['license_url'])
    if (root/'Agent/academic_policy.py').is_file():
        from academic_policy import require_asset
        require_asset(model)
        for row in model['files']:require_asset(row)
    install_runtime(root,family=model.get('runtime_family','streaming'))
    required=sum(f['bytes'] for f in model['files'] if not (root/f['path']).is_file())
    require_space(root,required+1024**3)
    for row in model['files']:
        target=checked_path(root,row['path']);target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():
            if target.stat().st_size!=row['bytes'] or sha(target)!=row['sha256']:
                raise ValueError('Existing model differs; no file was overwritten: '+target.name)
            continue
        file=fetch(row,checked_path(target.parent,'.portalai-downloads'),threading.Event(),progress())
        # Cache and final model are siblings on the destination drive.
        file.rename(target)
    atomic_json(checked_path(root,'Maintenance/Imports/streaming-'+identifier+'.json'),
        {'schema':1,'verified':True,'model':model,'automatic_selection':False})
    return {'model':identifier,'verified':True,'automatic_selection':False}

def install_selection(selection,root=ROOT):
    if not isinstance(selection,dict) or not isinstance(selection.get('models',[]),list):
        raise ValueError('Invalid optional streaming selection')
    models=selection.get('models',[])
    known={m['id'] for m in catalog(root)['models']}
    if len(models)!=len(set(models)) or set(models)-known:raise ValueError('Unknown optional streaming model')
    if models and selection.get('accepted') is not True:raise ValueError('Review the selected model licenses first')
    if selection.get('runtime'):install_runtime(root)
    if selection.get('runtime_qwen4'):install_runtime(root,family='qwen4')
    if selection.get('runtime_v2'):
        from manage_streaming_update import install
        install(root)
    for model in models:install_model(model,accepted=True,root=root)

def choose(root=ROOT,*,download=True):
    import tkinter as tk
    from tkinter import ttk,messagebox
    data=catalog(root);available=runtime_key() in data['runtimes']
    app=tk.Tk();app.title('PortalAI optional native streaming');app.geometry('780x680')
    body=ttk.Frame(app,padding=20);body.pack(fill='both',expand=True)
    ttk.Label(body,text='Optional independent native streaming',font=('Segoe UI',16,'bold')).pack(anchor='w')
    ttk.Label(body,wraplength=730,text='Uses a bounded GPU expert cache with RAM/file backing. Driver support and available memory still matter. Large disk-backed models may take seconds or longer per output token. Nothing is selected automatically.').pack(fill='x',pady=10)
    runtime=tk.BooleanVar(value=False)
    ttk.Checkbutton(body,text='Install the native runtime for this OS and architecture',variable=runtime,state='normal' if available else 'disabled').pack(anchor='w')
    runtime_v2=tk.BooleanVar(value=False)
    ttk.Checkbutton(body,text='Also install streaming v2 beside it (experimental; disabled until enabled in Settings)',
        variable=runtime_v2,state='normal' if runtime_key() in data.get('runtimes_v2',{}) else 'disabled').pack(anchor='w')
    runtime_qwen4=tk.BooleanVar(value=False)
    qwen4_available=runtime_key() in data.get('runtimes_qwen4',{})
    ttk.Checkbutton(body,text='Install the Qwen4-compatible runtime beside the existing engines',
        variable=runtime_qwen4,state='normal' if qwen4_available else 'disabled').pack(anchor='w')
    selected={}
    for model in data['models']:
        value=tk.BooleanVar(value=False);selected[model['id']]=value
        model_available=qwen4_available if model.get('runtime_family')=='qwen4' else available
        ttk.Checkbutton(body,text=model['label'],variable=value,state='normal' if model_available else 'disabled').pack(anchor='w',pady=3)
        ttk.Label(body,text=model['license']+' · '+model['license_url'],wraplength=730).pack(anchor='w')
    accepted=tk.BooleanVar(value=False)
    ttk.Checkbutton(body,text='I reviewed the selected model licenses and am authorized to use them.',variable=accepted).pack(anchor='w',pady=12)
    result=[]
    def finish():
        models=[key for key,value in selected.items() if value.get()]
        if models and not accepted.get():messagebox.showerror('Model license review','Review the selected model licenses first.',parent=app);return
        result.append((runtime.get(),models,bool(accepted.get()),runtime_v2.get(),runtime_qwen4.get()));app.destroy()
    ttk.Button(body,text='Continue',command=finish).pack(anchor='e')
    app.mainloop()
    if not result:raise RuntimeError('Optional streaming selection cancelled')
    wanted,models,reviewed,wanted_v2,wanted_qwen4=result[0]
    selection={'runtime':wanted,'models':models,'accepted':reviewed,'runtime_v2':wanted_v2,'runtime_qwen4':wanted_qwen4}
    if download:install_selection(selection,root)
    return selection

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--runtime',action='store_true')
    p.add_argument('--model');p.add_argument('--accept-model-license',action='store_true');p.add_argument('--choose',action='store_true')
    args=p.parse_args()
    if args.choose:choose()
    elif args.model:print(json.dumps(install_model(args.model,accepted=args.accept_model_license)))
    elif args.runtime:print(json.dumps(install_runtime()))
    else:p.error('Choose --runtime, --model ID --accept-model-license, or --choose')
