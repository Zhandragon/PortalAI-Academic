"""PortalAI-owned policy for its independent native expert-cache implementation.

The optional engine uses llama.cpp/ggml math kernels. No PolyStrata runtime,
frontend, dependency, source or license is part of this adapter.
"""
import hashlib
import json
import threading
from pathlib import Path
from native_streaming import placement as native_placement, weight_bytes
from streaming_metadata import summarize

GIB=1024**3
MIB=1024**2
_metadata={}
_verified=set()
_verification_lock=threading.RLock()
_metadata_lock=threading.RLock()

def resolve_selection(root, policy, catalog=None):
    """Resolve an edition upgrade only to its complete, registered counterpart."""
    if catalog is None:
        path=Path(root)/'Agent/streaming_models.json'
        if not path.is_file():return policy
        catalog=json.loads(path.read_text(encoding='utf-8'))
    target=catalog.get('selection_aliases',{}).get(policy.get('selection'))
    model=next((m for m in policy.get('models',[]) if m['id']==target),None)
    if model is None:return policy
    result=dict(policy)
    result.update(selection=target,variant_preference=('uncensored' if model.get('variant') in ('abliterated','uncensored') else 'standard'))
    return result


def register_installed(root,policy):
    catalog=Path(root)/'Agent/streaming_models.json'
    if not catalog.is_file():return
    data=json.loads(catalog.read_text(encoding='utf-8'))
    managed={m['id'] for m in data['models']}|set(data.get('replaced_model_ids',[]))
    # A saved shared policy must not restore an obsolete edition variant or
    # make an incomplete split model appear installed after an upgrade.
    policy['models']=[m for m in policy['models'] if m['id'] not in managed]
    from academic_policy import asset_allowed
    for model in data['models']:
        if not asset_allowed(model):continue
        try:
            complete=weight_bytes(Path(root)/model['path'])==model['bytes']
            if model.get('projector_bytes'):
                complete=complete and (Path(root)/model['projector']).stat().st_size==model['projector_bytes']
        except (OSError,RuntimeError):complete=False
        if complete:policy['models'].append(dict(model))
    policy.update(resolve_selection(root,policy,data))

def runtime(root,hardware,backend,model=None,*,verify=True):
    root=Path(root).resolve();manifest=root/'Agent/streaming_runtimes.json'
    records=json.loads(manifest.read_text(encoding='utf-8')).get('runtimes',{}) if manifest.is_file() else {}
    key=hardware['system'].lower()+'-'+hardware['machine'].lower()+'-'+backend['backend']
    from streaming_acceleration import load,manifest as v2_manifest
    if load(root)['enabled']:
        records=v2_manifest(root)
    from qwen4_policy import is_qwen4
    if model is not None and is_qwen4(model):
        qwen_manifest=root/'Agent/qwen4_runtimes.json'
        records=json.loads(qwen_manifest.read_text(encoding='utf-8')).get('runtimes',{}) if qwen_manifest.is_file() else {}
    record=records.get(key)
    if not record:raise RuntimeError('The PortalAI expert-streaming runtime is not available for this OS, architecture and backend')
    exe=(root/record['path']).resolve()
    if not any(exe.is_relative_to(root/base) for base in ('Runtime/NativeStreaming','Runtime/NativeStreamingV2','Runtime/NativeQwen4')) or not exe.is_file():
        raise RuntimeError('The optional PortalAI native streaming runtime is not installed')
    for name,expected in record['core_sha256'].items():
        path=(exe.parent/name).resolve()
        if path.parent!=exe.parent:raise RuntimeError('Invalid native runtime manifest')
        if not path.is_file():raise RuntimeError('Native streaming core file is missing')
        if not verify:continue  # Advisory fit only; never populate the verified cache.
        with _verification_lock:
            def identity():
                stat=path.stat()
                return (str(path),stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns,stat.st_ino,expected)
            before=identity()
            if before not in _verified:
                with path.open('rb') as source:actual=hashlib.file_digest(source,'sha256').hexdigest()
                if actual!=expected or identity()!=before:raise RuntimeError('Native streaming core checksum mismatch or file changed during verification')
                _verified.add(before)
    return exe,record

def metadata(path):
    from native_streaming import model_files
    key=tuple((str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in model_files(path))
    with _metadata_lock:
        if key not in _metadata:_metadata[key]=summarize(path)
        return _metadata[key]

def placement(root,model,weights,overhead,hardware,backend,mode,*,verify_runtime=True):
    forced = mode == 'stream'
    from qwen4_policy import is_qwen4,lazy_budget,recommend
    qwen4=is_qwen4(model);lazy=lazy_ram=0;details=None;extra_ram=0
    if qwen4:
        try:
            details=metadata(Path(root)/model['path'])
            if details['file_bytes']!=weights:raise ValueError('Qwen4 file sizes changed during planning')
            lazy,lazy_ram=lazy_budget(model,details,mode)
            projector=Path(root)/model['projector']
            if projector.stat().st_size!=model['projector_bytes']:raise ValueError('Qwen4 vision projector is incomplete')
            extra_ram=projector.stat().st_size+lazy_ram+GIB
        except (OSError,ValueError,KeyError,RuntimeError) as exc:
            return {'allowed':False,'reason':'Cannot admit Qwen4: '+str(exc)}
    normal=native_placement(weights-lazy,int(model['layers']),overhead,extra_ram,hardware,backend,mode='auto' if forced else mode)
    # Ordinary full residency remains the fastest route when it fits. New
    # catalog models use the pinned engine for their architecture support.
    try:
        if verify_runtime:
            exe,record=runtime(root,hardware,backend,model=model) if qwen4 else runtime(root,hardware,backend)
        else:
            exe,record=runtime(root,hardware,backend,model=model,verify=False)
    except (RuntimeError,OSError) as exc:
        if model.get('requires_streaming_runtime') or forced:
            return {'allowed':False,'reason':str(exc)+'. This experimental model requires its matching validated runtime.'}
        normal.update(engine_note=str(exc)+'. Native RAM-backed inference remains available when it fits.')
        return normal
    if model.get('requires_streaming_runtime') and model.get('architecture') not in record['architectures']:
        return {'allowed':False,'reason':'This experimental model is installed, but inference acceptance for its architecture is not complete in this runtime.'}
    device=backend.get('device','none')
    if backend['backend']=='metal' and record.get('metal_device_prefix'):
        import re
        device=re.sub(r'^(?:Metal|MTL)',record['metal_device_prefix'],device)
    from streaming_acceleration import signature
    normal.update(streaming_executable=str(exe),streaming_cache_mib=0,streaming_device=device,
                  streaming_v2=record.get('generation')==2,acceleration_signature=signature(root))
    if not verify_runtime:normal.update(runtime_integrity_pending=True,preview_only=True,requires_recheck=True)
    if qwen4:
        normal.update(lazy_ple_bytes=lazy,lazy_ple_ram_bytes=lazy_ram,**recommend(hardware,backend))
    def unavailable(reason):
        if normal['allowed'] and not forced:
            normal['engine_note']=reason+' Using the admitted native GPU/RAM route.'
            return normal
        return {'allowed':False,'reason':reason}
    # A fitting unified-memory route does not benefit from another copy of
    # expert weights in a GPU bank carved from the same physical RAM.
    if not forced and normal['allowed'] and (normal['gpu_layers']==int(model['layers'])+1 or
                              bool(backend.get('gpu',{}).get('shared_memory') if backend.get('gpu') else False)):
        return normal
    if mode=='resident':return normal
    gpu=backend.get('gpu')
    if not gpu or backend['backend']=='cpu':
        return unavailable('Stream experts requires a supported GPU. CPU-only inference must fit the model in RAM.') if forced else normal
    try:details=details or metadata(Path(root)/model['path'])
    except (OSError,ValueError,RuntimeError) as exc:
        return {'allowed':False,'reason':'Cannot inspect the complete model for expert streaming: '+str(exc)}
    if details['architecture'] not in record['architectures']:
        return unavailable('Expert streaming has not been validated for this model architecture.')
    dense=details['non_expert_bytes']-lazy;experts=details['expert_bytes']
    # Include native large-prompt staging as well as dense weights/context.
    staging=details.get('largest_expert_layer_bytes',3*details['largest_expert_tensor_bytes'])
    gpu_budget=max(0,int(gpu['free_bytes'])-2*GIB)
    ram_budget=max(0,int(hardware['ram_available_bytes'])-4*GIB)
    shared=bool(gpu.get('shared_memory'))
    cache=min(experts,max(0,gpu_budget-dense-overhead-staging))
    # V2 uses the admitted free VRAM; a forced streaming choice must not
    # discard half the useful cache capacity on a fitting smaller MoE.
    if forced and record.get('generation')!=2:cache=min(cache,experts//2)
    if shared:cache=min(cache,max(0,ram_budget-dense-overhead-staging))
    prefix=details['architecture']
    count=int(details['metadata'].get(prefix+'.expert_count',0))
    used=int(details['metadata'].get(prefix+'.expert_used_count',0))
    if count<1 or not 1<=used<=count:
        return unavailable('The model does not expose a supported complete expert-routing budget.')
    # Generation 2 reserves an immutable zero expert in each GPU layer, so
    # CPU-routed rows use a valid index on CUDA/Vulkan/Metal kernels.
    minimum=(experts*(used+(1 if record.get('generation')==2 else 0))+count-1)//count+MIB
    if cache<max(512*MIB,minimum):
        return unavailable('Not enough free GPU memory for dense weights, context, staging and a useful expert cache.')
    ram_base=overhead+staging+extra_ram
    if shared:ram_base+=dense+cache
    if ram_base>ram_budget:
        return unavailable('Not enough available system RAM for streaming buffers and shared GPU allocations after reserves.')
    spill=max(0,experts-cache-max(0,ram_budget-ram_base))
    warning=('Selected experts are transferred into a bounded GPU cache. ' +
             (f'About {spill/GIB:.1f} GiB is beyond the admitted GPU/RAM capacity; cold reads from this drive can make each output token take seconds or longer. ' if spill else '')+
             'Speed depends on cache hits and host/drive bandwidth. Prompt processing also reads model data: even a short question includes system instructions and may take many minutes or exceed the response time budget. This is an experimental manual choice; output and reasoning both consume time.')
    if qwen4:warning=warning.replace('This is an experimental manual choice;', 'Qwen4 expert placement is experimental;')
    plan={'allowed':True,'gpu_layers':int(model['layers'])+1,'streaming_executable':str(exe),
        'streaming_v2':record.get('generation')==2,'acceleration_signature':signature(root),
        'streaming_device':device,
        'streaming_microbatch':1 if spill else 32,
        'streaming_cache_mib':int(cache//MIB),'memory_mode':mode,'memory_route':'expert-cache',
        'estimated_gpu_bytes':int(dense+overhead+staging+cache),'estimated_ram_bytes':int(ram_base),
        'expert_spill_bytes':int(spill),'disk_streaming':bool(spill),'slow_memory_route':True,
        'memory_warning':warning,'recommendation':'manual-only','performance_measured':False}
    if qwen4:
        plan.update(lazy_ple_bytes=lazy,lazy_ple_ram_bytes=lazy_ram,**recommend(hardware,backend))
        plan['recommendation']='capacity-checked-experimental'
    from streaming_acceleration import extend_plan
    return extend_plan(root,plan,details,hardware,gpu,backend['backend'],max(512*MIB,minimum),ram_budget)

def command_options(command,model):
    if not model.get('streaming_executable'):return command
    command=list(command);command[0]=model['streaming_executable']
    if model.get('streaming_device') and '--device' in command:
        command[command.index('--device')+1]=model['streaming_device']
    command+=['--fit','off','--load-mode','mmap','--no-warmup']
    if model.get('streaming_cache_mib'):
        command+=['--cpu-moe','--moe-cache-mib',str(model['streaming_cache_mib']),
                  '--moe-cache-cpu-share',str(model.get('streaming_cpu_share',0)),
                  '-b',str(model.get('streaming_batch',4 if model.get('disk_streaming') else 128)),
                  '-ub',str(model.get('streaming_microbatch',32)),'-fa','on']
    from streaming_acceleration import command_options as acceleration_options
    from qwen4_policy import command_options as qwen4_options
    return qwen4_options(acceleration_options(command,model),model)
