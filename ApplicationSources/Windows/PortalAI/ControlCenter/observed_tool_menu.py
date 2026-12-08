"""Project observed input constraints without constraining observation refresh.

Pure schema projection: tokens describe current state, never grant access.
Runtime ownership, expiry, cancellation and permission checks remain decisive.
"""
from copy import deepcopy


def _form(actions, required=(), **properties):
    return {'properties': {'action': {'enum': list(actions)}, **properties},
            'required': ['action', *required]}


def ground_tool(row, current):
    row = deepcopy(row)
    name = row['function']['name']
    schema = row['function']['parameters']
    props = schema['properties']
    schema['required'] = ['action']
    props['observation']['description'] = (
        'Input actions only: copy the exact opaque token from the latest observation. '
        'Read-only state and inventory actions do not require a token.')
    if name == 'portal_ui':
        if not current:
            props['action']['enum'] = ['state']
            return row
        token = {'enum': [current['observation']]}
        schema['anyOf'] = [_form(['state'])]
        for action, field, values in (('navigate', 'page', current['pages']),
                                      ('click', 'button', current['buttons'])):
            if values:
                schema['anyOf'].append(_form([action], ['observation', field],
                    observation=token, **{field: {'enum': list(values)}}))
        return row
    if name != 'computer':
        raise ValueError('Only observed navigation tools can be grounded')

    props.pop('element', None)
    props['offset'] = {'type': 'integer', 'minimum': 0,
                       'description': 'For state pagination, copy returned next_offset.'}
    props['click_count'] = {'type': 'integer', 'enum': [1, 2],
                            'description': 'click_element: 1 selects, 2 opens.'}
    props['target'] = {'type': 'string', 'description':
                       'For invoke, set_value or click_element, copy a complete observed target including its ID.'}
    inventory = ['windows', 'status']
    observations = ['state', 'elements', 'screenshot']
    schema['anyOf'] = [_form(inventory), _form(observations, ['window'])]
    if not current:
        props['action']['enum'] = inventory + observations
        return row

    actions = set(props['action']['enum']) - set(inventory + observations)
    if current.get('backend') == 'open-computer-use':
        actions -= {'click_element', 'click', 'double_click', 'drag', 'scroll', 'move'}
    observed = {'observation': {'enum': [current['token']]}}
    if type(current.get('window')) is int:
        observed['window'] = {'enum': [current['window']]}
    target_actions = actions & {'invoke', 'set_value', 'click_element'}
    targets = list(current.get('targets', {}))
    if target_actions and targets:
        schema['anyOf'].append(_form(sorted(target_actions), ['window', 'observation', 'target'],
            target={'enum': targets}, **observed))
    other_actions = actions - target_actions
    if other_actions:
        schema['anyOf'].append(_form(sorted(other_actions), ['window', 'observation'], **observed))
    return row
