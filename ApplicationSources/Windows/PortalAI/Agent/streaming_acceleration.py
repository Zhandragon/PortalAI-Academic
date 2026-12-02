"""Reversible, opt-in policy for PortalAI's independent streaming v2 runtime.

Planning never launches a model, calibrates hardware, or modifies model files.
The old runtime remains the default until the user enables this extension.
"""
import hashlib
import json
import threading
from pathlib import Path

MIB=1024**2
GIB=1024**3
FILE='Agent/streaming_acceleration.json'
DEFAULTS=dict(enabled=False,adaptive_cache=True,async_transfers=True,prefetch=2,
              separate_prefill=True,cpu_share=0.25,mtp=True,ram_cache_mib=0)
_lock=threading.RLock()

def validate(value):
    if not isinstance(value,dict):raise ValueError('Invalid streaming acceleration settings')
    result=dict(DEFAULTS)
    for key,item in value.items():
        if key=='schema':continue
        if key not in DEFAULTS:raise ValueError('Unknown acceleration setting: '+key)
        if isinstance(DEFAULTS[key],bool):
            if type(item) is not bool:raise ValueError(key+' must be true or false')
        elif key=='cpu_share':
            if type(item) not in (int,float) or not 0<=item<=1:raise ValueError('CPU expert share must be between 0 and 1')
        elif type(item) is not int or not 0<=item<=({'prefetch':8,'ram_cache_mib':1048576}[key]):
            raise ValueError('Invalid '+key)
        result[key]=item
    return result

def load(root):
    path=Path(root)/FILE
    if not path.exists():return dict(DEFAULTS)
    if path.stat().st_size>16384:raise ValueError('Oversized acceleration settings')
    return validate(json.loads(path.read_text(encoding='utf-8')))

def save(root,changes):
    from runtime_policy import atomic_json
    with _lock:
        result=validate({**load(root),**changes})
        atomic_json(Path(root)/FILE,{'schema':1,**result})
    return result

def signature(root):
    return hashlib.sha256(json.dumps(load(root),sort_keys=True).encode()).hexdigest()

def manifest(root):
    path=Path(root)/'Agent/streaming_v2_runtimes.json'
    if not path.is_file():return {}
    return json.loads(path.read_text(encoding='utf-8')).get('runtimes',{})

def extend_plan(root,plan,details,hardware,gpu,backend,minimum,ram_budget):
    """Reserve staging/draft memory before spending any bytes on caches."""
    settings=load(root)
    if not settings['enabled'] or not plan.get('streaming_v2'):return plan
    result=dict(plan);notes=[]
    count=int(details['metadata'].get(details['architecture']+'.expert_count',0))
    used=int(details['metadata'].get(details['architecture']+'.expert_used_count',0))
    if count<1 or used<1:return {'allowed':False,'reason':'Streaming v2 needs complete expert metadata'}
    expert=(int(details['largest_expert_layer_bytes'])+count-1)//count
    transfer=2*expert if settings['async_transfers'] else 0
    cpu_stage=used*expert+MIB if settings['cpu_share'] else 0
    base_ram=int(result['estimated_ram_bytes'])+transfer+cpu_stage
    cache=int(result['streaming_cache_mib'])*MIB
    # Larger prompt graphs and the MTP context need separate, conservative headroom.
    prefill_reserve=512*MIB if settings['separate_prefill'] else 0
    mtp=bool(settings['mtp'] and details.get('mtp_present') and details['architecture'] in ('glm5-next','glm5next'))
    if settings['mtp'] and not mtp:notes.append('MTP is unavailable for this model in this extension.')
    mtp_gpu=GIB if mtp else 0
    mtp_ram=int(details.get('mtp_bytes',0))+512*MIB if mtp else 0
    if mtp and (cache-prefill_reserve-mtp_gpu<minimum or base_ram+mtp_ram>ram_budget):
        mtp=False;mtp_gpu=mtp_ram=0;notes.append('MTP disabled: its extra context/staging does not fit current reserves.')
    if cache-prefill_reserve<minimum:
        prefill_reserve=0;notes.append('Larger prompt batches disabled: insufficient free GPU memory.')
    cache-=prefill_reserve+mtp_gpu
    if cache<minimum or base_ram+mtp_ram>ram_budget:
        return {'allowed':False,'reason':'Streaming v2 staging does not fit current RAM/VRAM reserves. Disable CPU sharing or use the previous engine.'}
    # Leave headroom for file-backed pages and other applications. A user cap can
    # lower this allocation, but never bypass the fresh available-memory budget.
    available=max(0,ram_budget-base_ram-mtp_ram)
    host=min(available,4*GIB,int(max(0,hardware['ram_available_bytes'])*0.10)) if settings['adaptive_cache'] else 0
    if settings['ram_cache_mib']:host=min(host,settings['ram_cache_mib']*MIB)
    host=host//MIB*MIB
    # On unified/shared memory, the reduced GPU bank is replaced by prompt and
    # draft graphs. Keep its RAM reservation: subtracting it would under-report
    # the lease while those replacement allocations still consume physical RAM.
    prefill=bool(prefill_reserve)
    # Native large-batch staging is useful when the entire source mapping fits
    # in RAM. Otherwise stay within the approximate GPU routing capacity and
    # avoid scanning a whole expert layer for every small prompt batch.
    source_fits=int(details.get('file_bytes',0))+base_ram+mtp_ram+host<=ram_budget
    streamed_batch=max(1,min(8,cache//max(1,minimum)))
    ubatch=(32 if source_fits else streamed_batch) if prefill else plan.get('streaming_microbatch',1)
    # The pinned recurrent-state verifier keeps n_draft+1 trailing tokens in
    # one target microbatch and requires ubatch > that tail. Draft limit is 2.
    if mtp and ubatch<4:
        ubatch=4
        notes.append('MTP uses a minimum four-token verification microbatch; prompt staging remains budgeted.')
    result.update(streaming_cache_mib=cache//MIB,streaming_microbatch=ubatch,
        streaming_batch=max(32,ubatch*4) if prefill else (4 if plan.get('disk_streaming') else 128),
        streaming_ram_cache_mib=host//MIB,streaming_async=settings['async_transfers'],
        streaming_prefetch=settings['prefetch'] if host and settings['async_transfers'] else 0,
        streaming_cpu_share=float(settings['cpu_share']),streaming_mtp=mtp,
        streaming_generation=2,acceleration_signature=signature(root),
        estimated_ram_bytes=base_ram+mtp_ram+host,
        acceleration_notes=notes,performance_measured=False,validation_status='experimental-unvalidated',
        # Cache reductions pay for the larger graph/draft allocations.
        estimated_gpu_bytes=int(plan['estimated_gpu_bytes']))
    identity=json.dumps([details['architecture'],details['file_bytes'],backend,gpu.get('name'),gpu.get('total_bytes'),hardware.get('ram_total_bytes')],sort_keys=True)
    result['streaming_profile']=str(Path(root)/'Agent/.runtime'/('streaming-v2-'+hashlib.sha256(identity.encode()).hexdigest()[:24]+'.txt')) if settings['adaptive_cache'] else ''
    result['memory_warning']+=' Streaming v2 is experimental: limited Windows tests do not establish general model, hardware or speed acceptance. '+ ' '.join(notes)
    return result

def command_options(command,model):
    if model.get('streaming_generation')!=2:return command
    command=list(command)
    command+=['--portalai-ram-cache-mib',str(model['streaming_ram_cache_mib']),
              '--portalai-async','1' if model['streaming_async'] else '0',
              '--portalai-prefetch',str(model['streaming_prefetch'])]
    if model.get('streaming_profile'):command+=['--portalai-profile',model['streaming_profile']]
    if model.get('streaming_mtp'):
        command+=['--spec-type','draft-mtp','--spec-draft-n-max','2',
                  '--spec-draft-n-ubatch','2','--spec-draft-cpu-moe']
    else:command+=['--spec-type','none']
    return command
