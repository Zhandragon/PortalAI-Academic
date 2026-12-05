"""Portable native inference planning; no model copies or host dependencies.

llama.cpp owns tensor execution and mapped file I/O. This module owns placement,
complete shard accounting and recommendations. RAM offload is not a GPU expert
cache: engines with selective expert streaming need their own verified adapter.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

REVISION = '2026-12-01-native-memory-v2'
MODES = ('auto', 'resident', 'stream', 'offload')
MODE_LABELS = {
    'auto': 'Automatic',
    'resident': 'Fully loaded',
    'stream': 'Stream experts',
    'offload': 'Allow RAM offload',
}
MODE_HELP = ('Automatic chooses a fitting route. Fully loaded keeps all weights on a dedicated GPU '
             '(or in CPU/shared RAM); it refuses a partial dedicated-GPU load. Stream experts '
             'forces a bounded cache for supported MoE models and GPUs, even if full loading fits. '
             'Allow RAM offload permits ordinary GPU + CPU layers. Shared memory is counted once. '
             'Streaming can be much slower; unsupported routes and insufficient memory remain unavailable.')


def model_files(path: Path) -> list[Path]:
    """Return one whole GGUF set. Never budget just shard 1 of a large model."""
    path = Path(path)
    match = re.fullmatch(r'(.+)-(\d{5})-of-(\d{5})\.gguf', path.name, re.I)
    if not match:
        if not path.is_file() or path.stat().st_size <= 0:
            raise RuntimeError('Model file is not installed: ' + path.name)
        return [path]
    stem, index, count = match.groups()
    count = int(count)
    if int(index) != 1 or not 1 <= count <= 4096:
        raise RuntimeError('Select the first shard of a complete GGUF set')
    files = [path.with_name(f'{stem}-{i:05d}-of-{count:05d}.gguf') for i in range(1, count + 1)]
    for file in files:
        if not file.is_file() or file.stat().st_size <= 0:
            raise RuntimeError('Incomplete GGUF set; missing or empty shard: ' + file.name)
    return files


def weight_bytes(path: Path) -> int:
    return sum(file.stat().st_size for file in model_files(path))


def placement(weights, layers, overhead, extra_ram, hardware, backend, *, mode='auto', gib=1024**3):
    """Admit resident or RAM-backed native execution against *free* memory.

    Shared/unified memory is counted once, not added to system RAM. Overhead
    includes context/KV/compute estimates. Never admit a spill using pagefile
    capacity, or present an ordinary mmap as a bounded expert cache.
    """
    if mode not in MODES:
        raise ValueError('Unknown memory placement mode')
    if mode == 'stream':
        return {'allowed': False, 'reason': 'Stream experts requires a supported MoE model and the matching GPU streaming runtime. Choose Automatic or Allow RAM offload for ordinary models.'}
    if min(weights, layers, overhead, extra_ram) < 0 or layers < 1:
        raise ValueError('Invalid model memory metadata')
    gpu = backend.get('gpu')
    ram_budget = max(0, int(hardware['ram_available_bytes']) - 2 * gib)
    gpu_budget = max(0, int(gpu['free_bytes']) - 2 * gib) if gpu else 0
    offload = min(layers + 1, max(0, math.floor((gpu_budget - overhead) / max(1, weights) * (layers + 1))))
    gpu_weights = int(weights * offload / (layers + 1))
    ram_needed = weights - gpu_weights + overhead + extra_ram
    shared = bool(gpu and gpu.get('shared_memory', False))
    if shared:
        ram_needed += gpu_weights
    if mode == 'resident' and gpu and not shared and offload != layers + 1:
        return {'allowed': False, 'reason': 'Full GPU residency cannot fit the current VRAM budget (including context and reserves). Choose Automatic or GPU + RAM offload.'}
    if ram_needed > ram_budget:
        deficit = ram_needed - ram_budget
        return {'allowed': False, 'reason': (
            f'Needs about {ram_needed/gib:.1f} GiB available RAM after GPU placement; '
            f'{ram_budget/gib:.1f} GiB remains after reserves. '
            f'Disk paging would spill at least {deficit/gib:.1f} GiB. '
            'This native adapter requires RAM-backed offload; a slow-mode override cannot supply missing memory.'),
            'estimated_ram_bytes': ram_needed, 'spill_bytes': deficit}
    route = 'shared' if shared else 'gpu' if offload == layers + 1 else 'hybrid' if offload else 'cpu'
    # Classification only: no invented tokens/s from a GPU name or model size.
    slow = route in ('cpu', 'hybrid', 'shared') and weights >= 8 * gib
    warning = ('Large model on shared RAM: bandwidth is shared with the CPU; response and prompt processing may be very slow.' if shared else
               'Large model uses CPU/RAM offload; prompt processing and long responses may be very slow.') if slow else ''
    return {'allowed': True, 'gpu_layers': offload,
            'estimated_ram_bytes': int(ram_needed),
            'estimated_gpu_bytes': int(gpu_weights + overhead) if offload else 0,
            'memory_route': route, 'memory_mode': mode,
            'streaming_revision': REVISION, 'slow_memory_route': slow,
            'memory_warning': warning, 'disk_streaming': False,
            'recommendation': 'manual-only' if slow else 'recommended',
            'performance_measured': False}


def describe(model: dict) -> str:
    route = {'gpu': 'Full GPU residency', 'shared': 'Shared/unified memory',
             'hybrid': 'GPU + RAM offload', 'cpu': 'CPU + RAM', 'expert-cache': 'GPU expert cache + RAM/file tiers'}.get(model.get('memory_route'), 'Memory estimate')
    text = f"{route}; RAM {model.get('estimated_ram_bytes', 0)/1024**3:.1f} GiB, GPU {model.get('estimated_gpu_bytes', 0)/1024**3:.1f} GiB."
    if model.get('lazy_ple_bytes'):
        text += f" Embedding table {model['lazy_ple_bytes']/1024**3:.1f} GiB read on demand; mapped pages are reclaimable."
    return text + (' ' + model['memory_warning'] if model.get('memory_warning') else '') + (' ' + model['engine_note'] if model.get('engine_note') else '') + (' ' + model['hardware_recommendation'] if model.get('hardware_recommendation') else '')


def io_lower_bound(bytes_per_token: int, read_bytes_per_second: float, output_tokens=512) -> dict:
    """Optimistic I/O-only bound, NOT a throughput prediction or admission."""
    if bytes_per_token < 0 or not math.isfinite(read_bytes_per_second) or read_bytes_per_second <= 0 or output_tokens < 1:
        raise ValueError('A positive measured read rate and valid workload are required')
    seconds = bytes_per_token / read_bytes_per_second
    return {'seconds_per_token_at_least': seconds,
            'output_seconds_at_least': seconds * output_tokens,
            'excludes': ['compute', 'prompt prefill', 'transfer latency', 'random-read penalty', 'reasoning tokens'],
            'not_a_benchmark': True}
