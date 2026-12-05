"""Prepare the existing Full installer from verified shared release files.

The store archive carries edition-specific source/configuration and this loader.
Shared third-party files are obtained separately from the existing public
Academic release, with its original licences. No installed application is read
or modified. Every reconstructed payload member must match the Full baseline.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import installer_core as core
import json_patch


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_name(name):
    if not isinstance(name, str) or '\\' in name or ':' in name or '\0' in name:
        raise ValueError('Invalid archive path')
    p = PurePosixPath(name)
    if p.is_absolute() or not p.parts or any(x in ('', '.', '..') for x in name.split('/')):
        raise ValueError('Unsafe archive path: ' + name)
    return name


def target(root, name):
    safe_name(name)
    root = Path(root).resolve()
    result = root.joinpath(*PurePosixPath(name).parts)
    if not result.resolve().is_relative_to(root):
        raise ValueError('Destination escapes staging')
    for parent in [result, *result.parents]:
        if parent == root: break
        if parent.is_symlink(): raise ValueError('Linked staging paths are not supported')
    return result


def check_bytes(data, row):
    if len(data) != row['bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']:
        raise ValueError('Member verification failed: ' + row['path'])
    return data


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')


def publish_stage(stage, final):
    """Allow brief Windows scanner locks without replacing an existing output."""
    for attempt in range(8):
        if final.exists():
            raise FileExistsError('Prepared package already exists: ' + str(final))
        try:
            stage.rename(final)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(min(0.1 * 2**attempt, 2))


def verify_kit():
    pins = json.loads((HERE / 'KIT-SHA256.json').read_text(encoding='utf-8'))
    for row in pins:
        p = target(HERE, row['path'])
        if p.stat().st_size != row['bytes'] or digest(p) != row['sha256']:
            raise ValueError('Installer kit changed: ' + row['path'])


def progress(label, done, total):
    if done == total:
        print(label + ': verified', flush=True)


def base_archive(spec, cache, source_cache=None):
    pin = spec['base']
    if source_cache:
        p = target(source_cache, pin['file'])
        if p.is_file() and p.stat().st_size == pin['bytes'] and digest(p) == pin['sha256']:
            return p
    print('Downloading shared runtime for ' + spec['platform'] + ' (' + str(pin['bytes']) + ' bytes)', flush=True)
    if os.name != 'nt':
        # curl uses the native trust configuration even when a relocated Python
        # build has no working default OpenSSL CA location.
        p=target(cache,pin['file'])
        if p.is_file() and p.stat().st_size==pin['bytes'] and digest(p)==pin['sha256']: return p
        part=p.with_name(p.name+'.part')
        command=['curl','--fail','--location','--proto','=https','--proto-redir','=https',
                 '--connect-timeout','30','--max-time','3600','--retry','2',
                 '--max-filesize',str(pin['bytes']),'--output',str(part),pin['url']]
        subprocess.run(command,check=True)
        if part.stat().st_size!=pin['bytes'] or digest(part)!=pin['sha256']:
            raise ValueError('Shared runtime checksum mismatch')
        part.replace(p)
        return p
    return core.fetch(dict(pin, id='shared-' + spec['platform']), cache, threading.Event(), progress)


def unpack_outer(archive, spec, stage):
    """Only the original verified regular outer members may reach staging."""
    expected = {r['path']: r for r in spec['base_outer']}
    if len(expected) != len(spec['base_outer']): raise ValueError('Duplicate outer inventory')
    found = set()
    if spec['platform'] == 'Windows':
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                name = safe_name(entry.filename)
                if name in found or name not in expected or entry.is_dir(): raise ValueError('Unexpected outer ZIP member')
                found.add(name)
                data = check_bytes(z.read(entry), expected[name])
                p = target(stage, name); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
    else:
        prefix = spec['base']['root'] + '/'
        with tarfile.open(archive, 'r:gz') as t:
            for entry in t:
                if entry.isdir(): continue
                if not entry.isfile() or not entry.name.startswith(prefix): raise ValueError('Unexpected outer tar member')
                name = safe_name(entry.name[len(prefix):])
                if name in found or name not in expected: raise ValueError('Unexpected outer tar inventory')
                found.add(name)
                p = target(stage, name); p.parent.mkdir(parents=True, exist_ok=True)
                with t.extractfile(entry) as src, p.open('xb') as dst:
                    shutil.copyfileobj(src, dst, 4 * 1024**2)
                if p.stat().st_size != expected[name]['bytes'] or digest(p) != expected[name]['sha256']:
                    raise ValueError('Outer tar member verification failed')
                p.chmod(entry.mode & 0o777)
    if found != set(expected): raise ValueError('Incomplete runtime archive')


def payload_inventory(path, system):
    rows = []
    if system == 'Windows':
        with zipfile.ZipFile(path) as z:
            for m in z.infolist():
                if m.is_dir(): continue
                safe_name(m.filename)
                with z.open(m) as f: sha = hashlib.file_digest(f, 'sha256').hexdigest()
                rows.append(dict(path=m.filename, bytes=m.file_size, sha256=sha, type='file'))
    else:
        with tarfile.open(path, 'r:gz') as t:
            for m in t:
                name = m.name.rstrip('/'); safe_name(name)
                if m.isdir(): continue
                row = dict(path=name, mode=m.mode & 0o777)
                if m.isfile():
                    with t.extractfile(m) as f: sha = hashlib.file_digest(f, 'sha256').hexdigest()
                    row.update(bytes=m.size, sha256=sha, type='file')
                elif m.issym() or m.islnk():
                    row.update(type='symlink' if m.issym() else 'hardlink', link=m.linkname)
                else: raise ValueError('Unsupported payload member')
                rows.append(row)
    if len({r['path'] for r in rows}) != len(rows): raise ValueError('Duplicate payload names')
    return sorted(rows, key=lambda r:r['path'])


def patch_payload(stage, spec, patches):
    name = 'payload.zip' if spec['platform'] == 'Windows' else 'payload.tar.gz'
    original = stage / name
    new = stage / (name + '.new')
    changed = {r['path']:r for r in spec['payload_overlay']}
    removed = set(spec['payload_remove'])
    for n in [*changed, *removed]: safe_name(n)
    seen = set()
    if spec['platform'] == 'Windows':
        with zipfile.ZipFile(original) as src, zipfile.ZipFile(new, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as dst:
            for entry in src.infolist():
                n = safe_name(entry.filename)
                if n in removed or n in changed: continue
                if n in seen: raise ValueError('Duplicate ZIP member')
                seen.add(n)
                with src.open(entry) as reader, dst.open(entry, 'w') as writer: shutil.copyfileobj(reader, writer, 4*1024**2)
            for n,row in changed.items():
                data = check_bytes(patches.read('payload/' + n), row)
                dst.writestr(n, data)
    else:
        with tarfile.open(original, 'r:gz') as src, tarfile.open(new, 'x:gz') as dst:
            for entry in src:
                n = entry.name.rstrip('/'); safe_name(n)
                if n in removed or n in changed: continue
                if n in seen: raise ValueError('Duplicate tar member')
                seen.add(n)
                if entry.isfile():
                    with src.extractfile(entry) as reader: dst.addfile(copy.copy(entry), reader)
                elif entry.isdir() or entry.issym() or entry.islnk(): dst.addfile(copy.copy(entry))
                else: raise ValueError('Unsupported tar member')
            for n,row in changed.items():
                data = check_bytes(patches.read('payload/' + n), row)
                entry = tarfile.TarInfo(n); entry.size=len(data); entry.mode=row.get('mode',0o644); entry.mtime=0
                dst.addfile(entry, io.BytesIO(data))
    inventory = payload_inventory(new, spec['platform'])
    if inventory != spec['full_payload_inventory']:
        expected = {r['path']:r for r in spec['full_payload_inventory']}
        actual = {r['path']:r for r in inventory}
        bad = [n for n in set(expected)|set(actual) if expected.get(n)!=actual.get(n)]
        raise ValueError('Full edition readback mismatch: ' + ', '.join(sorted(bad)[:8]))
    new.replace(original)
    return len(inventory)


def verification_fields(spec):
    """Describe the verified target, without claiming patched bytes are baseline bytes."""
    patched = bool(spec.get('source_patch'))
    trial = bool(spec.get('trial_duration_hours'))
    fields = {'application_files_match_full_baseline': not (patched or trial),
              'matches_declared_inventory': True}
    if patched:
        fields.update(source_patch=spec['source_patch'], matches_patched_inventory=True)
    if trial:
        fields.update(matches_trial_inventory=True, trial_duration_hours=spec['trial_duration_hours'])
    return fields


def finalize_unix_metadata(stage, spec):
    """Refresh container pins while preserving original source provenance."""
    manifest_path = stage / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    payload = stage / 'payload.tar.gz'
    size, sha = payload.stat().st_size, digest(payload)
    application = manifest.get('application', {})
    if 'payload_sha256' in application:
        application.update(payload_sha256=sha, payload_bytes=size)
    artifacts = manifest.get('artifacts', {})
    if 'payload.tar.gz' in artifacts:
        artifacts['payload.tar.gz'].update(bytes=size, sha256=sha)
    if 'payload.tar.gz' in manifest.get('components', {}):
        manifest['components']['payload.tar.gz'].update(bytes=size, sha256=sha)
    manifest['storefront_packaging'] = {
        'revision': spec['packaging_revision'],
        **verification_fields(spec),
        'shared_runtime_downloaded_separately': True,
        'prepared_payload': {'bytes': size, 'sha256': sha},
    }
    write_json(manifest_path, manifest)
    paths = sorted(p for p in stage.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
    (stage / 'SHA256SUMS').write_text(''.join(digest(p) + '  ' + p.relative_to(stage).as_posix() + '\n' for p in paths), encoding='utf-8', newline='\n')


def prepare(spec, cache, output, source_cache=None):
    final = target(output, spec['output_folder'])
    if final.exists(): raise FileExistsError('Prepared package already exists: ' + str(final))
    if shutil.disk_usage(output).free < spec['preparation_reserve_bytes']:
        raise RuntimeError('More free storage is required to safely prepare this installer')
    archive = base_archive(spec, cache, source_cache)
    stage = target(output, '.preparing-' + uuid.uuid4().hex)
    stage.mkdir()
    print('Preparing ' + spec['platform'] + ' Full installer; staging is ' + str(stage), flush=True)
    unpack_outer(archive, spec, stage)
    overlay = target(HERE, spec['overlay']['file'])
    if digest(overlay) != spec['overlay']['sha256'] or overlay.stat().st_size != spec['overlay']['bytes']:
        raise ValueError('Edition overlay checksum failed')
    with zipfile.ZipFile(overlay) as patches:
        for name in spec['outer_remove']:
            p=target(stage,name)
            if p.exists(): p.unlink()  # Only known files inside this fresh staging directory.
        for row in spec['outer_overlay']:
            if row.get('json_delta'):
                description=row['json_delta'];base=target(stage,row['path']).read_bytes()
                if hashlib.sha256(base).hexdigest()!=description['base_sha256']:
                    raise ValueError('Metadata baseline checksum failed')
                change=check_bytes(patches.read(description['path']),description)
                value=json_patch.apply(json.loads(base),json.loads(change))
                data=(json.dumps(value,indent=2,ensure_ascii=description['ensure_ascii'])+'\n').replace('\n',description['newline']).encode('utf-8')
                check_bytes(data,row)
            else:
                data=check_bytes(patches.read('outer/'+row['path']),row)
            p=target(stage,row['path']);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
            p.chmod(row.get('mode',0o644))
        count=patch_payload(stage,spec,patches)
    if spec['platform']=='Windows':
        m=json.loads((stage/'release.json').read_text())
        payload=stage/'payload.zip';m['payload']['bytes']=payload.stat().st_size;m['payload']['sha256']=digest(payload)
        m['storefront_packaging']={'revision':spec['packaging_revision'],**verification_fields(spec),'shared_runtime_downloaded_separately':True}
        write_json(stage/'release.json',m)
        model_overlay=stage/'model-overlay.json'
        if model_overlay.is_file():
            extra=json.loads(model_overlay.read_text(encoding='utf-8'))
            extra.update(base_release_sha256=digest(stage/'release.json'),
                         base_storage_sha256=digest(stage/'storage-plan.json'))
            write_json(model_overlay,extra)
        effective=core.read_manifest(stage)
        core.plan(effective,[]);core.plan(effective,[c['id'] for c in effective['components']])
        pins=[dict(path=p.name,bytes=p.stat().st_size,sha256=digest(p)) for p in sorted(stage.iterdir()) if p.is_file() and p.name!='PACKAGE_SHA256.json']
        write_json(stage/'PACKAGE_SHA256.json',pins)
    else:
        finalize_unix_metadata(stage, spec)
    fields = verification_fields(spec)
    report={'platform':spec['platform'],'edition':spec.get('edition','Full'),'application_version':spec['application_version'],'packaging_revision':spec['packaging_revision'],'verified_payload_members':count,'full_baseline_sha256':spec['full_baseline_sha256'],'shared_runtime_sha256':spec['base']['sha256'],'application_files_identical':fields['application_files_match_full_baseline'],**fields}
    publish_stage(stage, final)
    write_json(output/(spec['output_folder']+'.verification.json'),report)
    print('Verified Full installer ready: '+str(final),flush=True)
    return final


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform',choices=['Windows','Mac','Linux','all'],required=True)
    parser.add_argument('--output',type=Path,default=HERE/'Prepared')
    parser.add_argument('--cache',type=Path,default=HERE/'Downloads')
    parser.add_argument('--source-cache',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args();verify_kit()
    manifest=json.loads((HERE/'payhip-manifest.json').read_text(encoding='utf-8'))
    wanted=list(manifest['platforms']) if args.platform=='all' else [args.platform]
    if any(p not in manifest['platforms'] for p in wanted):raise ValueError('Platform is not included in this kit')
    if args.install and args.platform=='all':raise ValueError('Universal preparation does not install other operating systems')
    args.output.mkdir(parents=True,exist_ok=True);args.cache.mkdir(parents=True,exist_ok=True)
    prepared={p:prepare(manifest['platforms'][p],args.cache,args.output,args.source_cache) for p in wanted}
    if args.install:
        system='Windows' if os.name=='nt' else ('Mac' if sys.platform=='darwin' else 'Linux')
        if args.platform!=system:raise ValueError('Run this installer on its matching operating system')
        folder=prepared[system]
        command=[str(folder/'PortalAI-Install.exe')] if system=='Windows' else ['bash' if system=='Mac' else 'sh',str(folder/('install-macos.sh' if system=='Mac' else 'install.sh'))]
        env=dict(os.environ)
        bootstrap=args.cache/'python-3.13.16-embed-amd64.zip'
        if system=='Windows' and bootstrap.is_file():env['PORTALAI_BOOTSTRAP_ZIP']=str(bootstrap.resolve())
        return subprocess.call(command,cwd=folder,env=env)
    return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError,core.InstallError) as error:
        print('Preparation stopped: '+str(error),file=sys.stderr)
        print('Existing installations were not changed. Verified downloads and staging are retained for review.',file=sys.stderr)
        raise SystemExit(1)
