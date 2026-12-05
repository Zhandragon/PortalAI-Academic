"""Bounded, data-only metadata deltas against a checksum-pinned JSON baseline.

No JSON pointer evaluation, code, network or filesystem operations. The caller
checks both the base file hash and reconstructed target file hash.
"""
from __future__ import annotations
import copy


def delta(before, after, depth=0):
    if depth > 64:
        raise ValueError('Metadata nesting exceeds the supported limit')
    if type(before) is type(after) and before == after:
        return None
    if isinstance(before, dict) and isinstance(after, dict):
        changed = {}
        for key, value in after.items():
            if key not in before:
                changed[key] = {'value': value}
            else:
                change = delta(before[key], value, depth + 1)
                if change is not None:
                    changed[key] = change
        return {'object': changed, 'keys': list(after)}
    if isinstance(before, list) and isinstance(after, list):
        # Match inventories/components by stable identifiers rather than copying
        # every later entry when an optional component is inserted or removed.
        field = None
        for candidate in ('id', 'member', 'dest', 'path', 'file'):
            values = [x.get(candidate) if isinstance(x, dict) else None for x in before + after]
            if values and all(isinstance(x, str) for x in values):
                left, right = values[:len(before)], values[len(before):]
                if len(set(left)) == len(left) and len(set(right)) == len(right):
                    field = candidate
                    break
        indices = {x[field]: i for i, x in enumerate(before)} if field else {}
        items = []
        for i, value in enumerate(after):
            index = indices.get(value[field]) if field else (i if i < len(before) else None)
            if index is None:
                items.append({'value': value})
            else:
                change = delta(before[index], value, depth + 1)
                items.append(index if change is None else {'base': index, 'delta': change})
        return {'list': items}
    return {'value': after}


def apply(before, change, depth=0):
    if depth > 64 or not isinstance(change, dict):
        raise ValueError('Invalid metadata delta')
    if set(change) == {'value'}:
        return copy.deepcopy(change['value'])
    if set(change) == {'object', 'keys'} and isinstance(before, dict):
        keys, changes = change['keys'], change['object']
        if (not isinstance(keys, list) or not all(isinstance(k, str) for k in keys)
                or len(set(keys)) != len(keys) or not isinstance(changes, dict)
                or not set(changes).issubset(keys)):
            raise ValueError('Invalid object delta')
        result = {}
        for key in keys:
            if key in changes:
                result[key] = apply(before.get(key), changes[key], depth + 1)
            elif key in before:
                result[key] = copy.deepcopy(before[key])
            else:
                raise ValueError('Missing base metadata key')
        return result
    if set(change) == {'list'} and isinstance(before, list) and isinstance(change['list'], list):
        result = []
        for item in change['list']:
            if isinstance(item, dict) and set(item) == {'value'}:
                result.append(copy.deepcopy(item['value']))
                continue
            index = item.get('base') if isinstance(item, dict) and set(item) == {'base', 'delta'} else item
            if type(index) is not int or not 0 <= index < len(before):
                raise ValueError('Invalid base metadata index')
            result.append(apply(before[index], item['delta'], depth + 1) if isinstance(item, dict) else copy.deepcopy(before[index]))
        return result
    raise ValueError('Unsupported metadata delta')
