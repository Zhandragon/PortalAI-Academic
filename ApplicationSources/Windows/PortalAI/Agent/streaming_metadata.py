"""Bounded GGUF metadata inspection for PortalAI's independent streaming planner.

No tensor conversion or model code execution. Tensor spans include alignment,
which deliberately makes memory estimates slightly conservative.
"""
from pathlib import Path
import re
import struct

WIDTHS={0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
FORMATS={0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}

def inspect(path):
    path=Path(path);size=path.stat().st_size
    with path.open('rb') as source:
        def read(n):
            if n<0 or n>64*1024**2 or source.tell()+n>size:raise ValueError('Invalid GGUF metadata length')
            data=source.read(n)
            if len(data)!=n:raise ValueError('Truncated GGUF metadata')
            return data
        def number(fmt):return struct.unpack('<'+fmt,read(struct.calcsize('<'+fmt)))[0]
        def skip(n):
            if n<0 or source.tell()+n>size:raise ValueError('Truncated GGUF value')
            source.seek(n,1)
        def string(keep=True):
            n=number('Q')
            if keep:return read(n).decode('utf-8',errors='strict')
            skip(n)
        def value(kind,keep=False,depth=0):
            if kind in WIDTHS:
                return number(FORMATS[kind]) if keep else skip(WIDTHS[kind])
            if kind==8:return string(keep)
            if kind!=9 or depth:raise ValueError('Unsupported GGUF value type')
            subtype=number('I');count=number('Q')
            if count>4_000_000:raise ValueError('GGUF array exceeds inspection limit')
            if subtype in WIDTHS:skip(count*WIDTHS[subtype]);return None
            for _ in range(count):value(subtype,False,depth+1)
        if read(4)!=b'GGUF' or number('I') not in (2,3):raise ValueError('Unsupported GGUF header')
        tensors=number('Q');fields=number('Q')
        if tensors>1_000_000 or fields>100_000:raise ValueError('GGUF metadata count exceeds inspection limit')
        metadata={}
        for _ in range(fields):
            key=string();kind=number('I')
            keep=key in ('general.architecture','general.alignment','split.count','split.no') or key.endswith(('.block_count','.expert_count','.expert_used_count','.context_length','.nextn_predict_layers'))
            result=value(kind,keep)
            if keep:metadata[key]=result
        rows=[]
        for _ in range(tensors):
            name=string();ndim=number('I')
            if not 1<=ndim<=4:raise ValueError('Unsupported GGUF tensor rank')
            shape=[number('Q') for _ in range(ndim)]
            kind=number('I');offset=number('Q')
            rows.append({'name':name,'shape':shape,'type':kind,'offset':offset})
        alignment=metadata.get('general.alignment',32)
        if type(alignment) is not int or not 1<=alignment<=65536 or alignment&(alignment-1):raise ValueError('Invalid GGUF alignment')
        start=(source.tell()+alignment-1)//alignment*alignment
        rows.sort(key=lambda r:r['offset'])
        for i,row in enumerate(rows):
            end=rows[i+1]['offset'] if i+1<len(rows) else size-start
            if end<row['offset'] or start+end>size:raise ValueError('Invalid GGUF tensor span')
            row['bytes']=end-row['offset']
        experts=sum(row['bytes'] for row in rows if re.search(r'ffn_(?:up|down|gate|gate_up)_exps(?:\.|$)',row['name']))
        return {'metadata':metadata,'file_bytes':size,'expert_bytes':experts,'non_expert_bytes':size-experts,
                'largest_expert_tensor_bytes':max((r['bytes'] for r in rows if '_exps' in r['name']),default=0),
                'tensors':rows}

def summarize(path):
    from native_streaming import model_files
    values=[inspect(p) for p in model_files(path)]
    # GGUF split writers normally retain full model metadata only in shard 0.
    # Later shards carry split identity and tensor descriptors, not architecture.
    architecture=values[0]['metadata'].get('general.architecture')
    if not isinstance(architecture,str) or not architecture:raise ValueError('First GGUF shard has no architecture')
    for index,value in enumerate(values):
        metadata=value['metadata']
        if metadata.get('general.architecture',architecture)!=architecture:raise ValueError('GGUF shards disagree on architecture')
        if len(values)>1 and (metadata.get('split.no')!=index or metadata.get('split.count')!=len(values)):
            raise ValueError('GGUF shard identity does not match the complete split set')
    layers={}
    for value in values:
        for row in value['tensors']:
            match=re.match(r'(blk\.\d+)\.ffn_(?:up|down|gate|gate_up)_exps(?:\.|$)',row['name'])
            if match:layers[match[1]]=layers.get(match[1],0)+row['bytes']
    all_rows=[row for value in values for row in value['tensors']]
    nextn=int(values[0]['metadata'].get(architecture+'.nextn_predict_layers',0))
    blocks=int(values[0]['metadata'].get(architecture+'.block_count',0))
    if not 0<=blocks<=4096 or not 0<=nextn<=min(blocks,64):raise ValueError('Invalid prediction-layer metadata')
    mtp_rows=[row for row in all_rows if any(row['name'].startswith('blk.'+str(i)+'.') for i in range(max(0,blocks-nextn),blocks))] if nextn else []
    return {'architecture':architecture,'metadata':values[0]['metadata'],
            'lazy_ple_bytes':sum(row['bytes'] for row in all_rows if row['name']=='per_layer_token_embd.weight') if architecture=='qwen4exp' else 0,
            'mtp_present':bool(nextn and any('.nextn.eh_proj.' in row['name'] for row in mtp_rows)),
            'mtp_bytes':sum(row['bytes'] for row in mtp_rows),
            **{key:sum(v[key] for v in values) for key in ('file_bytes','expert_bytes','non_expert_bytes')},
            'largest_expert_layer_bytes':max(layers.values(),default=0),
            'largest_expert_tensor_bytes':max(v['largest_expert_tensor_bytes'] for v in values)}
