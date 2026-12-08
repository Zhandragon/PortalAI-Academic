"""Shared size/variant mapping for the chat slider and model Settings."""
from pathlib import Path
import runtime_policy as runtime

TIERS = {
    'fast': {'standard': ('qwen1.7-q8',), 'uncensored': ('qwen1.7-abliterated-q8',)},
    'balanced': {'standard': ('qwen4-q4',), 'uncensored': ('qwen4-abliterated-q4',)},
    'deep': {'standard': ('qwen27-standard-q4', 'qwen36-moe-q3', 'glm53-flash-standard-iq2xxs', 'glm53-flash-iq2xxs'), 'uncensored': ('qwen27-q4', 'qwen27-q5', 'glm53-flash-abliterated-q2xl')},
}
SIZE_LEVELS = ('fast', 'balanced', 'deep', 'moe', 'qwen4', 'glm')
SIZE_LABELS = {'fast': 'Fast · 1.7B', 'balanced': 'Balanced · 4B', 'deep': 'Deep · 27B',
               'moe': 'Qwen 3.6 MoE · 35B-A3B', 'qwen4': 'Qwen4 · 35B-A3B', 'glm': 'GLM 5.3 Flash'}


def size_for_model(selection):
    if selection in ('qwen4-moe-standard-q4', 'qwen4-moe-abliterated-q4'): return 'qwen4'
    if selection in ('glm53-flash-standard-iq2xxs', 'glm53-flash-iq2xxs', 'glm53-flash-abliterated-q2xl'): return 'glm'
    if selection == 'qwen36-moe-q3': return 'moe'
    return tier_for_model(selection)


def effort_for_size(size):
    if size not in SIZE_LEVELS: raise ValueError('Unknown chat size')
    return size if size in ('fast', 'balanced') else 'deep'


def tier_for_model(selection):
    if selection in ('qwen4-moe-standard-q4', 'qwen4-moe-abliterated-q4'): return 'deep'
    if selection == 'swift27-abliterated-q4':
        return 'deep'
    return next((tier for tier, variants in TIERS.items()
                 if any(selection in ids for ids in variants.values())), None)


def selected_variant(policy):
    return 'standard'


def choice_changes(root, policy, *, level=None, uncensored=None, selection=None):
    """Select a cataloged installed counterpart; never silently change size/variant."""
    from academic_policy import enforce_policy, standard_selection
    policy = enforce_policy(policy)
    uncensored = False
    if selection is not None: selection = standard_selection(selection)
    current = policy.get('selection', 'auto')
    variant = selected_variant(policy) if uncensored is None else ('uncensored' if uncensored else 'standard')
    models = {m['id']: m for m in policy.get('models', [])}
    if selection is not None:
        if selection == 'auto': return {'selection': 'auto', 'variant_preference': variant}
        if selection not in models: raise ValueError('The selected chat model is not configured.')
        candidates = (selection,)
        variant = runtime.model_variant(models[selection])
    else:
        if level is None and current == 'auto':
            return {'selection': 'auto', 'variant_preference': variant}
        level = level or size_for_model(current)
        if level not in SIZE_LEVELS: raise ValueError('Choose a supported chat size before changing its variant.')
        if level == 'glm':
            # Full keeps the legacy ID as an abliterated-selection alias;
            # Academic still registers its standard model under that ID.
            standard = ('glm53-flash-standard-iq2xxs', 'glm53-flash-iq2xxs')
            preferred = ('glm53-flash-abliterated-q2xl',) if variant == 'uncensored' else standard
            candidates = preferred
            if uncensored is None:
                candidates += tuple(m for m in (*standard, 'glm53-flash-abliterated-q2xl') if m not in preferred)
        elif level == 'moe':
            candidates = () if uncensored else ('qwen36-moe-q3',)
        elif level == 'qwen4':
            candidates = ('qwen4-moe-abliterated-q4' if variant == 'uncensored' else 'qwen4-moe-standard-q4',)
        else:
            candidates = tuple(m for m in TIERS[level][variant] if size_for_model(m) == level)
        if current in candidates: candidates = (current,) + tuple(m for m in candidates if m != current)
    for model_id in candidates:
        model = models.get(model_id)
        if model is None: continue
        if uncensored is not None and runtime.model_variant(model) != variant: continue
        paths = [model['path']] + ([model['projector']] if model.get('projector') else [])
        if all(runtime.portable_path(Path(root), path).is_file() for path in paths):
            from native_streaming import weight_bytes
            try: complete_bytes = weight_bytes(runtime.portable_path(Path(root), model['path']))
            except (OSError, RuntimeError): continue
            if model.get('engine') == 'portalai-streaming' and complete_bytes != model.get('bytes'): continue
            return {'selection': model_id, 'variant_preference': runtime.model_variant(model)}
    raise ValueError('The requested chat size/variant is not installed (including any required vision projector).')
