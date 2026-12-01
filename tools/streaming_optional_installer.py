"""Opt-in independently implemented streaming runtime and pinned GGUF models."""
import copy,json,sys
from pathlib import Path

def add_streaming(release,repo):
    repo=Path(repo);sys.path.insert(0,str(repo/'InstallerSources/Windows'))
    from model_choices import apply_policy
    from installer_core import plan
    result=copy.deepcopy(release)
    components=json.loads((repo/'InstallerSources/Windows/streaming_components.json').read_text(encoding='utf-8'))['components']
    old={row['id'] for row in result['components']}
    if any(row['id'] in old for row in components):raise ValueError('Duplicate streaming component')
    result['components'].extend(components);result=apply_policy(result)
    chosen,*_=plan(result,[])
    added={c['id'] for c in components}
    assert not any(c['id'] in added for c in chosen),'Optional downloads selected by default'
    assert all(not c.get('required') for c in result['components'] if c['id'] in added)
    destinations={r['dest'] for c in components for a in c['artifacts'] for r in a['members']}
    assert not any(r['dest'] in destinations for r in result['payload']['members'])
    return result
