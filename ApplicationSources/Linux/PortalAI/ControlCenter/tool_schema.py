"""Bounded validation of the JSON-Schema vocabulary used by registered chat tools.

No coercion, argument repair, dispatch, or external schema resolution. Tool-side
authorization and semantic validation still apply after this syntax gate.
"""
from __future__ import annotations

import math

MAX_JSON_DEPTH = 32


def validate_json(value):
    """Bound every JSON value, including schema-free extension/tool inputs.

    Iterative traversal keeps malformed model output out of Python recursion;
    permissive schemas relax field constraints, not JSON framing or finiteness.
    """
    pending = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if isinstance(item, (dict, list)):
            if depth >= MAX_JSON_DEPTH:
                raise ValueError('argument nesting exceeds 32 levels')
            if isinstance(item, dict):
                if any(not isinstance(key, str) for key in item):
                    raise ValueError('JSON object keys must be strings')
                children = item.values()
            else:
                children = item
            pending.extend((child, depth + 1) for child in children)
        elif type(item) is float:
            if not math.isfinite(item):
                raise ValueError('JSON number must be finite')
        elif item is not None and type(item) not in (str, int, bool):
            raise ValueError('argument must contain only JSON values')

KEYS = {'type', 'properties', 'required', 'additionalProperties', 'items', 'enum', 'const',
        'oneOf', 'anyOf', 'allOf', 'minItems', 'maxItems', 'uniqueItems', 'minLength', 'maxLength',
        'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum',
        'description', 'title', 'default', 'examples', 'deprecated'}


def _is(value, kind):
    return {'object': isinstance(value, dict), 'array': isinstance(value, list),
            'string': isinstance(value, str), 'boolean': type(value) is bool,
            'integer': type(value) is int,
            'number': type(value) in (int, float) and (type(value) is int or math.isfinite(value)),
            'null': value is None}.get(kind, False)


def check_schema(schema, depth=0):
    if type(schema) is bool:return
    if depth > 32 or not isinstance(schema, dict) or set(schema)-KEYS:
        raise RuntimeError('Registered tool schema uses unsupported or excessive validation rules')
    for child in schema.get('properties', {}).values():check_schema(child, depth+1)
    for key in ('items','additionalProperties'):
        if key in schema:check_schema(schema[key], depth+1)
    for key in ('oneOf','anyOf','allOf'):
        if key in schema:
            if not isinstance(schema[key], list) or not 1 <= len(schema[key]) <= 32:
                raise RuntimeError('Registered tool schema has invalid alternatives')
            for child in schema[key]:check_schema(child, depth+1)


def equivalent(a, b):
    if type(a) in (int,float) and type(b) in (int,float):return a==b
    if type(a) is not type(b):return False
    if isinstance(a,dict):return a.keys()==b.keys() and all(equivalent(a[k],b[k]) for k in a)
    if isinstance(a,list):return len(a)==len(b) and all(equivalent(x,y) for x,y in zip(a,b))
    return a==b


def _unique_key(value, depth=0):
    if depth > 32:raise ValueError('argument nesting exceeds 32 levels')
    if isinstance(value,dict):return ('object',tuple(sorted((k,_unique_key(v,depth+1)) for k,v in value.items())))
    if isinstance(value,list):return ('array',tuple(_unique_key(v,depth+1) for v in value))
    if type(value) in (int,float):return ('number',value)
    return (type(value).__name__,value)


def validate(value, schema, path='$', *, depth=0):
    if depth == 0:
        validate_json(value)
    if depth > 32:
        raise ValueError(path + ': argument nesting exceeds 32 levels')
    if schema is True:
        return
    if schema is False:
        raise ValueError(path + ': field is not allowed')
    if not isinstance(schema, dict) or set(schema) - KEYS:
        raise ValueError(path + ': registered schema uses unsupported validation rules')
    for key in ('oneOf', 'anyOf', 'allOf'):
        if key not in schema:
            continue
        choices = schema[key]
        if not isinstance(choices, list) or not 1 <= len(choices) <= 32:
            raise ValueError(path + ': invalid registered schema alternatives')
        matched = 0
        for choice in choices:
            try:
                validate(value, choice, path, depth=depth+1)
                matched += 1
            except ValueError:
                pass
        if ((key == 'oneOf' and matched != 1) or (key == 'anyOf' and not matched)
                or (key == 'allOf' and matched != len(choices))):
            raise ValueError(path + ': does not match the registered ' + key + ' alternatives')
    kind = schema.get('type')
    if kind is not None and not any(_is(value, k) for k in (kind if isinstance(kind, list) else [kind])):
        raise ValueError(path + ': expected ' + str(kind))
    # JSON booleans and numbers are distinct even though Python compares True==1.
    if 'enum' in schema and not any(equivalent(value, option) for option in schema['enum']):
        raise ValueError(path + ': choose a value from the registered enum')
    if 'const' in schema and not equivalent(value, schema['const']):
        raise ValueError(path + ': does not match the registered constant')
    if isinstance(value, dict):
        props = schema.get('properties', {})
        missing = [name for name in schema.get('required', []) if name not in value]
        if missing:
            raise ValueError(path + ': missing required fields ' + ', '.join(missing))
        for name, child in value.items():
            rule = props.get(name, schema.get('additionalProperties', True))
            # Diagnostic paths must not promote arbitrary model-written keys
            # into the host's correction instructions.
            validate(child, rule, path + '.' + (name if name in props else '<additional>'), depth=depth+1)
    if isinstance(value, list):
        for key, bad in (('minItems', len(value) < schema.get('minItems', 0)),
                         ('maxItems', len(value) > schema.get('maxItems', len(value)))):
            if bad:
                raise ValueError(path + ': violates ' + key)
        if schema.get('uniqueItems') and len({_unique_key(v) for v in value}) != len(value):
            raise ValueError(path + ': array items must be unique')
        for index, child in enumerate(value):
            validate(child, schema.get('items', True), f'{path}[{index}]', depth=depth+1)
    if isinstance(value, str):
        if len(value) < schema.get('minLength', 0) or len(value) > schema.get('maxLength', len(value)):
            raise ValueError(path + ': string length is outside the registered bounds')
    if type(value) in (int, float):
        if type(value) is float and not math.isfinite(value):
            raise ValueError(path + ': number must be finite')
        for key, bad in (('minimum', value < schema.get('minimum', value)),
                         ('maximum', value > schema.get('maximum', value)),
                         ('exclusiveMinimum', 'exclusiveMinimum' in schema and value <= schema['exclusiveMinimum']),
                         ('exclusiveMaximum', 'exclusiveMaximum' in schema and value >= schema['exclusiveMaximum'])):
            if bad:
                raise ValueError(path + ': violates ' + key)


def validate_calls(prepared, tools):
    schemas = {row['function']['name']: row['function'].get('parameters', {}) for row in tools}
    for _call, name, arguments in prepared:
        if name not in schemas:
            raise ValueError('Function is not in this request\'s registered tool menu: ' + name)
        check_schema(schemas[name])
        validate(arguments, schemas[name], name)
