"""Conservative Qwen4 hardware recommendations; fresh memory admission is separate."""
GIB = 1024 ** 3
MODEL_IDS = ('qwen4-moe-standard-q4', 'qwen4-moe-abliterated-q4')


def is_qwen4(model):
    return model.get('id') in MODEL_IDS and model.get('architecture') == 'qwen4exp'


def recommend(hardware, backend):
    gpu = backend.get('gpu') or {}
    dedicated = bool(gpu and not gpu.get('shared_memory') and backend.get('backend') == 'cuda')
    vram = int(gpu.get('total_bytes', 0))
    ram = int(hardware.get('ram_total_bytes', 0))
    name = str(gpu.get('name', '')).lower()
    if dedicated and vram >= 23 * GIB and ram >= 56 * GIB:
        label = 'RTX 4090 / 64 GB RAM' if '4090' in name else '24 GB CUDA / 64 GB RAM'
        context = 16384
    elif dedicated and vram >= 23 * GIB and ram >= 28 * GIB:
        label = 'RTX 3090 / 32 GB RAM' if '3090' in name else '24 GB CUDA / 32 GB RAM'
        context = 8192
    else:
        label = 'Conservative Qwen4 profile'
        context = 4096
    return {'hardware_profile': label, 'recommended_context_tokens': context,
            'automatic_candidate': dedicated and vram >= 23 * GIB and ram >= 28 * GIB,
            'recommended_memory_mode': 'auto', 'recommended_quantization': 'Q4_K_M',
            'hardware_recommendation': label + ': Q4_K_M, automatic placement, ' +
                str(context) + ' context tokens. The embedding table is read on demand. '
                'Available RAM/VRAM is checked again before loading; this is a capacity recommendation, not a speed benchmark.',
            'performance_measured': False}


def context_limit(model, requested, hardware, backend, memory_mode):
    if not is_qwen4(model) or memory_mode != 'auto':
        return requested
    return min(requested, recommend(hardware, backend)['recommended_context_tokens'])


def lazy_budget(model, details, mode):
    """Exclude only the native lazy PLE table, retaining an explicit RAM allowance."""
    if not is_qwen4(model):
        return 0, 0
    if details.get('architecture') != 'qwen4exp':
        raise ValueError('Qwen4 model architecture does not match its catalog')
    size = int(details.get('lazy_ple_bytes', 0))
    total = int(details.get('file_bytes', 0))
    dense = int(details.get('non_expert_bytes', 0))
    if not 0 < size <= dense <= total:
        raise ValueError('Qwen4 embedding-table metadata is missing or invalid')
    return (0, 0) if mode == 'resident' else (size, 2 * GIB)


def command_options(command, model):
    if not is_qwen4(model):
        return command
    command = list(command)
    lazy = bool(model.get('lazy_ple_bytes'))
    command += ['--lazy-mode', 'on' if lazy else 'off']
    if lazy:
        command += ['-ot', 'per_layer_token_embd=CPU']
    if '-fa' not in command and '--flash-attn' not in command:
        command += ['-fa', 'on']
    # Sidecar MTP is not admitted merely because its architecture supports it.
    # It remains unavailable until a separately pinned draft and memory contract exist.
    return command
